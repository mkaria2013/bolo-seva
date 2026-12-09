"""Several keys for one provider, used one after the other (app/providers/keys.py).

When a key runs out of credits the next one takes over inside the same
request, so a turn is not lost. Nothing here touches the network: the
provider's HTTP call is replaced by a function that answers by key.
"""

from __future__ import annotations

import io
import json
import urllib.error
from collections.abc import Callable
from typing import Any

import pytest

from app.config import Settings
from app.providers import keys as keys_module
from app.providers import router as router_module
from app.providers.keys import KeyPool, pool_for, read_keys, verdict, with_key
from app.providers.router import ProviderHttpError, ProviderRouter
from app.providers.tts.sarvam import SarvamTts


@pytest.fixture(autouse=True)
def fresh_pools() -> Any:
    keys_module.forget_pools()
    yield
    keys_module.forget_pools()


def refused(status: int, code: str | None = None, retry_after: float | None = None) -> ProviderHttpError:
    return ProviderHttpError(f"HTTP {status}", status, code, retry_after)


# --- reading the keys --------------------------------------------------------------------


def test_one_key_alone_still_works() -> None:
    assert read_keys({"SARVAM_API_KEY": "only"}, "SARVAM_API_KEY") == ("only",)


def test_the_list_gives_the_order_and_the_single_key_joins_it_once() -> None:
    env = {"SARVAM_API_KEYS": "first, second\nthird 'fourth'", "SARVAM_API_KEY": "second"}
    assert read_keys(env, "SARVAM_API_KEY") == ("first", "second", "third", "fourth")
    assert read_keys({"SARVAM_API_KEYS": "a,b", "SARVAM_API_KEY": "z"}, "SARVAM_API_KEY") == ("a", "b", "z")
    assert read_keys({}, "SARVAM_API_KEY") == ()


def test_several_keys_written_on_the_single_variable_are_a_list_too() -> None:
    """SARVAM_API_KEY=a,b,c is what people write first. Sent whole it is one long invalid key."""
    assert read_keys({"SARVAM_API_KEY": "a,b, c"}, "SARVAM_API_KEY") == ("a", "b", "c")
    settings = Settings.from_env({"SARVAM_API_KEY": "a,b,c"})
    assert settings.sarvam_api_key.get_secret_value() == "a"


def test_settings_see_a_key_when_only_the_list_is_set() -> None:
    settings = Settings.from_env({"SARVAM_API_KEYS": "first,second"})
    assert settings.sarvam_api_key is not None
    assert settings.sarvam_api_key.get_secret_value() == "first"


# --- what a refusal means ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "why"),
    [
        (refused(403, "invalid_api_key_error"), "invalid"),
        (refused(402, "insufficient_quota_error"), "out of credits"),
        (refused(429, "insufficient_quota_error"), "out of credits"),  # Sarvam's pages give both statuses
        (refused(429, "rate_limit_exceeded_error"), "rate limited"),
        (refused(429), "rate limited"),
        (refused(401), "invalid"),
    ],
)
def test_a_refusal_of_the_key_is_told_apart(error: ProviderHttpError, why: str) -> None:
    found = verdict(error)
    assert found is not None and found[0] == why


@pytest.mark.parametrize(
    "error",
    [refused(500), refused(503), refused(400), refused(422), ProviderHttpError("network: timeout"), refused(429, "model_rate_limit_exceeded_error")],
)
def test_a_fault_that_is_not_the_keys_puts_no_key_aside(error: ProviderHttpError) -> None:
    assert verdict(error) is None


def test_a_rate_limit_rests_for_as_long_as_the_provider_asks_within_reason() -> None:
    assert verdict(refused(429, retry_after=7))[1] == 7
    assert verdict(refused(429, retry_after=86_400))[1] == keys_module.RATE_LIMITED_S
    assert verdict(refused(402))[1] > verdict(refused(429))[1]  # out of credits is put aside far longer


# --- one after the other -----------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def sender(answers: dict[str, Exception | str], used: list[str]) -> Callable[[str], str]:
    def send(key: str) -> str:
        used.append(key)
        answer = answers[key]
        if isinstance(answer, Exception):
            raise answer
        return answer

    return send


def test_the_first_key_is_used_for_everything_while_it_works() -> None:
    pool, used = KeyPool("sarvam", ("a", "b", "c")), []
    for _ in range(3):
        assert with_key(pool, sender({"a": "ok", "b": "ok", "c": "ok"}, used)) == "ok"
    assert used == ["a", "a", "a"]


def test_a_key_out_of_credits_hands_the_same_request_to_the_next() -> None:
    pool, used = KeyPool("sarvam", ("a", "b", "c")), []
    answers = {"a": refused(402, "insufficient_quota_error"), "b": "from b", "c": "from c"}
    assert with_key(pool, sender(answers, used)) == "from b"
    assert used == ["a", "b"]
    # The spent key is not asked again: the next request goes straight to the second.
    assert with_key(pool, sender(answers, used)) == "from b"
    assert used == ["a", "b", "b"]
    assert pool.counts() == {"total": 3, "working": 2}
    assert pool.reasons() == ["#1: out of credits"]


