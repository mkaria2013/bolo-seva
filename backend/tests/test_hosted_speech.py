"""Hosted speech: a copy that asks for it borrows the public server's voice.

Asking is the point of these tests. The customer's voice does not leave the
machine on a default, so an unset ``HOSTED_SPEECH_URL`` means off. No real
network.
"""

from __future__ import annotations

import json

import pytest

from app.forms.models import ProviderReason
from app.providers import hosted
from app.providers.hosted import DEFAULT_HOSTED_URL, HostedStt, HostedTts, hosted_url
from app.providers.router import ClientSideFallback, ProviderError, ProviderRouter

# A fresh clone has neither a baked voice nor the voice model: both come from an
# opt-in step and neither is in the repository. A developer who has run that step
# must not get a different answer from these tests than the clone does.
FRESH_CLONE = {
    "TTS_PREBAKE_DIR": "tests/nothing-is-baked-here",
    "TTS_LOCAL_MODEL_DIR": "tests/no-model-is-here",
}
# Hosted speech is off unless it is asked for, so every test that exercises the
# provider itself must ask.
ON_ENV = {"HOSTED_SPEECH_URL": "on", **FRESH_CLONE}


def test_off_unless_asked_for():
    """Not asked for is off: the voice stays on this machine."""
    assert hosted_url({}) == ""
    # docker-compose passes an unset variable as an empty string.
    assert hosted_url({"HOSTED_SPEECH_URL": ""}) == ""


def test_on_asks_for_the_team_server():
    for on in ("on", "ON", "default", "yes", "true", "1"):
        assert hosted_url({"HOSTED_SPEECH_URL": on}) == DEFAULT_HOSTED_URL


def test_off_and_custom_url():
    for off in ("off", "OFF", "none", "0", "false"):
        assert hosted_url({"HOSTED_SPEECH_URL": off}) == ""
    assert hosted_url({"HOSTED_SPEECH_URL": "https://example.test/"}) == "https://example.test"


def test_never_calls_itself_on_the_hosted_server():
    assert hosted_url({"VERCEL": "1"}) == ""
    assert not HostedTts({"VERCEL": "1"}).has_key()


def test_a_fresh_clone_keeps_the_voice_on_the_machine():
    """No key and no request for hosted speech: the browser engine, not our server."""
    res = ProviderRouter(FRESH_CLONE).resolve("tts", "gu-IN")
    assert res.provider is not None and res.provider.name == "browser"


def test_no_speech_provider_leaves_the_machine_on_a_default():
    """The privacy default, for both directions of speech.

    A customer may say an Aadhaar number out loud. On a fresh clone that audio,
    and the read-back that repeats it, must not reach a server we run unless
    somebody asked for that. Only "browser" keeps both on the machine.
    """
    router = ProviderRouter(FRESH_CLONE)
    for capability in ("stt", "tts"):
        res = router.resolve(capability, "gu-IN")
        assert res.provider is not None
        assert res.provider.name == "browser", f"{capability} left the machine by default"
    # A copy that has baked its prompts answers from its own disk instead, which
    # keeps the same promise; test_prebaked_tts.py holds that one.


def test_hosted_comes_before_the_browser_once_it_is_asked_for():
    router = ProviderRouter({"HOSTED_SPEECH_URL": "on"})
    res = router.resolve("tts", "gu-IN")
    assert res.provider is not None and res.provider.name == "hosted"
    assert [(s.provider, s.reason) for s in res.skipped] == [
        ("sarvam", ProviderReason.KEY_NOT_SET),
        ("openai", ProviderReason.KEY_NOT_SET),
    ]


def test_own_key_comes_first():
    assert ProviderRouter({"SARVAM_API_KEY": "k"}).resolve("stt", "gu-IN").provider.name == "sarvam"  # type: ignore[union-attr]


def test_tts_returns_the_hosted_audio(monkeypatch: pytest.MonkeyPatch):
    seen = {}

    def fake_post(url, body, headers, timeout):
        seen["url"], seen["body"] = url, json.loads(body)
        return b"RIFF-audio", "audio/wav"

    monkeypatch.setattr(hosted, "http_post", fake_post)
    audio, mime, _ = HostedTts(ON_ENV).synthesize("નમસ્તે", "gu-IN")
    assert (audio, mime) == (b"RIFF-audio", "audio/wav")
    assert seen == {"url": DEFAULT_HOSTED_URL + "/api/speech/tts", "body": {"text": "નમસ્તે", "language": "gu-IN"}}


def test_tts_hosted_without_voice_is_a_failure(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(hosted, "http_post", lambda *a: (b'{"use_browser": true}', "application/json"))
    with pytest.raises(ProviderError):
        HostedTts(ON_ENV).synthesize("hi", "en-IN")


def test_stt_returns_the_hosted_text(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        hosted, "http_post",
        lambda url, body, headers, timeout: (json.dumps({"use_browser": False, "text": "હા", "language": "gu-IN"}).encode(), "application/json"),
    )
    text, lang, _ = HostedStt(ON_ENV).transcribe(b"wav", "gu-IN")
    assert (text, lang) == ("હા", "gu-IN")


def test_hosted_down_falls_back_to_the_browser(monkeypatch: pytest.MonkeyPatch):
    def down(*a):
        raise ProviderError("network: timeout")

    monkeypatch.setattr(hosted, "http_post", down)
    router = ProviderRouter(dict(ON_ENV))
    with pytest.raises(ClientSideFallback):
        router.call("tts", "gu-IN", lambda p: p.synthesize("hi", "gu-IN"))


def test_status_reports_hosted_so_the_desk_uses_the_server_mic(monkeypatch: pytest.MonkeyPatch, mock_packs):
    from app.api.status import build_status
    from app.config import Settings
    from app.forms.pack import load_all

    registry = load_all(mock_packs)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("HOSTED_SPEECH_URL", "on")
    caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
    assert caps["stt"].active_provider == "hosted" and caps["tts"].active_provider == "hosted"
    # Not asked for: the desk uses the browser mic and the voice stays here.
    monkeypatch.delenv("HOSTED_SPEECH_URL", raising=False)
    caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
    assert caps["stt"].active_provider == "browser"
