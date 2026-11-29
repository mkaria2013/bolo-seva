"""OpenAI speech-to-text client. Uses the standard library only."""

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
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_PATH = "/audio/transcriptions"
DEFAULT_MODEL = "whisper-1"
DEFAULT_MIME = "audio/wav"


class OpenAiStt(SttProvider):
    name = "openai"
    key_env = "OPENAI_API_KEY"

    def transcribe(
        self, audio_bytes: bytes, language_hint: str
    ) -> tuple[str, str, int]:
        base = env_text(self.env, "OPENAI_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "OPENAI_STT_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "OPENAI_STT_MODEL", DEFAULT_MODEL)
        mime = env_text(self.env, "OPENAI_STT_AUDIO_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        # The API wants an ISO 639-1 code. "gu-IN" gives "gu".
        fields = {"model": model, "language": language_hint.split("-")[0]}
        body, content_type = encode_multipart(fields, "file", "audio", audio_bytes, mime)
        started = time.perf_counter()
        raw, _ = http_post(
            url,
            body,
            {
                "Authorization": f"Bearer {self.api_key()}",
                "Content-Type": content_type,
            },
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        text = json.loads(raw).get("text")
        if not isinstance(text, str):
            raise ProviderError("openai stt: no text in the response")
        # The plain response has no language field. We return the hint.
        return text, language_hint, latency_ms
