"""POST /api/speech/stt and /api/speech/tts: Sarvam when its key is set, the browser otherwise.

No test here calls the network. The router gets its own environment and fake
providers, so a real key on the machine can never be used or spent by a test.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api import speech
from app.providers.router import ProviderRouter
from app.providers.stt.sarvam import SarvamStt
from app.providers.tts.sarvam import SarvamTts

WAV = b"RIFF" + b"\x00" * 60  # the endpoints pass the bytes on; they do not decode them


class FakeSarvamStt(SarvamStt):
    heard: list[tuple[bytes, str]] = []

    def transcribe(self, audio_bytes: bytes, language_hint: str) -> tuple[str, str, int]:
        FakeSarvamStt.heard.append((audio_bytes, language_hint))
        return "રમેશભાઈ પટેલ", language_hint, 12


class FakeSarvamTts(SarvamTts):
    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        return b"RIFF-fake-audio", "audio/wav", 9


class BrokenSarvamStt(SarvamStt):
    def transcribe(self, audio_bytes: bytes, language_hint: str) -> tuple[str, str, int]:
        raise TimeoutError("sarvam did not answer")


def use_router(client: TestClient, env: dict[str, str], registry: dict | None = None) -> None:
    client.app.state.providers = ProviderRouter(environ=env, registry=registry or {})


KEY = {"SARVAM_API_KEY": "test-key-not-real"}
FAKES = {("stt", "sarvam"): FakeSarvamStt, ("tts", "sarvam"): FakeSarvamTts}


def stt(client: TestClient, audio: bytes = WAV, language: str = "gu-IN"):
    return client.post("/api/speech/stt", files={"file": ("a.wav", audio, "audio/wav")}, data={"language": language})


# ---- No key: the browser does the speech ---------------------------------------


def test_stt_without_a_key_tells_the_desk_to_use_the_browser(client: TestClient):
    use_router(client, {})
    r = stt(client)
    assert r.status_code == 200
    assert r.json() == {"use_browser": True, "text": None, "language": None, "provider": None, "latency_ms": None}


def test_tts_without_a_key_tells_the_desk_to_use_the_browser(client: TestClient):
    use_router(client, {})
    r = client.post("/api/speech/tts", json={"text": "નમસ્તે", "language": "gu-IN"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.json() == {"use_browser": True}


# ---- With a key: Sarvam -------------------------------------------------------


def test_stt_with_a_key_returns_sarvams_text(client: TestClient):
    use_router(client, KEY, FAKES)
    FakeSarvamStt.heard.clear()
    r = stt(client)
    assert r.status_code == 200
    body = r.json()
    assert body["use_browser"] is False
    assert body["text"] == "રમેશભાઈ પટેલ"
    assert body["provider"] == "sarvam"
    assert FakeSarvamStt.heard == [(WAV, "gu-IN")]  # the audio and the language reach the provider unchanged


def test_tts_with_a_key_returns_audio(client: TestClient):
    use_router(client, KEY, FAKES)
    r = client.post("/api/speech/tts", json={"text": "તમારું પૂરું નામ કહો.", "language": "gu-IN"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "audio/wav"
    assert r.headers["x-provider"] == "sarvam"
    assert r.content == b"RIFF-fake-audio"


def test_a_failing_provider_falls_back_to_the_browser(client: TestClient):
    use_router(client, KEY, {("stt", "sarvam"): BrokenSarvamStt})
    assert stt(client).json()["use_browser"] is True


# ---- Bad input ------------------------------------------------------------------


def test_empty_recording_is_422(client: TestClient):
    use_router(client, KEY, FAKES)
    assert stt(client, audio=b"").status_code == 422


def test_too_long_recording_is_413(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    use_router(client, KEY, FAKES)
    monkeypatch.setattr(speech, "MAX_AUDIO_BYTES", 10)
    r = stt(client, audio=b"x" * 11)
    assert r.status_code == 413
    assert r.json()["error"]["code"]


def test_unknown_language_is_422(client: TestClient):
    use_router(client, KEY, FAKES)
    assert stt(client, language="fr-FR").status_code == 422
    assert client.post("/api/speech/tts", json={"text": "x", "language": "fr-FR"}).status_code == 422


def test_empty_tts_text_is_422(client: TestClient):
    use_router(client, KEY, FAKES)
    assert client.post("/api/speech/tts", json={"text": "", "language": "gu-IN"}).status_code == 422


# ---- The defaults checked against the live API on 30 Nov 2026 ---------------------


def test_sarvam_defaults_are_the_ones_checked_live():
    from app.providers.stt import sarvam as stt_mod
    from app.providers.tts import sarvam as tts_mod

    assert stt_mod.DEFAULT_MODEL == "saaras:v4"
    assert tts_mod.DEFAULT_MODEL == "bulbul:v4-flash"  # bulbul:v2 is deprecated (HTTP 400)
    assert tts_mod.DEFAULT_SPEAKERS["gu-IN"] == "pooja_gu_customer"


def test_tts_sends_text_not_inputs(monkeypatch: pytest.MonkeyPatch):
    """bulbul:v4-flash takes "text". The old "inputs" list belongs to the retired API."""
    from app.providers.tts import sarvam as tts_mod

    sent: dict = {}

    def fake_post(url, body, headers, timeout):
        import json

        sent.update(json.loads(body))
        return b'{"audios": ["UklGRg=="]}', {}

    monkeypatch.setattr(tts_mod, "http_post", fake_post)
    audio, mime, _ = tts_mod.SarvamTts(KEY).synthesize("નમસ્તે", "gu-IN")
    assert sent["text"] == "નમસ્તે" and "inputs" not in sent
    assert sent["speaker"] == "pooja_gu_customer" and sent["model"] == "bulbul:v4-flash"
    assert audio == b"RIFF" and mime == "audio/wav"
