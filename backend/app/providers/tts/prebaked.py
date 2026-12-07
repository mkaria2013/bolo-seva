"""Text-to-speech from audio baked before the first customer arrives.

Most of what the agent says holds no customer data: the greeting, the consent
question, the closing line, and the question for every box of every form. Each
of those is a fixed string, so it can be spoken once at build time and read
from disk forever after. ``scripts/prebake_voice.py`` writes that audio and a
manifest beside it; this provider reads the manifest and hands the bytes back.

It needs no key and makes no network call, so it serves a clone with no keys at
all, and it answers in the time a file read takes rather than a round trip to
somebody's API. A line that was never baked, such as a read-back holding the
customer's own name, is not an error here: the provider says it cannot serve
that one line, stays healthy, and the router moves on down the chain.

The audio is whatever the baking script produced. Put this provider *below* a
keyed one in TTS_CHAIN, never above it: a chain that reads prompts from disk in
one voice and speaks read-backs in another changes voice mid-sentence.
"""

from __future__ import annotations

import hashlib
import json
import time
import unicodedata
from collections.abc import Mapping
from pathlib import Path

from app.providers.router import (
    LANGUAGES_WITH_MARATHI,
    ProviderHttpError,
    env_text,
)
from app.providers.tts.base import TtsProvider

# backend/app/providers/tts/prebaked.py -> backend/
BACKEND_DIR = Path(__file__).resolve().parents[3]
DEFAULT_DIR = BACKEND_DIR / "voice_cache"
MANIFEST_NAME = "manifest.json"
DEFAULT_MIME = "audio/wav"

# A miss is not a sick provider: this text simply is not in the baked set. 422 is
# one of the router's CLIENT_ERRORS, the statuses that never start a cooldown, so
# one unbaked line cannot switch the whole cache off for the lines that are baked.
MISS_STATUS = 422


def line_key(text: str, language: str) -> str:
    """The manifest key of one line. Whitespace and Unicode form do not matter.

    Gujarati text can reach us composed either way round, and the copy deck gains
    and loses line breaks as it is edited, so neither may decide a cache miss.
    """
    tidy = " ".join(unicodedata.normalize("NFC", text).split())
    digest = hashlib.sha256(f"{language}\n{tidy}".encode()).hexdigest()
    return digest[:16]


class Manifest:
    """What one baked directory holds. Read once, then kept until the file changes."""

    def __init__(self, directory: Path, data: Mapping[str, object]) -> None:
        self.directory = directory
        self.mime = str(data.get("mime") or DEFAULT_MIME)
        self.voice = str(data.get("voice") or "")
        lines = data.get("lines")
        self.lines: dict[str, dict[str, str]] = {}
        if isinstance(lines, dict):
            for key, entry in lines.items():
                if isinstance(entry, dict) and isinstance(entry.get("file"), str):
                    self.lines[str(key)] = {
                        "file": str(entry["file"]),
                        "language": str(entry.get("language") or ""),
                    }

    def languages(self) -> set[str]:
        return {entry["language"] for entry in self.lines.values() if entry["language"]}

    def path_of(self, key: str) -> Path | None:
        entry = self.lines.get(key)
        if entry is None:
            return None
        # Only ever a name the baking script wrote; keep it inside the directory anyway.
        candidate = (self.directory / entry["file"]).resolve()
        root = self.directory.resolve()
        if root not in candidate.parents:
            return None
        return candidate


_EMPTY = Manifest(DEFAULT_DIR, {})
# (directory, mtime_ns) -> Manifest. The router rebuilds providers for every call,
# so the manifest must outlive the provider object or we read the file each turn.
_cache: dict[tuple[str, int], Manifest] = {}


def load_manifest(directory: Path) -> Manifest:
    """The manifest of ``directory``, or an empty one when there is nothing baked."""
    path = directory / MANIFEST_NAME
    try:
        stamp = path.stat().st_mtime_ns
    except OSError:
        return _EMPTY
    hit = _cache.get((str(directory), stamp))
    if hit is not None:
        return hit
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        # A half-written or hand-edited manifest must not take the voice down.
        return _EMPTY
    manifest = Manifest(directory, data if isinstance(data, dict) else {})
    _cache.clear()  # one directory per process in practice; never grow without bound
    _cache[(str(directory), stamp)] = manifest
    return manifest


def forget_manifests() -> None:
    """Drop the cached manifests. For the tests, and after a fresh bake."""
    _cache.clear()


class PrebakedTts(TtsProvider):
    name = "prebaked"
    key_env = None
    # Whichever languages were baked decides the real answer; see supports().
    default_languages = LANGUAGES_WITH_MARATHI

    def directory(self) -> Path:
        return Path(env_text(self.env, "TTS_PREBAKE_DIR", str(DEFAULT_DIR)))

    def manifest(self) -> Manifest:
        return load_manifest(self.directory())

    def supports(self, language: str) -> bool:
        """True only when this language has baked lines, so an empty cache is skipped.

        Without this the router would call the provider for every turn of a
        language nobody baked, and every one of those calls would miss.
        """
        return super().supports(language) and language in self.manifest().languages()

    def synthesize(self, text: str, language: str) -> tuple[bytes, str, int]:
        started = time.perf_counter()
        manifest = self.manifest()
        path = manifest.path_of(line_key(text, language))
        if path is None:
            raise ProviderHttpError("prebaked: this line is not baked", MISS_STATUS)
        try:
            audio = path.read_bytes()
        except OSError:
            # The manifest promised a file that is not there. Let the chain carry on.
            raise ProviderHttpError("prebaked: the baked file is missing", MISS_STATUS) from None
        if not audio:
            raise ProviderHttpError("prebaked: the baked file is empty", MISS_STATUS)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return audio, manifest.mime, latency_ms
