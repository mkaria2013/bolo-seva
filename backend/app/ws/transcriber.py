"""Speech for /ws/voice through the provider router: audio in, audio out.

The socket (``app/ws/voice.py``) does not know a provider. It calls the two
objects of this module, which use the same chains as the REST speech endpoints
(``app/api/speech.py``): Sarvam, then OpenAI, then the hosted server. When only
the browser is left, both raise ``SpeechUnavailable`` and the socket tells the
client to use the browser's own speech engine. A missing key is never an error.

Privacy: the audio and the text are never logged and never stored.
"""

from __future__ import annotations

import io
import wave
from typing import Any

from app.providers.router import AllProvidersFailed, ClientSideFallback

SAMPLE_RATE = 16_000
DEFAULT_LANGUAGE = "gu-IN"


class SpeechUnavailable(Exception):
    """No server provider can do this now. The browser must do it."""


def pcm16_to_wav(pcm16: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Put a WAV header on raw PCM16 mono: every speech provider accepts WAV."""
    if len(pcm16) % 2:
        pcm16 = pcm16[:-1]  # half a sample at the end of a frame: drop it
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm16)
    return out.getvalue()


def _server_side(providers: Any, capability: str, language: str | None) -> bool:
    """True when a server provider (not the browser) would serve this now. No network call."""
    try:
        found = providers.resolve(capability, language or DEFAULT_LANGUAGE).provider
    except Exception:  # noqa: BLE001 - a broken chain setting means "the browser does it"
        return False
    return found is not None and not found.client_side


class RouterTranscriber:
    """Speech to text for the socket. The provider name comes back with the result.

    ``transcribe`` returns ``(text, language, provider)``: three values, so no
    shared attribute has to change while several sockets transcribe at once.
    """

    def __init__(self, providers: Any) -> None:
        self._providers = providers

    def available(self, language_hint: str | None) -> bool:
        return _server_side(self._providers, "stt", language_hint)

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str, str]:
        language = language_hint or DEFAULT_LANGUAGE
        wav = pcm16_to_wav(pcm16)
        try:
            result = await self._providers.acall("stt", language, lambda p: p.transcribe(wav, language))
        except (ClientSideFallback, AllProvidersFailed):
            raise SpeechUnavailable("stt") from None
        text, detected, _ = result.value
        return text or "", detected or language, result.provider


class RouterSynthesizer:
    """Text to speech for the socket: ``(audio, mime, provider)``."""

    def __init__(self, providers: Any) -> None:
        self._providers = providers

    def available(self, language: str | None) -> bool:
        return _server_side(self._providers, "tts", language)

    async def synthesize(self, text: str, language: str) -> tuple[bytes, str, str]:
        try:
            result = await self._providers.acall("tts", language, lambda p: p.synthesize(text, language))
        except (ClientSideFallback, AllProvidersFailed):
            raise SpeechUnavailable("tts") from None
        audio, mime, _ = result.value
        return audio, mime, result.provider
