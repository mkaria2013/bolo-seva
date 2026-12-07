"""Fetch the local voices (app/providers/tts/local.py), once.

    python scripts/get_voices.py            # Gujarati, Hindi, English, Marathi
    python scripts/get_voices.py gu en      # only these

In Docker:

    docker compose exec backend python scripts/get_voices.py

Each voice is one model of about 110 MB, saved under LOCAL_TTS_DIR (default
/srv/voices; in Docker that is a volume, so a rebuild keeps them). After that
no network is needed to speak.

The voices are Meta's MMS text-to-speech models, converted for sherpa-onnx and
published at huggingface.co/willwade/mms-tts-multilingual-models-onnx. Their
licence is CC-BY-NC 4.0: use them for a demo or a study, not in a paid service.
"""

from __future__ import annotations

import os
import sys
import urllib.request
from pathlib import Path

SOURCE = "https://huggingface.co/willwade/mms-tts-multilingual-models-onnx/resolve/main"
VOICES = {"gu": "guj", "hi": "hin", "en": "eng", "mr": "mar"}
FILES = ("tokens.txt", "model.onnx")
SMALLEST_MODEL = 50 * 1024 * 1024  # a model far below this is a failed download, not a voice


def fetch(voice: str, root: Path) -> bool:
    folder = root / voice
    folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        target = folder / name
        if target.is_file() and (name != "model.onnx" or target.stat().st_size > SMALLEST_MODEL):
            continue
        part = target.with_suffix(target.suffix + ".part")
        print(f"  {voice}/{name} ...", flush=True)
        try:
            urllib.request.urlretrieve(f"{SOURCE}/{voice}/{name}", part)  # noqa: S310 - a fixed https address
        except OSError as exc:
            print(f"  could not fetch {voice}/{name}: {exc}")
            part.unlink(missing_ok=True)
            return False
        if name == "model.onnx" and part.stat().st_size < SMALLEST_MODEL:
            print(f"  {voice}/{name} came back too small; not kept.")
            part.unlink(missing_ok=True)
            return False
        part.replace(target)
    return True


def main(argv: list[str]) -> int:
    root = Path(os.environ.get("LOCAL_TTS_DIR", "").strip() or "/srv/voices")
    wanted = argv or list(VOICES)
    unknown = [code for code in wanted if code not in VOICES]
    if unknown:
        print(f"Unknown language: {', '.join(unknown)}. Choose from: {', '.join(VOICES)}.")
        return 2
    print(f"Voices go to {root}")
    ok = True
    for code in wanted:
        done = fetch(VOICES[code], root)
        print(f"{code}: {'ready' if done else 'NOT ready'}")
        ok = ok and done
    if ok:
        print("\nPut TTS_CHAIN=local,browser in .env and restart to speak with these voices.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
