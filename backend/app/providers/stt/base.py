"""Base class for speech-to-text providers."""

from __future__ import annotations

from abc import abstractmethod

from app.providers.router import ProviderBase


class SttProvider(ProviderBase):
    """A speech-to-text provider."""

    capability = "stt"

    @abstractmethod
    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        """Return (text, detected_language, latency_ms).

        The method never logs the audio or the text.
        """
