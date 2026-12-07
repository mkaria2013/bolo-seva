"""A voice that runs on this machine: no key, no network, nothing sent anywhere.

The other voices are cloud services. This one is a small speech model per
language (Meta's MMS text-to-speech, run by sherpa-onnx on the CPU), read from
files on disk. It is weaker than a cloud voice: one plain speaker, 16 kHz, no
feeling for a question. It is here for a machine with no internet, and for
anyone who will not send a customer's words to a provider.

It is off unless asked for. Put ``local`` in the chain (``TTS_CHAIN=local,browser``),
install the engine (``pip install sherpa-onnx``, or build the image with
``WITH_LOCAL_VOICE=1``) and fetch the voices (``python scripts/get_voices.py``).
Until both are there the provider says it is not ready and the chain moves on,
so a machine without them behaves exactly as before.

Unlike the browser's voice this one is made on the server, so a phone call and
a WhatsApp voice reply can use it.

The models carry Meta's CC-BY-NC 4.0 licence: fine for a demo or a study,
not for a paid service.

Nothing here logs the text or the sound.
"""

from __future__ import annotations

import io
import threading
import time
import wave
from array import array
from pathlib import Path
from typing import Any

from app.language.speakable import ENGLISH, PAUSE, VOICE, speakable
from app.providers.tts.base import TtsProvider

DEFAULT_DIR = "/srv/voices"
RATE = 16_000  # what the MMS voices produce
FILES = ("model.onnx", "tokens.txt")

_engines: dict[str, Any] = {}
_lock = threading.Lock()


def _engine_installed() -> bool:
    try:
        import sherpa_onnx  # noqa: F401
    except Exception:
        return False
    return True


class LocalTts(TtsProvider):
    name = "local"
    key_env = None
    client_side = False

    def _dir(self) -> Path:
        return Path(self.env.get("LOCAL_TTS_DIR", "").strip() or DEFAULT_DIR)

    def _has(self, voice: str) -> bool:
        folder = self._dir() / voice
        return all((folder / name).is_file() for name in FILES)

    @property
    def languages(self) -> tuple[str, ...]:
        """The languages whose voice is on disk. With none, the chain skips this provider."""
        if not _engine_installed():
            return ()
        return tuple(language for language, voice in VOICE.items() if self._has(voice))

    def has_key(self) -> bool:
        return bool(self.languages)

    def _engine(self, voice: str) -> Any:
        """The loaded model of one voice. Loading takes a second, so it is kept."""
        import sherpa_onnx

        key = f"{self._dir()}/{voice}"
        with _lock:
            engine = _engines.get(key)
            if engine is None:
                folder = self._dir() / voice
                threads = max(1, int(self.env.get("LOCAL_TTS_THREADS", "2") or 2))
                config = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=str(folder / "model.onnx"), tokens=str(folder / "tokens.txt")
                        ),
                        num_threads=threads,
                        provider="cpu",
                    )
                )
                engine = _engines[key] = sherpa_onnx.OfflineTts(config)
        return engine

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        started = time.perf_counter()
        own = VOICE.get(language, ENGLISH)
        if not self._has(own):
            raise RuntimeError("the voice of this language is not installed")
        speed = float(self.env.get("LOCAL_TTS_SPEED", "1.0") or 1.0)
        sound = array("h")
        for voice, words in speakable(text, language):
            if voice == PAUSE:
                sound.extend([0] * (RATE * int(words) // 1000))
                continue
            # An English word with no English voice installed: the language's own voice
            # skips the letters it does not know, which is better than refusing the sentence.
            use = voice if self._has(voice) else own
            made = self._engine(use).generate(words, sid=0, speed=speed)
            sound.extend(int(max(-1.0, min(1.0, sample)) * 32767) for sample in made.samples)
        if not sound:
            raise RuntimeError("nothing to say")
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(RATE)
            wav.writeframes(sound.tobytes())
        return out.getvalue(), "audio/wav", int((time.perf_counter() - started) * 1000)
