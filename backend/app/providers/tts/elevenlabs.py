"""ElevenLabs text-to-speech client. Uses the standard library only.

The account's own voice list was read on 6 December 2026 (``GET /v1/voices``,
21 voices). Every pre-made voice on it is American, British or Australian:
there is no Indian voice, and none at all for Gujarati. ElevenLabs will speak
Gujarati words with those voices, but it speaks them with a foreign accent.
Sarvam has native Gujarati voices, so Sarvam stays ahead of this provider in
the chain and this one fills the gap when Sarvam has no key.

The audio comes back as raw PCM at 16 kHz, the rate the rest of the
application works in, and a WAV header is put on it here. A phone call cannot
play MP3, and asking for ``wav_44100`` instead would mean sending nearly
three times the bytes and resampling them back down.
"""

from __future__ import annotations

import json
import time
import urllib.parse

from app.providers.router import LANGUAGES_WITH_MARATHI, ProviderError, env_float, env_text, http_post
from app.providers.tts.base import TtsProvider

# The telephony module owns the WAV header, and it is standard library only,
# so there is no cycle and no second copy of the same twelve lines.
from app.telephony.audio import RATE, pcm_to_wav

DEFAULT_BASE_URL = "https://api.elevenlabs.io"
DEFAULT_PATH = "/v1/text-to-speech"
# eleven_v4 is the current model and the one that takes language_code.
# eleven_multilingual_v2 ignores it, which would leave the language to chance.
DEFAULT_MODEL = "eleven_v4"
# George. From the account's own pre-made list, so no plan refuses it: a Voice
# Library voice answers 402 on a free plan. ELEVENLABS_TTS_VOICES overrides it
# per language, in the same shape as SARVAM_TTS_SPEAKERS.
DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"
DEFAULT_VOICES: dict[str, str] = {}
# Raw PCM at the application's own rate: no resampling, and the smallest body.
OUTPUT_FORMAT = f"pcm_{RATE}"
DEFAULT_MIME = "audio/wav"


def parse_voices(raw: str) -> dict[str, str]:
    """Parse "gu-IN=<voice id>,hi-IN=<voice id>" into a dict. A bad pair is dropped."""
    result: dict[str, str] = {}
    for pair in raw.split(","):
        lang, sep, voice = pair.partition("=")
        if sep and lang.strip() and voice.strip():
            result[lang.strip()] = voice.strip()
    return result


def short_code(language: str) -> str:
    """"gu-IN" -> "gu". ElevenLabs takes the ISO 639-1 code, not the full tag."""
    return language.split("-", 1)[0].strip().lower()


class ElevenLabsTts(TtsProvider):
    name = "elevenlabs"
    key_env = "ELEVENLABS_API_KEY"
    # ElevenLabs lists Gujarati, Hindi, Marathi and English among its languages.
    # Only the accent is wrong, not the language. ELEVENLABS_TTS_LANGUAGES
    # overrides this list.
    default_languages = LANGUAGES_WITH_MARATHI

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        base = env_text(self.env, "ELEVENLABS_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        model = env_text(self.env, "ELEVENLABS_TTS_MODEL", DEFAULT_MODEL)
        voices = {**DEFAULT_VOICES, **parse_voices(self.env.get("ELEVENLABS_TTS_VOICES", ""))}
        voice = voices.get(language) or env_text(self.env, "ELEVENLABS_TTS_VOICE", DEFAULT_VOICE)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        url = f"{base}{DEFAULT_PATH}/{urllib.parse.quote(voice)}?output_format={OUTPUT_FORMAT}"
        payload = {
            "text": text,
            "model_id": model,
            # Without this the model guesses the language from the script, which
            # it gets wrong on a short answer such as a name.
            "language_code": short_code(language),
        }
        started = time.perf_counter()
        raw, _ = http_post(
            url,
            json.dumps(payload).encode("utf-8"),
            {"xi-api-key": self.api_key(), "Content-Type": "application/json"},
            timeout,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if not raw:
            raise ProviderError("elevenlabs tts: no audio in the response")
        return pcm_to_wav(raw, RATE), DEFAULT_MIME, latency_ms