def test_a_rate_limited_key_comes_back_after_its_rest() -> None:
    clock = Clock()
    pool, used = KeyPool("sarvam", ("a", "b"), clock), []
    assert with_key(pool, sender({"a": refused(429), "b": "from b"}, used)) == "from b"
    clock.now += keys_module.RATE_LIMITED_S + 1
    assert with_key(pool, sender({"a": "from a", "b": "from b"}, used)) == "from a"
    assert used == ["a", "b", "a"]


def test_a_spent_key_is_looked_at_again_after_an_hour_in_case_it_was_topped_up() -> None:
    clock = Clock()
    pool, used = KeyPool("sarvam", ("a", "b"), clock), []
    with_key(pool, sender({"a": refused(402), "b": "ok"}, used))
    clock.now += keys_module.RATE_LIMITED_S + 1
    assert pool.usable() == ["b"]
    clock.now += keys_module.EXHAUSTED_S
    assert pool.usable() == ["a", "b"]


def test_a_fault_of_the_provider_is_raised_and_no_key_is_lost() -> None:
    pool, used = KeyPool("sarvam", ("a", "b")), []
    with pytest.raises(ProviderHttpError) as caught:
        with_key(pool, sender({"a": refused(500), "b": "ok"}, used))
    assert caught.value.status == 500
    assert used == ["a"] and pool.counts() == {"total": 2, "working": 2}


def test_when_every_key_is_spent_the_last_refusal_is_raised_then_nothing_is_sent() -> None:
    pool, used = KeyPool("sarvam", ("a", "b")), []
    spent = {"a": refused(402), "b": refused(402)}
    with pytest.raises(ProviderHttpError):
        with_key(pool, sender(spent, used))
    assert used == ["a", "b"] and pool.counts()["working"] == 0
    with pytest.raises(ProviderHttpError) as caught:
        with_key(pool, sender(spent, used))
    assert used == ["a", "b"]  # no network call for a pool with nothing left
    assert caught.value.status == 402


def test_the_log_names_a_key_by_its_place_and_never_by_its_value(caplog: pytest.LogCaptureFixture) -> None:
    pool = KeyPool("sarvam", ("sk-very-secret-one", "sk-very-secret-two"))
    with caplog.at_level("WARNING"):
        with_key(pool, sender({"sk-very-secret-one": refused(402), "sk-very-secret-two": "ok"}, []))
    assert "key #1 of 2 is out of credits" in caplog.text
    assert "secret" not in caplog.text


def test_one_pool_serves_every_provider_object_built_from_the_same_keys() -> None:
    env = {"SARVAM_API_KEYS": "a,b"}
    assert pool_for(env, "SARVAM_API_KEY") is pool_for(dict(env), "SARVAM_API_KEY")
    assert pool_for({"SARVAM_API_KEYS": "a,c"}, "SARVAM_API_KEY") is not pool_for(env, "SARVAM_API_KEY")


# --- through a real provider --------------------------------------------------------------


def test_the_sarvam_voice_speaks_with_the_second_key_when_the_first_is_spent(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> tuple[bytes, str]:
        key = headers["api-subscription-key"]
        sent.append(key)
        if key == "spent":
            raise refused(429, "insufficient_quota_error")
        return json.dumps({"audios": ["UklGRg=="]}).encode(), "application/json"

    monkeypatch.setattr("app.providers.tts.sarvam.http_post", fake_post)
    env = {"SARVAM_API_KEYS": "spent,good"}
    audio, mime, _ = SarvamTts(env).synthesize("નમસ્તે", "gu-IN")
    assert audio == b"RIFF" and mime == "audio/wav"
    assert sent == ["spent", "good"]
    # A provider object built later (the router builds them per call) starts on the good key.
    SarvamTts(env).synthesize("નમસ્તે", "gu-IN")
    assert sent == ["spent", "good", "good"]


def test_the_router_counts_a_provider_with_only_a_key_list_as_keyed() -> None:
    router = ProviderRouter({"SARVAM_API_KEYS": "a,b", "TTS_CHAIN": "sarvam,browser"})
    assert router.resolve("tts", "gu-IN").provider.name == "sarvam"


# --- the provider's error code, and nothing else of its answer ------------------------------


def http_error(status: int, body: bytes, headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", status, "refused", headers or {}, io.BytesIO(body))  # type: ignore[arg-type]


def test_only_the_error_code_is_taken_from_an_error_answer() -> None:
    body = json.dumps({"error": {"message": "the customer said 9876543210", "code": "insufficient_quota_error"}}).encode()
    assert router_module._error_code(http_error(429, body)) == "insufficient_quota_error"
    # Something that is not a short code (it could be a sentence, or what the user said) is not kept.
    assert router_module._error_code(http_error(400, b'{"error": {"code": "The Customer Said 9876543210"}}')) is None
    assert router_module._error_code(http_error(500, b"<html>gateway</html>")) is None
    assert router_module._retry_after(http_error(429, b"", {"Retry-After": "12"})) == 12.0
    assert router_module._retry_after(http_error(429, b"", {})) is None
