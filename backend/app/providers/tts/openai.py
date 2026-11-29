"""OpenAI text-to-speech client. Uses the standard library only."""

from __future__ import annotations

import json
import time

from app.providers.router import ProviderError, env_float, env_text, http_post
from app.providers.tts.base import TtsProvider

# TODO: confirm against the provider docs
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_PATH = "/audio/speech"
DEFAULT_MODEL = "tts-1"
DEFAULT_VOICE = "alloy"
DEFAULT_FORMAT = "mp3"
DEFAULT_MIME = "audio/mpeg"


class OpenAiTts(TtsProvider):
    name = "openai"
    key_env = "OPENAI_API_KEY"

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        base = env_text(self.env, "OPENAI_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "OPENAI_TTS_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "OPENAI_TTS_MODEL", DEFAULT_MODEL)
        voice = env_text(self.env, "OPENAI_TTS_VOICE", DEFAULT_VOICE)
        fmt = env_text(self.env, "OPENAI_TTS_FORMAT", DEFAULT_FORMAT)
        mime = env_text(self.env, "OPENAI_TTS_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        payload = {"model": model, "input": text, "voice": voice, "response_format": fmt}
        started = time.perf_counter()
        audio, _ = http_post(
            url,
            json.dumps(payload).encode("utf-8"),
            {
                "Authorization": f"Bearer {self.api_key()}",
                "Content-Type": "application/json",
            },
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if not audio:
            raise ProviderError("openai tts: empty audio in the response")
        return audio, mime, latency_ms
