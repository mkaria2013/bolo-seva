"""Text-to-speech from a small model running in this process.

The model is indic-tiny-tts: 22.5M parameters per language, ONNX, CPU only,
about 11x faster than real time on one core. That puts every sentence the agent
says between 0.07 s ("one moment") and 1.1 s (an Aadhaar number, read out digit
by digit, which is the longest thing it ever says) - all of it inside the second
and a half the voice loop waits before it plays a filler. So a copy with no key
at all can answer inside the turn instead of handing the text to the browser's
own engine, which reads Gujarati poorly and sends it to whoever made the browser.

Nothing is written down. A read-back holds the customer's name and mobile
number, and this provider keeps that audio in memory for exactly as long as
the turn needs it. The lines that *can* be stored, because they hold nothing of
anyone's, are the ones scripts/prebake_voice.py bakes; the ``prebaked``
provider serves those from disk and sits above this one in the chain.

The model is not a dependency of the image. Without it this provider supports
no language and the router steps over it, the same as before it existed:

    pip install -r requirements-voice.txt
    python -I scripts/prebake_voice.py --fetch-model --no-bake --language gu-IN
"""

from __future__ import annotations

import array
import io
import logging
import sys
import threading
import time
import wave
from collections.abc import Mapping
from pathlib import Path

from app.providers.router import ProviderError, env_text
from app.providers.tts.base import TtsProvider

log = logging.getLogger(__name__)

# backend/app/providers/tts/local.py -> backend/
BACKEND_DIR = Path(__file__).resolve().parents[3]
# One directory per language inside it: voice_model/gu-IN, voice_model/hi-IN, ...
DEFAULT_MODEL_ROOT = BACKEND_DIR / "voice_model"
DEFAULT_VOICE = "female"
DEFAULT_MIME = "audio/wav"
SAMPLE_RATE = 24000
# The model is small enough that one thread is its fastest setting; the router's
# pool is what runs two turns at once, and eight copies fighting for the cores
# would make every one of them slower.
THREADS = 1
# One word per language, spoken at startup and thrown away, to settle the ONNX
# session before a customer is waiting on it. "Yes" in each: short, and the
# first word the agent listens for anyway.
WARM_WORD = {"gu-IN": "હા", "hi-IN": "हां", "mr-IN": "हो", "en-IN": "yes"}

# language -> the loaded model. Loading takes about half a second, so it happens
# once per language per process, behind a lock, and never inside two turns at once.
_models: dict[str, object] = {}
_lock = threading.Lock()


def model_dir(root: Path, language: str) -> Path:
    return root / language


def is_model(path: Path) -> bool:
    """Does this look like an unpacked indic-tiny-tts? No import, no load."""
    return (path / "config.json").is_file() and (path / "indic_tiny_tts").is_dir()


def load_model(path: Path):  # noqa: ANN201 - the model's own class
    """Load the ONNX reader from ``path``. Raises ProviderError when it cannot.

    Each download ships the runtime as a package of its own, and that package
    imports itself by name, so one copy of it serves the whole process: the
    first model directory loaded provides the code, and every later one provides
    only its own weights, which is what ``from_pretrained`` reads from the path.
    Every language of this collection ships the same version of that code.
    """
    if not is_model(path):
        raise ProviderError("local tts: no model is unpacked there")
    added = False
    try:
        if "indic_tiny_tts" not in sys.modules:
            sys.path.insert(0, str(path))
            added = True
        from indic_tiny_tts import TinyTTSOnnx
    except ImportError as exc:  # onnxruntime missing, or the download is incomplete
        # Leave nothing half-imported behind, or every later turn fails the same way.
        sys.modules.pop("indic_tiny_tts", None)
        if added:
            sys.path.remove(str(path))
        raise ProviderError(f"local tts: the model cannot be loaded ({type(exc).__name__})") from exc
    try:
        return TinyTTSOnnx.from_pretrained(str(path), threads=THREADS)
    except Exception as exc:  # noqa: BLE001 - a half-finished download, a config we cannot read
        raise ProviderError(f"local tts: the model cannot be read ({type(exc).__name__})") from exc


