"""Base class for text-to-speech providers."""

from __future__ import annotations

from abc import abstractmethod

from app.providers.router import ProviderBase


class TtsProvider(ProviderBase):
    """A text-to-speech provider."""

    capability = "tts"

    @abstractmethod
    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        """Return (audio_bytes, mime_type, latency_ms).

        The method never logs the text or the audio.
        """
