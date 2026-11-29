"""Mock text-to-speech provider. It returns fixed output for tests."""

from __future__ import annotations

from app.providers.tts.base import TtsProvider

CANNED_AUDIO = b"MOCKAUDIO"
CANNED_MIME = "audio/mock"


class MockTts(TtsProvider):
    name = "mock"
    key_env = None

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        return CANNED_AUDIO, CANNED_MIME, 0
