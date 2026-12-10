"""Speak every fixed line of the agent once, before the first customer arrives.

This is a build-time tool. The lines it bakes are the ones that hold no
customer data: the copy deck in ``app/agent/strings.py`` minus the templates
with a slot to fill, plus the question for every box of every bundled form.
Each one is spoken once with a small local model and written as a wav beside a
manifest, which ``app/providers/tts/prebaked.py`` reads at runtime.

Why bake at all: on the keyless path the browser's own engine speaks, and it
reads Gujarati poorly; with a key, every prompt costs a round trip to somebody
else's API inside a turn the customer is waiting through. A prompt that was
spoken at build time costs a file read.

The model is sulabhkatiyar/indic-tiny-tts-gujarati (CC-BY-4.0, 22.5M
parameters, ONNX, no GPU) and its siblings for the other languages. It is not
a runtime dependency: install it only to bake.

    python -m pip install -r requirements-voice.txt
    python -I scripts/prebake_voice.py --dry-run
    python -I scripts/prebake_voice.py --language gu-IN

``--dry-run`` needs none of those packages: it only counts the lines and says
what the audio will cost on disk.

``--fetch-model`` also unpacks the model into ``voice_model/<language>/``, where
app/providers/tts/local.py finds it and speaks the lines that cannot be baked
because they hold a customer's own words. Add ``--no-bake`` for the model alone.

Credit the model in anything you ship: CC-BY-4.0 asks for attribution, and the
voices come from AI4Bharat's Rasa recordings (CC-BY-4.0 as well).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from collections.abc import Iterable, Sequence
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))  # ``python -I`` leaves the backend off the path.

from app.agent.strings import S, ask_question, lang_key, loc, t  # noqa: E402
from app.forms.models import LocalizedText  # noqa: E402
from app.forms.pack import PACKS_DIR  # noqa: E402
from app.providers.tts.prebaked import MANIFEST_NAME, line_key  # noqa: E402

# One model per language. Gujarati is the one this project was built for; the
# others are its siblings from the same collection, same licence and size.
MODELS: dict[str, str] = {
    "gu-IN": "sulabhkatiyar/indic-tiny-tts-gujarati",
    "hi-IN": "sulabhkatiyar/indic-tiny-tts-hindi",
    "mr-IN": "sulabhkatiyar/indic-tiny-tts-marathi",
    "en-IN": "sulabhkatiyar/indic-tiny-tts-english",
}
DEFAULT_LANGUAGES = ("gu-IN",)
DEFAULT_VOICE = "female"
SAMPLE_RATE = 24000
# 16-bit mono at 24 kHz: a second of speech is this many bytes on disk.
BYTES_PER_SECOND = SAMPLE_RATE * 2
# Roughly how long this model takes to read one character. Measured over the
# clips in docs, and only ever used to print an estimate.
SECONDS_PER_CHAR = 0.085


class Line:
    """One thing to say: the text, its language, and where it came from."""

    def __init__(self, language: str, text: str, source: str, english_fallback: bool) -> None:
        self.language = language
        self.text = " ".join(unicodedata.normalize("NFC", text).split())
        self.source = source
        self.english_fallback = english_fallback

    @property
    def key(self) -> str:
        return line_key(self.text, self.language)


def fixed_lines(languages: Sequence[str]) -> list[Line]:
    """Every entry of the copy deck that has no slot, in each language.

    An entry with a slot ("{value}. બરાબર?") is a template the agent fills with
    the customer's own words. Those are never baked.
    """
    out: list[Line] = []
    for key in sorted(S):
        entry = S[key]
        for language in languages:
            own = entry.get(lang_key(language))
            # t() falls back to English, and so do we: bake what the agent says.
            if "{" in (own if own is not None else entry["en"]):
                continue
            out.append(Line(language, t(key, language), f"strings:{key}", own is None))
    return out


def field_questions(languages: Sequence[str], packs_dir: Path = PACKS_DIR) -> list[Line]:
    """The question the agent asks for every box of every bundled form.

    Read straight from each pack's fieldmap.json, so this needs no PDF and no
    engine. The text is built the way app/agent/handlers/answer.py builds it.
    """
    out: list[Line] = []
    seen: set[tuple[str, str]] = set()
    for fieldmap in sorted(packs_dir.glob("*/fieldmap.json")):
        pack = fieldmap.parent.name
        data = json.loads(fieldmap.read_text(encoding="utf-8"))
        for field in data.get("fields") or []:
            raw = field.get("label")
            if not isinstance(raw, dict):
                continue
            label = LocalizedText(**raw)
            for language in languages:
                own = getattr(label, lang_key(language), None)
                text = ask_question(loc(label, language), language)
                if (language, text) in seen:
                    continue
                seen.add((language, text))
                out.append(Line(language, text, f"{pack}:{field.get('id')}", not own))
    return out


def collect(languages: Sequence[str], *, questions: bool = True) -> list[Line]:
    lines = fixed_lines(languages)
    if questions:
        lines += field_questions(languages)
    # One line can arrive twice (two forms with the same label). Keep the first.
    unique: dict[str, Line] = {}
    for line in lines:
        unique.setdefault(line.key, line)
    return list(unique.values())


def estimate_bytes(lines: Iterable[Line]) -> int:
    return int(sum(len(line.text) * SECONDS_PER_CHAR for line in lines) * BYTES_PER_SECOND)


def human(n: int) -> str:
    return f"{n / 1_000_000:.1f} MB" if n >= 1_000_000 else f"{n / 1000:.0f} KB"


def report(lines: Sequence[Line], languages: Sequence[str]) -> None:
    """What would be baked, without baking it."""
    print(f"languages: {', '.join(languages)}")
    for language in languages:
        mine = [line for line in lines if line.language == language]
        fallbacks = sum(1 for line in mine if line.english_fallback)
        print(f"  {language}: {len(mine):4d} lines, about {human(estimate_bytes(mine))} of wav")
        if fallbacks:
            print(
                f"    {fallbacks} of them have no {lang_key(language)} text and fall back to "
                "English. Baking makes that audible: fix the copy, not the bake."
            )
    print(f"total: {len(lines)} lines, about {human(estimate_bytes(lines))}")


def _speaker(model_dir: str):  # noqa: ANN202 - the model's own class, loaded lazily
    """The model's ONNX reader. Imported here so --dry-run needs none of it."""
    try:
        from huggingface_hub import snapshot_download
    except ModuleNotFoundError:  # pragma: no cover - a baking-only dependency
        raise SystemExit(
            "Baking needs onnxruntime, numpy and huggingface_hub:\n"
            "    python -m pip install -r requirements-voice.txt"
        ) from None
    local = Path(model_dir)
    if local.is_dir():
        folder = str(local)
    else:
        # The ONNX graphs are all we need; leave the PyTorch copy and the docs behind.
        folder = snapshot_download(
            model_dir, ignore_patterns=["*.safetensors", "samples/*", "assets/*"]
        )
    sys.path.insert(0, folder)  # the model ships its own small package
    from indic_tiny_tts import TinyTTSOnnx  # noqa: PLC0415

    return TinyTTSOnnx.from_pretrained(folder)


