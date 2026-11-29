"""Mock speech-to-text provider. It returns fixed output for tests."""

from __future__ import annotations

from app.providers.stt.base import SttProvider

CANNED_TEXT = "mock transcript"


class MockStt(SttProvider):
    name = "mock"
    key_env = None

    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        return CANNED_TEXT, language_hint, 0
