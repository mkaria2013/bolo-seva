"""Gnani (Vachana) as a speech provider. No network: its HTTP call is replaced.

What matters is that the requests have the shape Gnani documents, that a chain
which names it uses it, and that its limit of one request a second does not
turn into a refused turn.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.providers import gnani
from app.providers import keys as keys_module
from app.providers.router import ProviderError, ProviderHttpError, ProviderRouter
from app.providers.stt.gnani import GnaniStt
from app.providers.tts.gnani import GnaniTts

ENV = {"GNANI_API_KEY": "test-key", "GNANI_MIN_GAP_S": "0.001"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch: pytest.MonkeyPatch) -> Any:
    keys_module.forget_pools()
    monkeypatch.setattr(gnani, "BUSY_WAIT_S", 0.0)
    yield
    keys_module.forget_pools()


def test_listening_sends_the_form_gnani_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> tuple[bytes, str]:
        seen.update(url=url, body=body, headers=headers)
        return json.dumps({"success": True, "transcript": "9876543210", "detected_language_code": "gu-IN"}).encode(), "application/json"

    monkeypatch.setattr(gnani, "http_post", fake_post)
    text, language, _ = GnaniStt(ENV).transcribe(b"RIFFdata", "gu-IN")
    assert (text, language) == ("9876543210", "gu-IN")
    assert seen["url"] == "https://api.vachana.ai/stt/v3"
    assert seen["headers"]["X-API-Key-ID"] == "test-key"
    assert seen["headers"]["Content-Type"].startswith("multipart/form-data; boundary=")
    form = seen["body"].decode("latin-1")
    for part in ('name="language_code"\r\n\r\ngu-IN', 'name="model"\r\n\r\nprisma-v3.0', 'name="format"\r\n\r\ntranscribe', 'name="audio_file"; filename="audio.wav"'):
        assert part in form


def test_speaking_sends_json_and_returns_the_wav(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> tuple[bytes, str]:
        seen.update(url=url, payload=json.loads(body), headers=headers)
        return b"RIFF....WAVE", "audio/wav"

    monkeypatch.setattr(gnani, "http_post", fake_post)
    audio, mime, _ = GnaniTts(ENV).synthesize("રકમ ₹5,000 છે", "gu-IN")
    assert audio.startswith(b"RIFF") and mime == "audio/wav"
    assert seen["url"] == "https://api.vachana.ai/api/v1/tts/inference"
    payload = seen["payload"]
    assert payload["text"] == "રકમ ₹5,000 છે" and payload["language"] == "gu-IN"
    assert payload["model"] == "timbre-v3.0" and payload["voice"] == "Kalpana"
    assert payload["audio_config"] == {"container": "wav", "encoding": "linear_pcm", "sample_rate": 24000, "num_channels": 1, "sample_width": 2}


def test_a_voice_can_be_named_for_each_language(monkeypatch: pytest.MonkeyPatch) -> None:
    voices: list[str] = []

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> tuple[bytes, str]:
        voices.append(json.loads(body)["voice"])
        return b"RIFF", "audio/wav"

    monkeypatch.setattr(gnani, "http_post", fake_post)
    speaker = GnaniTts({**ENV, "GNANI_TTS_VOICES": "hi-IN=Shivani"})
    speaker.synthesize("नमस्ते", "hi-IN")
    speaker.synthesize("નમસ્તે", "gu-IN")
    assert voices == ["Shivani", "Kalpana"]


def test_an_answer_that_is_not_audio_is_an_error_not_a_sound(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gnani, "http_post", lambda *a, **k: (b'{"success": false}', "application/json"))
    with pytest.raises(ProviderError):
        GnaniTts(ENV).synthesize("નમસ્તે", "gu-IN")


def test_busy_is_tried_again_and_the_key_is_not_put_aside(monkeypatch: pytest.MonkeyPatch) -> None:
    """One request a second: the second of a turn is told "busy". It must not cost the turn."""
    answers: list[Any] = [ProviderHttpError("HTTP 429", 429), (b"RIFF", "audio/wav")]

    def fake_post(url: str, body: bytes, headers: dict[str, str], timeout_s: float) -> tuple[bytes, str]:
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(gnani, "http_post", fake_post)
    audio, _, _ = GnaniTts(ENV).synthesize("નમસ્તે", "gu-IN")
    assert audio == b"RIFF" and answers == []
    assert keys_module.pool_for(ENV, "GNANI_API_KEY").counts() == {"total": 1, "working": 1}


def test_a_chain_that_names_gnani_uses_it_and_one_without_a_key_steps_over_it() -> None:
    with_key = ProviderRouter({**ENV, "STT_CHAIN": "gnani,browser", "TTS_CHAIN": "gnani,browser"})
    assert with_key.resolve("stt", "gu-IN").provider.name == "gnani"
    assert with_key.resolve("tts", "mr-IN").provider.name == "gnani"
    without = ProviderRouter({"STT_CHAIN": "gnani,browser"})
    assert without.resolve("stt", "gu-IN").provider.name == "browser"


def test_gnani_is_not_in_a_chain_unless_asked_for() -> None:
    router = ProviderRouter(ENV)
    assert "gnani" not in router.chain_names("stt") and "gnani" not in router.chain_names("tts")
