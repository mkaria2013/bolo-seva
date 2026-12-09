"""Gnani (Vachana) text-to-speech. Uses the standard library only.

JSON to ``/api/v1/tts/inference``; the answer is the audio itself, a WAV.
It reads an amount, a date or a mobile number written in digits by itself.
See app/providers/gnani.py for the rate limit and what was checked.
"""

from __future__ import annotations

import json
import time

from app.providers import gnani
from app.providers.router import ProviderError, env_text
from app.providers.tts.base import TtsProvider
from app.providers.tts.sarvam import parse_speakers

DEFAULT_PATH = "/api/v1/tts/inference"
# timbre-v3.0 was the clearer and the quicker of the two models in the check of
# 9 December 2026. Its voices speak every language; one voice for all of them
# keeps the agent the same person when the customer changes language.
DEFAULT_MODEL = "timbre-v3.0"
DEFAULT_VOICE = "Kalpana"
DEFAULT_MIME = "audio/wav"
SAMPLE_RATE = 24_000
MAX_CHARS = 2_048  # Gnani's limit for one request


class GnaniTts(TtsProvider):
    name = "gnani"
    key_env = gnani.KEY_ENV
    default_languages = gnani.LANGUAGES

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        if len(text) > MAX_CHARS:
            raise ProviderError("gnani tts: the text is longer than one request takes")
        url = env_text(self.env, "GNANI_TTS_URL", gnani.base_url(self.env) + DEFAULT_PATH)
        # GNANI_TTS_VOICES ("gu-IN=Kalpana,hi-IN=Shivani") names a voice per language.
        voices = parse_speakers(self.env.get("GNANI_TTS_VOICES", ""))
        payload = {
            "text": text,
            "model": env_text(self.env, "GNANI_TTS_MODEL", DEFAULT_MODEL),
            "voice": voices.get(language, env_text(self.env, "GNANI_TTS_VOICE", DEFAULT_VOICE)),
            "language": language,
            "audio_config": {
                "container": "wav",
                "encoding": "linear_pcm",
                "sample_rate": SAMPLE_RATE,
                "num_channels": 1,
                "sample_width": 2,
            },
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        started = time.perf_counter()
        audio, _ = self.with_key(
            lambda key: gnani.send(self.env, url, body, {"X-API-Key-ID": key, "Content-Type": "application/json"})
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if audio[:4] != b"RIFF":
            raise ProviderError("gnani tts: the answer is not audio")
        return audio, DEFAULT_MIME, latency_ms
