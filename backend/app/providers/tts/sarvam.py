"""Sarvam text-to-speech client. Uses the standard library only."""

from __future__ import annotations

import base64
import json
import time

from app.providers.router import ProviderError, env_float, env_text, http_post
from app.providers.tts.base import TtsProvider

# TODO: confirm against the provider docs
DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_PATH = "/text-to-speech"
DEFAULT_MODEL = "bulbul:v2"
DEFAULT_SPEAKER = "anushka"
DEFAULT_MIME = "audio/wav"


def parse_speakers(raw: str) -> dict[str, str]:
    """Parse "gu-IN=anushka,hi-IN=manisha" into a dict. A bad pair is dropped."""
    result: dict[str, str] = {}
    for pair in raw.split(","):
        lang, sep, speaker = pair.partition("=")
        if sep and lang.strip() and speaker.strip():
            result[lang.strip()] = speaker.strip()
    return result


class SarvamTts(TtsProvider):
    name = "sarvam"
    key_env = "SARVAM_API_KEY"

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        base = env_text(self.env, "SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "SARVAM_TTS_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "SARVAM_TTS_MODEL", DEFAULT_MODEL)
        speakers = parse_speakers(self.env.get("SARVAM_TTS_SPEAKERS", ""))
        speaker = speakers.get(language, DEFAULT_SPEAKER)
        mime = env_text(self.env, "SARVAM_TTS_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        payload = {
            "inputs": [text],
            "target_language_code": language,
            "speaker": speaker,
            "model": model,
        }
        started = time.perf_counter()
        raw, _ = http_post(
            url,
            json.dumps(payload).encode("utf-8"),
            {
                "api-subscription-key": self.api_key(),
                "Content-Type": "application/json",
            },
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        audios = json.loads(raw).get("audios")
        if not isinstance(audios, list) or not audios:
            raise ProviderError("sarvam tts: no audio in the response")
        return base64.b64decode(audios[0]), mime, latency_ms
