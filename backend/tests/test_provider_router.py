"""Tests for the provider router. No key, no network."""

from __future__ import annotations

import io
import json
import time
from collections.abc import Mapping

import pytest

from app.forms.models import CapabilityMode, ProviderReason
from app.providers.router import (
    AllProvidersFailed,
    ClientSideFallback,
    ProviderBase,
    ProviderRouter,
    parse_chain,
)
from app.providers.stt.base import SttProvider
from app.providers.tts.sarvam import parse_speakers

KEYS = {"SARVAM_API_KEY": "test-sarvam", "OPENAI_API_KEY": "test-openai"}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(env: Mapping[str, str] | None = None, clock: Clock | None = None) -> ProviderRouter:
    # Offline by default: these tests are about the keyless path, with no network.
    return ProviderRouter({"HOSTED_SPEECH_URL": "off", **(env or {})}, clock=clock or Clock())


# -- chain parsing -----------------------------------------------------------


def test_parse_chain_default_when_empty() -> None:
    assert parse_chain("", "stt") == ("sarvam", "elevenlabs", "openai", "hosted", "browser")
    assert parse_chain(None, "tts") == ("sarvam", "elevenlabs", "openai", "hosted", "browser")


def test_parse_chain_cleans_input() -> None:
    assert parse_chain(" OpenAI , openai, sarvam ,browser", "stt") == (
        "openai",
        "sarvam",
        "browser",
    )


def test_parse_chain_adds_terminal_and_drops_after_it() -> None:
    assert parse_chain("sarvam", "stt") == ("sarvam", "browser")
    assert parse_chain("browser,sarvam", "tts") == ("browser",)
    assert parse_chain("openai", "llm") == ("openai", "rules")


def test_router_reads_chain_from_env() -> None:
    router = make({"STT_CHAIN": "openai,browser"})
    assert router.chain_names("stt") == ("openai", "browser")


# -- keyless start -----------------------------------------------------------


def test_keyless_resolves_to_browser_stub() -> None:
    router = make()
    for cap in ("stt", "tts"):
        res = router.resolve(cap, "gu-IN")
        assert res.provider is not None
        assert res.provider.name == "browser"
        assert res.provider.client_side
        assert [(s.provider, s.reason) for s in res.skipped] == [
            ("sarvam", ProviderReason.KEY_NOT_SET),
            ("elevenlabs", ProviderReason.KEY_NOT_SET),
            ("openai", ProviderReason.KEY_NOT_SET),
        ]


def test_keyless_status_reports_offline_fallback() -> None:
    status = make().capability_status("stt")
    assert status.mode is CapabilityMode.KEYLESS
    assert status.active_provider == "browser"
    assert [(s.provider, s.ready, s.reason) for s in status.chain] == [
        ("sarvam", False, ProviderReason.KEY_NOT_SET),
        ("elevenlabs", False, ProviderReason.KEY_NOT_SET),
        ("openai", False, ProviderReason.KEY_NOT_SET),
        ("browser", True, ProviderReason.KEYLESS),
    ]


def test_keyed_status_reports_local_key() -> None:
    status = make(KEYS).capability_status("tts")
    assert status.mode is CapabilityMode.LOCAL_KEY
    assert status.active_provider == "sarvam"


def test_llm_and_ocr_status_keyless() -> None:
    router = make()
    assert router.capability_status("llm").active_provider == "rules"
    assert router.capability_status("ocr").active_provider == "fixture"


def test_unknown_provider_is_reported() -> None:
    router = make({"STT_CHAIN": "nonesuch,browser"})
    res = router.resolve("stt", "en-IN")
    assert res.skipped[0].reason is ProviderReason.UNKNOWN_PROVIDER
    assert res.provider is not None and res.provider.name == "browser"


def test_empty_key_counts_as_not_set() -> None:
    router = make({"SARVAM_API_KEY": "   "})
    assert router.resolve("stt", "en-IN").provider.name == "browser"  # type: ignore[union-attr]


def test_call_keyless_raises_client_side_fallback() -> None:
    router = make()
    with pytest.raises(ClientSideFallback):
        router.call("stt", "gu-IN", lambda p: p.transcribe(b"", "gu-IN"))


# -- language filtering ------------------------------------------------------


