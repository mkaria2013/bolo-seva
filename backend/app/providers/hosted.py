"""Hosted speech: borrow the public Bolo Seva server's voice when this copy has no key.

A fresh clone runs with no ``.env`` file, so it has no Sarvam key, and the
speech would fall to the browser. Before that, these providers send the request
to the hosted Bolo Seva API (``HOSTED_SPEECH_URL``), which holds a Sarvam key
in its own settings and answers with Sarvam's text or audio. The key never
leaves that server and never appears in the repository.

* This is off unless it is asked for. The customer's voice is their own, so it
  does not leave the machine on a default. ``HOSTED_SPEECH_URL=on`` borrows the
  team's public deployment; a URL borrows that server instead.
* On the hosted server itself (Vercel sets ``VERCEL``) these providers stand
  aside, so the server never calls itself in a loop.
* When the hosted server cannot help (no key there, an outage, a timeout), it
  says so or fails, and the router moves on to the browser, as before.

Standard library only, like the other providers.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping

from app.providers.router import ProviderError, encode_multipart, env_float, http_post
from app.providers.stt.base import SttProvider
from app.providers.tts.base import TtsProvider

DEFAULT_HOSTED_URL = "https://bolo-seva-api.vercel.app"
OFF = {"off", "none", "false", "0", "no"}
# "on" asks for the team's deployment without writing the address out.
ON = {"on", "default", "yes", "true", "1"}


def hosted_url(env: Mapping[str, str]) -> str:
    """The hosted API's base URL, or "" when hosted speech is off here."""
    if env.get("VERCEL"):
        return ""  # this is the hosted server: never call ourselves
    raw = env.get("HOSTED_SPEECH_URL")
    if raw is None:
        return ""  # not asked for: the voice stays on this machine
    raw = raw.strip()
    if not raw:
        # docker-compose passes an unset variable as "": still not asked for.
        return ""
    low = raw.lower()
    if low in OFF:
        return ""
    if low in ON:
        return DEFAULT_HOSTED_URL
    return raw.rstrip("/")


class HostedStt(SttProvider):
    name = "hosted"
    key_env = None

    def has_key(self) -> bool:
        return bool(hosted_url(self.env))

    def transcribe(self, audio_bytes: bytes, language_hint: str) -> tuple[str, str, int]:
        base = hosted_url(self.env)
        if not base:
            raise ProviderError("hosted stt: off")
        body, content_type = encode_multipart({"language": language_hint}, "file", "audio.wav", audio_bytes, "audio/wav")
        started = time.perf_counter()
        raw, _ = http_post(base + "/api/speech/stt", body, {"Content-Type": content_type}, env_float(self.env, "HOSTED_SPEECH_TIMEOUT_S", 20.0))
        latency_ms = int((time.perf_counter() - started) * 1000)
        data = json.loads(raw)
        text = data.get("text")
        if data.get("use_browser") or not isinstance(text, str):
            raise ProviderError("hosted stt: the hosted server has no speech provider")
        return text, str(data.get("language") or language_hint), latency_ms


class HostedTts(TtsProvider):
    name = "hosted"
    key_env = None

    def has_key(self) -> bool:
        return bool(hosted_url(self.env))

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        base = hosted_url(self.env)
        if not base:
            raise ProviderError("hosted tts: off")
        started = time.perf_counter()
        raw, content_type = http_post(
            base + "/api/speech/tts",
            json.dumps({"text": text, "language": language}).encode("utf-8"),
            {"Content-Type": "application/json"},
            env_float(self.env, "HOSTED_SPEECH_TIMEOUT_S", 20.0),
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        if not content_type.startswith("audio/"):
            # The hosted server answered {"use_browser": true}: it has no voice either.
            raise ProviderError("hosted tts: the hosted server has no speech provider")
        return raw, content_type.split(";")[0], latency_ms
