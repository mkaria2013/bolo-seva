"""Sarvam text-to-speech client. Uses the standard library only."""

from __future__ import annotations

import base64
import json
import time

from app.providers.router import LANGUAGES_WITH_MARATHI, ProviderError, env_float, env_text, http_post
from app.providers.tts.base import TtsProvider

# Checked with live calls on 30 Nov 2026. bulbul:v2 is deprecated (HTTP 400), and the
# speaker "anushka" no longer exists. The Gujarati voices work with bulbul:v4-flash only.
DEFAULT_BASE_URL = "https://api.sarvam.ai"
DEFAULT_PATH = "/text-to-speech"
DEFAULT_MODEL = "bulbul:v4-flash"
# One voice per language; SARVAM_TTS_SPEAKERS ("gu-IN=...,hi-IN=...") overrides them.
DEFAULT_SPEAKERS = {
    "gu-IN": "pooja_gu_customer",
    "en-IN": "simran_en_customer",
    "hi-IN": "ritu_hi_banking",
    # Marathi: the name is from Sarvam's list of bulbul:v4-flash voices (docs.sarvam.ai,
    # read on 2 Dec 2026). Not yet checked with a live call. A voice the model does not
    # know answers HTTP 400, which the router treats as a bad request: the next provider
    # in the chain (in the end the browser) speaks, and Sarvam stays on for the others.
    "mr-IN": "ishita_mr_conversational",
}
DEFAULT_SPEAKER = "pooja_gu_customer"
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
    # "mr-IN" is one of the language codes of Sarvam's text-to-speech reference.
    default_languages = LANGUAGES_WITH_MARATHI

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        base = env_text(self.env, "SARVAM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
        url = env_text(self.env, "SARVAM_TTS_URL", base + DEFAULT_PATH)
        model = env_text(self.env, "SARVAM_TTS_MODEL", DEFAULT_MODEL)
        speakers = {**DEFAULT_SPEAKERS, **parse_speakers(self.env.get("SARVAM_TTS_SPEAKERS", ""))}
        speaker = speakers.get(language, DEFAULT_SPEAKER)
        mime = env_text(self.env, "SARVAM_TTS_MIME", DEFAULT_MIME)
        timeout = env_float(self.env, "PROVIDER_HTTP_TIMEOUT_S", 30.0)
        payload = {
            "text": text,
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
