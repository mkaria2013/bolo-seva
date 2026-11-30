"""Hosted speech: a copy with no key borrows the public server's voice. No real network."""

from __future__ import annotations

import json

import pytest

from app.forms.models import ProviderReason
from app.providers import hosted
from app.providers.hosted import DEFAULT_HOSTED_URL, HostedStt, HostedTts, hosted_url
from app.providers.router import ClientSideFallback, ProviderError, ProviderRouter


def test_default_url_when_unset_or_blank():
    assert hosted_url({}) == DEFAULT_HOSTED_URL
    # docker-compose passes an unset variable as an empty string.
    assert hosted_url({"HOSTED_SPEECH_URL": ""}) == DEFAULT_HOSTED_URL


def test_off_and_custom_url():
    for off in ("off", "OFF", "none", "0", "false"):
        assert hosted_url({"HOSTED_SPEECH_URL": off}) == ""
    assert hosted_url({"HOSTED_SPEECH_URL": "https://example.test/"}) == "https://example.test"


def test_never_calls_itself_on_the_hosted_server():
    assert hosted_url({"VERCEL": "1"}) == ""
    assert not HostedTts({"VERCEL": "1"}).has_key()


def test_a_fresh_clone_with_no_key_uses_hosted_before_the_browser():
    router = ProviderRouter({})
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
    audio, mime, _ = HostedTts({}).synthesize("નમસ્તે", "gu-IN")
    assert (audio, mime) == (b"RIFF-audio", "audio/wav")
    assert seen == {"url": DEFAULT_HOSTED_URL + "/api/speech/tts", "body": {"text": "નમસ્તે", "language": "gu-IN"}}


def test_tts_hosted_without_voice_is_a_failure(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(hosted, "http_post", lambda *a: (b'{"use_browser": true}', "application/json"))
    with pytest.raises(ProviderError):
        HostedTts({}).synthesize("hi", "en-IN")


def test_stt_returns_the_hosted_text(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        hosted, "http_post",
        lambda url, body, headers, timeout: (json.dumps({"use_browser": False, "text": "હા", "language": "gu-IN"}).encode(), "application/json"),
    )
    text, lang, _ = HostedStt({}).transcribe(b"wav", "gu-IN")
    assert (text, lang) == ("હા", "gu-IN")


def test_hosted_down_falls_back_to_the_browser(monkeypatch: pytest.MonkeyPatch):
    def down(*a):
        raise ProviderError("network: timeout")

    monkeypatch.setattr(hosted, "http_post", down)
    router = ProviderRouter({})
    with pytest.raises(ClientSideFallback):
        router.call("tts", "gu-IN", lambda p: p.synthesize("hi", "gu-IN"))


def test_status_reports_hosted_so_the_desk_uses_the_server_mic(monkeypatch: pytest.MonkeyPatch, mock_packs):
    from app.api.status import build_status
    from app.config import Settings
    from app.forms.pack import load_all

    registry = load_all(mock_packs)
    monkeypatch.delenv("HOSTED_SPEECH_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
    assert caps["stt"].active_provider == "hosted" and caps["tts"].active_provider == "hosted"
    monkeypatch.setenv("HOSTED_SPEECH_URL", "off")
    caps = {c.capability.value: c for c in build_status(Settings.from_env({}), registry).capabilities}
    assert caps["stt"].active_provider == "browser"