def fetch_models(languages: Sequence[str], root: Path, models: dict[str, str] | None = None) -> dict[str, str]:
    """Unpack the model of each language into ``root/<language>``, for the runtime.

    app/providers/tts/local.py reads that layout and speaks anything the baked
    audio does not cover. Returns the directory of each language it unpacked.
    """
    try:
        from huggingface_hub import snapshot_download
    except ModuleNotFoundError:  # pragma: no cover - a baking-only dependency
        raise SystemExit(
            "Fetching a model needs huggingface_hub:\n"
            "    python -m pip install -r requirements-voice.txt"
        ) from None
    models = {**MODELS, **(models or {})}
    out: dict[str, str] = {}
    for language in languages:
        repo = models.get(language)
        if repo is None:
            print(f"{language}: no model is listed for it. Skipped.")
            continue
        target = root / language
        print(f"{language}: unpacking {repo} into {target} ...")
        snapshot_download(
            repo,
            local_dir=str(target),
            ignore_patterns=["*.safetensors", "samples/*", "assets/*"],
        )
        size = sum(f.stat().st_size for f in target.rglob("*") if f.is_file())
        print(f"{language}: {human(size)} on disk")
        out[language] = str(target)
    return out


def bake(
    lines: Sequence[Line],
    out_dir: Path,
    *,
    voice: str = DEFAULT_VOICE,
    models: dict[str, str] | None = None,
) -> dict[str, object]:
    """Speak every line, write the wavs, return the manifest."""
    models = {**MODELS, **(models or {})}
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, object] = {
        "version": 1,
        "mime": "audio/wav",
        "voice": f"indic-tiny-tts/{voice}",
        "lines": {},
    }
    entries: dict[str, dict[str, str]] = manifest["lines"]  # type: ignore[assignment]
    written = total_bytes = 0
    for language in sorted({line.language for line in lines}):
        repo = models.get(language)
        if repo is None:
            print(f"{language}: no model is listed for it. Skipped.")
            continue
        mine = [line for line in lines if line.language == language]
        print(f"{language}: loading {repo} for {len(mine)} lines ...")
        tts = _speaker(repo)
        folder = out_dir / language
        folder.mkdir(exist_ok=True)
        started = time.perf_counter()
        for line in mine:
            path = folder / f"{line.key}.wav"
            tts.save_wav(tts.synthesize(line.text, voice=voice), str(path))
            entries[line.key] = {
                "file": f"{language}/{path.name}",
                "language": language,
                # The agent's own script, not anything a customer said.
                "text": line.text,
                "source": line.source,
            }
            written += 1
            total_bytes += path.stat().st_size
        print(f"{language}: {len(mine)} lines in {time.perf_counter() - started:.1f}s")
    (out_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"\n{written} lines, {human(total_bytes)} in {out_dir}")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--language",
        action="append",
        dest="languages",
        metavar="gu-IN",
        help="Bake this language. Repeatable. Default: gu-IN.",
    )
    parser.add_argument("--out", type=Path, default=BACKEND_DIR / "voice_cache")
    parser.add_argument("--voice", default=DEFAULT_VOICE, choices=("female", "male"))
    parser.add_argument(
        "--model",
        metavar="REPO_OR_DIR",
        help="Use this model for every language asked for, instead of the listed ones.",
    )
    parser.add_argument(
        "--no-questions",
        action="store_true",
        help="Bake only the copy deck, not the question for every box of every form.",
    )
    parser.add_argument("--limit", type=int, default=0, help="Bake at most this many lines.")
    parser.add_argument("--dry-run", action="store_true", help="Count the lines and stop.")
    parser.add_argument(
        "--fetch-model",
        action="store_true",
        help="Also unpack each language's model under --model-root, for app/providers/tts/local.py.",
    )
    parser.add_argument(
        "--no-bake",
        action="store_true",
        help="With --fetch-model: unpack the model and stop, baking nothing.",
    )
    parser.add_argument("--model-root", type=Path, default=BACKEND_DIR / "voice_model")
    args = parser.parse_args(argv)

    languages = tuple(args.languages or DEFAULT_LANGUAGES)
    lines = collect(languages, questions=not args.no_questions)
    lines.sort(key=lambda line: (line.language, line.source))
    if args.limit:
        lines = lines[: args.limit]
    report(lines, languages)
    if args.dry_run:
        return 0
    models = {language: args.model for language in languages} if args.model else None
    if args.fetch_model:
        # Bake from the copy we just unpacked, rather than downloading it twice.
        models = {**(models or {}), **fetch_models(languages, args.model_root, models)}
        if args.no_bake:
            return 0
    bake(lines, args.out, voice=args.voice, models=models)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
