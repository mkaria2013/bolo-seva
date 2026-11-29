"""Sarvam speech-to-text client. Uses the standard library only."""

from __future__ import annotations

import json
import time

from app.providers.router import (
    ProviderError,
    encode_multipart,
    env_float,
    env_text,
    http_post,
)
from app.providers.stt.base import SttProvider

# TODO: confirm against the provider docs
DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_PATH = "/speech-to-text"
DEFAULT_MODEL = "saarika:v2.5"
DEFAULT_MIME = "audio/wav"


class SarvamStt(SttProvider):
    name = "sarvam"
    key_env = "SARVAM_API_KEY"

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
            "audio",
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