def get_model(path: Path, language: str):  # noqa: ANN201 - the model's own class
    with _lock:
        model = _models.get(language)
        if model is None:
            model = _models[language] = load_model(path)
        return model


def forget_models() -> None:
    """Drop the loaded models. For the tests, and after a model is replaced."""
    with _lock:
        _models.clear()


def ready_languages(environ: Mapping[str, str] | None = None) -> list[str]:
    """The languages with a model unpacked. A look at the filesystem, nothing more."""
    speaker = LocalTts(environ)
    return [language for language in speaker.languages if speaker.supports(language)]


def warm(environ: Mapping[str, str] | None = None) -> list[str]:
    """Load the models and say one word with each. Returns the languages readied.

    Loading costs most of a second, and the first sentence a loaded model is
    asked for on a given thread costs about as much again while the runtime
    builds what it reuses afterwards. The first sentence this provider ever sees
    is a read-back, in the middle of a conversation: paying either there puts
    that turn past the second and a half the voice loop waits before it plays a
    filler, and the customer hears "one moment" for no reason.

    So the server starts by doing it, on the same pool of threads the router
    will use (ProviderRouter.acall hands its work to asyncio.to_thread), and
    throws the word away. A copy with no model unpacked does none of this and
    gets an empty list.

    Nothing here raises. A model that will not load has logged why, the voice
    falls back exactly as it would have, and the app starts either way.
    """
    speaker = LocalTts(environ)
    ready: list[str] = []
    for language in ready_languages(environ):
        try:
            get_model(model_dir(speaker.root(), language), language)
            speaker.synthesize(WARM_WORD.get(language, "yes"), language)
        except Exception as exc:  # noqa: BLE001 - startup must not fail for this
            log.warning("The local voice for %s did not load: %s", language, type(exc).__name__)
        else:
            ready.append(language)
            log.info("The local voice for %s is ready.", language)
    return ready


def _pcm16(samples) -> bytes:
    """Float samples in -1..1 as little-endian 16-bit PCM.

    NumPy arrives with the model, so it does the work when it is here. The
    standard-library path is for a copy that has no model and only wants the
    packing, which is how the tests reach it.
    """
    try:
        import numpy as np
    except ModuleNotFoundError:
        pcm = array.array("h", (int(max(-1.0, min(1.0, s)) * 32767.0) for s in samples))
        if sys.byteorder == "big":
            pcm.byteswap()
        return pcm.tobytes()
    return (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def wav_bytes(samples, sample_rate: int = SAMPLE_RATE) -> bytes:
    """The model's float samples as a 16-bit PCM WAV, in memory.

    The model has a method that writes a file, and the audio of a read-back is
    not ours to leave lying about, so the bytes stay here and go to the browser.
    """
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(_pcm16(samples))
    return buffer.getvalue()


class LocalTts(TtsProvider):
    name = "local"
    key_env = None
    # Whichever languages have a model on disk decides the real answer; see supports().
    default_languages = ("gu-IN", "hi-IN", "en-IN", "mr-IN")

    def root(self) -> Path:
        return Path(env_text(self.env, "TTS_LOCAL_MODEL_DIR", str(DEFAULT_MODEL_ROOT)))

    def voice(self) -> str:
        chosen = env_text(self.env, "TTS_LOCAL_VOICE", DEFAULT_VOICE)
        return chosen if chosen in ("female", "male") else DEFAULT_VOICE

    def supports(self, language: str) -> bool:
        """True only where a model is unpacked, so a copy without one is skipped.

        This is a look at the filesystem, not an import: asking the question must
        not cost the half second that loading the model costs.
        """
        return super().supports(language) and is_model(model_dir(self.root(), language))

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        started = time.perf_counter()
        model = get_model(model_dir(self.root(), language), language)
        samples = model.synthesize(text, voice=self.voice())
        if samples is None or not len(samples):
            raise ProviderError("local tts: the model returned no audio")
        audio = wav_bytes(samples, getattr(model, "sample_rate", SAMPLE_RATE))
        latency_ms = int((time.perf_counter() - started) * 1000)
        return audio, DEFAULT_MIME, latency_ms
