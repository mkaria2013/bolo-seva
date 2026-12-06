"""ElevenLabs (Scribe) speech-to-text client. Uses the standard library only.

Scribe lists Gujarati among its languages. Unlike the voice side, nothing
about the accent matters here: it is listening, not speaking.

``numbers_format: digits`` is asked for on purpose. A caller says a mobile
number or an amount out loud, and the mobile and amount readers in this
application take digits. A transcript that spells the numbers out in words
would be refused by them, so the model is told to write them as digits.
"""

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

DEFAULT_BASE_URL = "https://api.elevenlabs.io"
DEFAULT_PATH = "/v1/speech-to-text"
# scribe_v3 is the current batch model, and the only one that takes
# numbers_format. One answer at a time is a batch, so the realtime models
# would buy latency this path does not need.
DEFAULT_MODEL = "scribe_v3"
DEFAULT_MIME = "audio/wav"


def short_code(language: str) -> str:
    """"gu-IN" -> "gu". Scribe takes the ISO 639-1 code, or the 639-3 one."""
    return language.split("-", 1)[0].strip().lower()


class ElevenLabsStt(SttProvider):
    name = "elevenlabs"
    key_env = "ELEVENLABS_API_KEY"
    # ELEVENLABS_STT_LANGUAGES overrides this list.
    default_languages = LANGUAGES_WITH_MARATHI

    def transcribe(self, audio_bytes: bytes, language_hint: str) -> tuple[str, str, int]:
        base = env_text(self.env, "ELEVENLABS_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "ELEVENLABS_STT_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "ELEVENLABS_STT_MODEL", DEFAULT_MODEL)
        mime = env_text(self.env, "ELEVENLABS_STT_AUDIO_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        body, content_type = encode_multipart(
            {
                "model_id": model,
                "language_code": short_code(language_hint),
                # A spoken "nine eight seven..." has to come back as 987...
                "numbers_format": "digits",
            },
            "file",
            "audio.wav",
            audio_bytes,
            mime,
        )
        started = time.perf_counter()
        raw, _ = http_post(
            url,
            body,
            {"xi-api-key": self.api_key(), "Content-Type": content_type},
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = json.loads(raw)
        text = data.get("text")
        if not isinstance(text, str):
            raise ProviderError("elevenlabs stt: no transcript in the response")
        # Scribe answers ISO 639-3 ("guj"), the rest of the application uses the
        # full tag it asked for. The hint is kept unless nothing came back.
        detected = data.get("language_code") or language_hint
        return text, str(detected), latency_ms
