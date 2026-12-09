"""Gnani (Vachana) speech-to-text. Uses the standard library only.

One recording, at most 30 seconds, as a multipart form to ``/stt/v3``. The
"transcribe" format writes spoken numbers as digits ("₹5,000", "9876543210"),
which the mobile and amount readers take directly, as with Sarvam.
See app/providers/gnani.py for the rate limit and what was checked.
"""

from __future__ import annotations

import json
import time

from app.providers import gnani
from app.providers.router import ProviderError, encode_multipart, env_text
from app.providers.stt.base import SttProvider

DEFAULT_PATH = "/stt/v3"
DEFAULT_MODEL = "prisma-v3.0"
DEFAULT_FORMAT = "transcribe"
DEFAULT_MIME = "audio/wav"


class GnaniStt(SttProvider):
    name = "gnani"
    key_env = gnani.KEY_ENV
    default_languages = gnani.LANGUAGES

    def transcribe(self, audio_bytes: bytes, language_hint: str) -> tuple[str, str, int]:
        url = env_text(self.env, "GNANI_STT_URL", gnani.base_url(self.env) + DEFAULT_PATH)
        fields = {
            "language_code": language_hint,
            "model": env_text(self.env, "GNANI_STT_MODEL", DEFAULT_MODEL),
            "format": env_text(self.env, "GNANI_STT_FORMAT", DEFAULT_FORMAT),
        }
        # The file name's extension tells Gnani the format, so it stays ".wav".
        body, content_type = encode_multipart(fields, "audio_file", "audio.wav", audio_bytes, DEFAULT_MIME)
        started = time.perf_counter()
        raw, _ = self.with_key(
            lambda key: gnani.send(self.env, url, body, {"X-API-Key-ID": key, "Content-Type": content_type})
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = json.loads(raw)
        text = data.get("transcript")
        if not isinstance(text, str):
            raise ProviderError("gnani stt: no transcript in the response")
        detected = data.get("detected_language_code") or language_hint
        return text, str(detected), latency_ms