def test_language_filter_skips_provider() -> None:
    env = {**KEYS, "SARVAM_STT_LANGUAGES": "hi-IN"}
    router = make(env)
    res = router.resolve("stt", "gu-IN")
    assert res.provider is not None and res.provider.name == "openai"
    assert res.skipped[0].provider == "sarvam"
    assert res.skipped[0].reason is ProviderReason.DISABLED
    assert res.skipped[0].detail == "language_unsupported"
    assert router.resolve("stt", "hi-IN").provider.name == "sarvam"  # type: ignore[union-attr]


def test_unsupported_language_everywhere_resolves_to_none() -> None:
    assert make(KEYS).resolve("stt", "xx-XX").provider is None


# -- fallback, cooldown ------------------------------------------------------


def test_mock_chain_serves() -> None:
    router = make({"STT_CHAIN": "mock", "TTS_CHAIN": "mock"})
    out = router.call("stt", "gu-IN", lambda p: p.transcribe(b"x", "gu-IN"))
    assert out.provider == "mock"
    assert out.value == ("mock transcript", "gu-IN", 0)
    audio = router.call("tts", "hi-IN", lambda p: p.synthesize("hi", "hi-IN"))
    assert audio.value[0] == b"MOCKAUDIO"


def test_fallback_on_exception_and_cooldown() -> None:
    clock = Clock()
    router = make({**KEYS, "PROVIDER_COOLDOWN_S": "10"}, clock)
    seen: list[str] = []

    def fn(provider: ProviderBase) -> str:
        seen.append(provider.name)
        if provider.name == "sarvam":
            raise RuntimeError("boom")
        return "ok"

    result = router.call("stt", "gu-IN", fn)
    assert result.provider == "openai"
    assert result.failures == ["sarvam: RuntimeError"]
    assert seen == ["sarvam", "openai"]

    # During the cooldown the router skips sarvam.
    seen.clear()
    router.call("stt", "gu-IN", fn)
    assert seen == ["openai"]
    skip = router.resolve("stt", "gu-IN").skipped[0]
    assert (skip.provider, skip.reason, skip.detail) == (
        "sarvam",
        ProviderReason.DISABLED,
        "cooldown",
    )
    assert not router.capability_status("stt").chain[0].ready

    # After the cooldown sarvam is tried again.
    clock.now += 11
    seen.clear()
    router.call("stt", "gu-IN", fn)
    assert seen == ["sarvam", "openai"]


def test_timeout_marks_unhealthy_and_falls_back() -> None:
    router = make({**KEYS, "PROVIDER_TIMEOUT_S": "0.05"})

    def fn(provider: ProviderBase) -> str:
        if provider.name == "sarvam":
            time.sleep(0.3)
        return provider.name

    result = router.call("tts", "en-IN", fn)
    assert result.provider == "openai"
    assert result.failures == ["sarvam: timeout"]
    assert not router.is_healthy("tts", "sarvam")


def test_all_keyed_fail_then_browser_fallback() -> None:
    router = make(KEYS)

    def fn(provider: ProviderBase) -> str:
        raise OSError("down")

    with pytest.raises(ClientSideFallback) as info:
        router.call("stt", "gu-IN", fn)
    assert info.value.failures == ["sarvam: OSError", "openai: OSError"]


def test_all_fail_without_browser_raises_single_error() -> None:
    from app.providers.stt.mock import MockStt

    # The registry has no browser class. A placeholder stands in for it.

    router = ProviderRouter(
        {"STT_CHAIN": "mock,browser"},
        registry={("stt", "mock"): MockStt},
    )

    def fn(provider: SttProvider) -> str:
        raise ValueError("x")

    # The mock fails; the placeholder browser has client_side False and no
    # client methods, so it fails too. The router raises one clear error.
    with pytest.raises(AllProvidersFailed) as info:
        router.call("stt", "en-IN", fn)
    assert "mock: ValueError" in str(info.value)


def test_failure_text_has_no_content() -> None:
    router = make(KEYS)

    def fn(provider: ProviderBase) -> str:
        raise RuntimeError("secret transcript words")

    with pytest.raises(ClientSideFallback) as info:
        router.call("stt", "en-IN", fn)
    assert "secret" not in " ".join(info.value.failures)


# -- helpers -----------------------------------------------------------------


def test_parse_speakers() -> None:
    assert parse_speakers("gu-IN=a, hi-IN = b,bad,=x") == {"gu-IN": "a", "hi-IN": "b"}
    assert parse_speakers("") == {}


