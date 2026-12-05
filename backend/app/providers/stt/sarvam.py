"""Sarvam speech-to-text client. Uses the standard library only."""

from __future__ import annotations

import json
import time

from app.providers.router import (
    LANGUAGES_WITH_MARATHI,
    ProviderError,
    encode_multipart,
    env_float,
    env_text,
    http_post,
)
from app.providers.stt.base import SttProvider

# Checked with live calls on 30 Nov 2026 (sarvamai SDK 0.1.50 lists saaras:v3 and saaras:v4).
# saaras:v4 was the fastest (0.6 s for one sentence) and writes spoken numbers as digits,
# which the mobile and amount parsers read directly. saarika:v2.5 still works but is older.
DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_PATH = "/speech-to-text"
DEFAULT_MODEL = "saaras:v4"
DEFAULT_MIME = "audio/wav"


class SarvamStt(SttProvider):
    name = "sarvam"
    key_env = "SARVAM_API_KEY"
    # Marathi: Sarvam's speech-to-text reference lists "mr-IN" among the language codes
    # (docs.sarvam.ai, read on 2 Dec 2026). Not yet checked with a live call, unlike the
    # Gujarati path above. SARVAM_STT_LANGUAGES overrides this list.
    default_languages = LANGUAGES_WITH_MARATHI

    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        base = env_text(self.env, "SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "SARVAM_STT_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "SARVAM_STT_MODEL", DEFAULT_MODEL)
        mime = env_text(self.env, "SARVAM_STT_AUDIO_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        body, content_type = encode_multipart(
            {"model": model, "language_code": language_hint},
            "file",
            "audio.wav",
            audio_bytes,
            mime,
        )
        started = time.perf_counter()
        raw, _ = http_post(
            url,
            body,
            {"api-subscription-key": self.api_key(), "Content-Type": content_type},
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = json.loads(raw)
        text = data.get("transcript")
        if not isinstance(text, str):
            raise ProviderError("sarvam stt: no transcript in the response")
        detected = data.get("language_code") or language_hint
        return text, str(detected), latency_ms