def test_import_makes_no_key_check() -> None:
    # A router with an empty environment builds and reports without error.
    router = make()
    assert all(
        router.capability_status(c).active_provider for c in ("stt", "tts", "llm", "ocr")
    )


# --- ElevenLabs ------------------------------------------------------------------------------


def test_elevenlabs_language_codes_lose_the_region() -> None:
    """ElevenLabs takes "gu", not "gu-IN". A full tag is ignored, and the model then guesses."""
    from app.providers.stt.elevenlabs import short_code as stt_code
    from app.providers.tts.elevenlabs import short_code as tts_code

    for code in (stt_code, tts_code):
        assert code("gu-IN") == "gu"
        assert code("mr-IN") == "mr"
        assert code("en") == "en"
        assert code(" HI-in ") == "hi"


def test_elevenlabs_voices_are_read_per_language() -> None:
    from app.providers.tts.elevenlabs import parse_voices

    assert parse_voices("gu-IN=abc,hi-IN=def") == {"gu-IN": "abc", "hi-IN": "def"}
    assert parse_voices("") == {}
    assert parse_voices("broken,gu-IN=abc") == {"gu-IN": "abc"}


def test_elevenlabs_tts_asks_for_pcm_at_the_rate_the_app_uses(monkeypatch) -> None:
    """The audio must come back as WAV at 16 kHz: a call cannot play MP3, and
    asking for 44.1 kHz would mean sending it and resampling it back down."""
    import wave

    from app.providers.tts import elevenlabs as mod

    seen: dict[str, object] = {}
    silence = b"\x00\x00" * 1600  # 100 ms of PCM16 at 16 kHz

    def fake_post(url, body, headers, timeout):
        seen["url"] = url
        seen["body"] = json.loads(body)
        seen["key"] = headers["xi-api-key"]
        return silence, "audio/pcm"

    monkeypatch.setattr(mod, "http_post", fake_post)
    audio, mime, _ = mod.ElevenLabsTts({"ELEVENLABS_API_KEY": "k"}).synthesize("નમસ્તે", "gu-IN")

    assert "output_format=pcm_16000" in str(seen["url"])
    assert seen["body"]["language_code"] == "gu"  # not "gu-IN"
    assert seen["key"] == "k"
    assert mime == "audio/wav"
    with wave.open(io.BytesIO(audio)) as w:
        assert w.getframerate() == 16_000 and w.getnchannels() == 1 and w.getsampwidth() == 2


def test_elevenlabs_stt_asks_for_numbers_as_digits(monkeypatch) -> None:
    """A caller says a mobile number out loud. The readers take digits, not words."""
    from app.providers.stt import elevenlabs as mod

    seen: dict[str, object] = {}

    def fake_post(url, body, headers, timeout):
        seen["body"] = body
        return json.dumps({"text": "9876543210", "language_code": "guj"}).encode(), "application/json"

    monkeypatch.setattr(mod, "http_post", fake_post)
    text, lang, _ = mod.ElevenLabsStt({"ELEVENLABS_API_KEY": "k"}).transcribe(b"RIFF", "gu-IN")

    assert b'name="numbers_format"' in seen["body"] and b"digits" in seen["body"]
    assert b'name="language_code"' in seen["body"] and b"gu" in seen["body"]
    assert text == "9876543210" and lang == "guj"


def test_elevenlabs_stands_aside_without_a_key() -> None:
    """Every provider in the chain must be able to stand aside, or a fresh clone breaks."""
    from app.providers.stt.elevenlabs import ElevenLabsStt
    from app.providers.tts.elevenlabs import ElevenLabsTts

    for cls in (ElevenLabsStt, ElevenLabsTts):
        assert cls({}).has_key() is False
        assert cls({"ELEVENLABS_API_KEY": "  "}).has_key() is False
        assert cls({"ELEVENLABS_API_KEY": "k"}).has_key() is True
        assert cls({}).client_side is False  # a phone call has no browser


def test_sarvam_still_wins_when_both_keys_are_there() -> None:
    """ElevenLabs has no Indian voice. Sarvam's Gujarati voice is the better one."""
    both = ProviderRouter({"SARVAM_API_KEY": "s", "ELEVENLABS_API_KEY": "e"})
    only_eleven = ProviderRouter({"ELEVENLABS_API_KEY": "e"})
    for cap in ("stt", "tts"):
        assert both.resolve(cap, "gu-IN").provider.name == "sarvam"
        assert only_eleven.resolve(cap, "gu-IN").provider.name == "elevenlabs"
