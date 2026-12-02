"""Accuracy benchmark: did the engine end up with the right value?

    python -m benchmark.run --text                 # written transcripts, no audio, no key
    python -m benchmark.run --audio D:/recordings  # recordings, each speech provider

The number that matters to a customer is not the word error rate of the
recogniser. It is whether the box on the form holds the right value after the
engine read the answer. So every answer goes through ``app.agent.extract`` and
the result is compared with the canonical value the prompt expects.

Two modes, two different claims, never mixed in the report:

* text mode feeds written transcripts (what a recogniser plausibly returns)
  to the extraction layer. It measures the extraction rules. It is not a
  speech accuracy number.
* audio mode sends real recordings to each speech provider, then extracts.
  That is the speech number. With no recordings it says "not measured".

Privacy: an audio run keeps counts, latencies and prompt ids only. A
transcript or an extracted value from a recording is never stored, printed
or written: a speaker's voice and words are personal data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
import wave
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:  # "python benchmark/run.py" must work too
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.extract import extract  # noqa: E402
from app.clock import today as india_today  # noqa: E402
from app.forms.models import FieldDef, FieldMap, FieldType, FieldValue  # noqa: E402
from app.forms.pack import PACKS_DIR  # noqa: E402
from app.language.digits import to_ascii_digits  # noqa: E402

BENCH_DIR = Path(__file__).resolve().parent
PROMPTS_PATH = BENCH_DIR / "prompts.json"
FIELDS_PATH = BENCH_DIR / "fields.json"
DEFAULT_REPORT = REPO_ROOT / "docs" / "benchmark.md"

# The pack id of the definitions in fields.json (types no bundled form has).
LOCAL_PACK = "benchmark"

# Benchmark field type -> the engine type its field must have. "address" is a
# free-text box; it is its own row because addresses fail in their own way.
FIELD_TYPES: dict[str, FieldType] = {
    "name": FieldType.NAME,
    "date": FieldType.DATE,
    "mobile": FieldType.MOBILE_IN,
    "aadhaar": FieldType.AADHAAR,
    "pan": FieldType.PAN,
    "pincode": FieldType.PINCODE,
    "ifsc": FieldType.IFSC,
    "inr_amount": FieldType.INR_AMOUNT,
    "enum": FieldType.ENUM,
    "address": FieldType.TEXT,
}
LANGUAGES = ("gu-IN", "hi-IN", "en-IN")

# Compared after folding case, spaces and punctuation: nobody says a comma aloud.
_LOOSE_TYPES = {"name", "address"}

CORRECT = "correct"
WRONG = "wrong"  # accepted, but not the expected value: the customer must correct it
REJECTED = "rejected"  # the engine refused the answer and asks again

# Speech providers the benchmark may call. "browser" runs in the customer's
# browser and cannot be scripted. "hosted" is another server's Sarvam: its
# latency says nothing about a provider, so it runs only when named.
KEYED_PROVIDERS = ("sarvam", "openai")
SAMPLE_RATE = 16000


class PromptError(ValueError):
    """prompts.json or fields.json breaks a rule of the benchmark."""


# ---------------------------------------------------------------------------
# The prompt set
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Prompt:
    id: str
    field_type: str
    pack_id: str
    field_id: str
    language: str
    say: str
    expected: FieldValue
    variants: tuple[str, ...]

    @property
    def transcripts(self) -> tuple[str, ...]:
        """The line as read, then the variants a recogniser may return."""
        return (self.say, *self.variants)


@dataclass(frozen=True)
class PromptSet:
    # Dates are read against a fixed day, so the same run gives the same result next year.
    today: dt.date
    prompts: tuple[Prompt, ...]

    def by_id(self) -> dict[str, Prompt]:
        return {p.id: p for p in self.prompts}


def load_prompts(path: Path = PROMPTS_PATH) -> PromptSet:
    raw = json.loads(path.read_text(encoding="utf-8"))
    prompts: list[Prompt] = []
    seen: set[str] = set()
    for item in raw["prompts"]:
        pid = item["id"]
        if pid in seen:
            raise PromptError(f"duplicate prompt id: {pid}")
        seen.add(pid)
        if item["field_type"] not in FIELD_TYPES:
            raise PromptError(f"{pid}: unknown field_type {item['field_type']!r}")
        if item["language"] not in LANGUAGES:
            raise PromptError(f"{pid}: unknown language {item['language']!r}")
        ref = item["field_ref"]
        prompts.append(
            Prompt(
                id=pid,
                field_type=item["field_type"],
                pack_id=ref["pack_id"],
                field_id=ref["field_id"],
                language=item["language"],
                say=item["say"],
                expected=item["expected"],
                variants=tuple(item["variants"]),
            )
        )
    return PromptSet(today=dt.date.fromisoformat(raw["today"]), prompts=tuple(prompts))


def _fieldmap(pack_id: str, packs_dir: Path) -> dict[str, FieldDef]:
    """The fields of one pack. Only fieldmap.json is read: the benchmark needs
    the field definitions, not the PDF, so a pack under edit still works."""
    if pack_id == LOCAL_PACK:
        raw = json.loads(FIELDS_PATH.read_text(encoding="utf-8"))
        return {f["id"]: FieldDef.model_validate(f) for f in raw["fields"]}
    path = packs_dir / pack_id / "fieldmap.json"
    if not path.is_file():
        raise PromptError(f"no form pack {pack_id!r}")
    fieldmap = FieldMap.model_validate(json.loads(path.read_text(encoding="utf-8")))
    return {f.id: f for f in fieldmap.fields}


def resolve_fields(prompts: PromptSet, packs_dir: Path = PACKS_DIR) -> dict[str, FieldDef]:
    """Prompt id -> the real field it is extracted against."""
    maps: dict[str, dict[str, FieldDef]] = {}
    out: dict[str, FieldDef] = {}
    for p in prompts.prompts:
        if p.pack_id not in maps:
            maps[p.pack_id] = _fieldmap(p.pack_id, packs_dir)
        found = maps[p.pack_id].get(p.field_id)
        if found is None:
            raise PromptError(f"{p.id}: no field {p.field_id!r} in pack {p.pack_id!r}")
        if found.type is not FIELD_TYPES[p.field_type]:
            raise PromptError(f"{p.id}: {p.pack_id}.{p.field_id} is not a {p.field_type} field")
        out[p.id] = found
    return out


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


def canonical(field_type: str, value: FieldValue) -> FieldValue:
    """The form a value is compared in.

    A name or an address is the same value in any case, spacing or
    punctuation. Everything else is exact: one wrong digit is a wrong number.
    """
    if value is None:
        return None
    if field_type in _LOOSE_TYPES:
        text = re.sub(r"[^0-9A-Za-z]+", " ", to_ascii_digits(str(value)))
        return " ".join(text.upper().split())
    if field_type == "inr_amount":
        # True == 1 in Python: a bool is never an amount.
        return value if isinstance(value, int) and not isinstance(value, bool) else str(value)
    return str(value)


def same_value(field_type: str, got: FieldValue, expected: FieldValue) -> bool:
    return got is not None and canonical(field_type, got) == canonical(field_type, expected)


def judge(field_type: str, field_def: FieldDef, text: str, expected: FieldValue, today: dt.date) -> str:
    """One transcript through the engine: correct, wrong or rejected."""
    result = extract(field_def, text, today=today)
    if not result.ok:
        return REJECTED
    return CORRECT if same_value(field_type, result.value, expected) else WRONG


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


@dataclass
class Cell:
    """The counts of one table row. ``n`` is what reached the engine."""

    prompts: set[str] = field(default_factory=set)
    n: int = 0
    correct: int = 0
    wrong: int = 0
    rejected: int = 0
    stt_failed: int = 0  # audio only: the provider gave no transcript
    latencies_ms: list[int] = field(default_factory=list)
    # prompt id -> how many of its answers failed. Ids only, never the words.
    failed: dict[str, int] = field(default_factory=dict)

    def add(self, prompt_id: str, outcome: str) -> None:
        self.prompts.add(prompt_id)
        self.n += 1
        if outcome == CORRECT:
            self.correct += 1
            return
        if outcome == WRONG:
            self.wrong += 1
        else:
            self.rejected += 1
        self.failed[prompt_id] = self.failed.get(prompt_id, 0) + 1

    def merge(self, other: Cell) -> None:
        self.prompts |= other.prompts
        self.n += other.n
        self.correct += other.correct
        self.wrong += other.wrong
        self.rejected += other.rejected
        self.stt_failed += other.stt_failed
        self.latencies_ms += other.latencies_ms
        for pid, count in other.failed.items():
            self.failed[pid] = self.failed.get(pid, 0) + count

    def as_dict(self) -> dict[str, Any]:
        return {
            "prompts": len(self.prompts),
            "n": self.n,
            "correct": self.correct,
            "wrong": self.wrong,
            "rejected": self.rejected,
            "stt_failed": self.stt_failed,
            "accuracy": rate(self.correct, self.n),
            "needs_correction": rate(self.wrong, self.n),
            "asked_again": rate(self.rejected, self.n),
            "latency_p50_ms": percentile(self.latencies_ms, 50),
            "latency_p95_ms": percentile(self.latencies_ms, 95),
            "failed_prompts": dict(sorted(self.failed.items())),
        }


def rate(part: int, whole: int) -> float | None:
    """A share between 0 and 1, or None when there is nothing to divide by."""
    return round(part / whole, 4) if whole else None


def percentile(values: Sequence[int], pct: int) -> int | None:
    """Nearest-rank percentile: a latency that really happened, never an
    interpolated one. None for an empty list."""
    if not values:
        return None
    ordered = sorted(values)
    rank = max(1, math.ceil(pct / 100 * len(ordered)))
    return ordered[rank - 1]


def total(cells: Iterable[Cell]) -> Cell:
    out = Cell()
    for cell in cells:
        out.merge(cell)
    return out


# ---------------------------------------------------------------------------
# Text mode
# ---------------------------------------------------------------------------


@dataclass
class TextResult:
    n_prompts: int
    by_type: dict[str, Cell]

    @property
    def overall(self) -> Cell:
        return total(self.by_type.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": "text",
            "what": "extraction accuracy on written transcripts; this is not speech accuracy",
            "prompts": self.n_prompts,
            "overall": self.overall.as_dict(),
            "by_type": {t: c.as_dict() for t, c in self.by_type.items()},
        }


def run_text(prompts: PromptSet | None = None, packs_dir: Path = PACKS_DIR) -> TextResult:
    """Every ``say`` line and every variant through the extraction layer."""
    prompts = prompts or load_prompts()
    fields = resolve_fields(prompts, packs_dir)
    by_type: dict[str, Cell] = {t: Cell() for t in FIELD_TYPES}
    for p in prompts.prompts:
        for text in p.transcripts:
            outcome = judge(p.field_type, fields[p.id], text, p.expected, prompts.today)
            by_type[p.field_type].add(p.id, outcome)
    return TextResult(n_prompts=len(prompts.prompts), by_type={t: c for t, c in by_type.items() if c.n})


# ---------------------------------------------------------------------------
# Audio mode
# ---------------------------------------------------------------------------

NO_DIRECTORY = "no_directory"
NO_RECORDINGS = "no_recordings"
NO_PROVIDER = "no_provider"

_NOT_MEASURED = {
    NO_DIRECTORY: "the recordings directory does not exist",
    NO_RECORDINGS: "0 recordings",
    NO_PROVIDER: "no speech provider is ready: SARVAM_API_KEY or OPENAI_API_KEY is not set",
}


@dataclass
class AudioResult:
    measured: bool
    reason: str | None = None  # why not measured: one of the NO_* codes
    recordings: int = 0
    speakers: int = 0
    skipped_unknown_prompt: int = 0  # a file name that is no prompt id
    skipped_bad_format: int = 0  # not a 16 kHz mono WAV
    providers: dict[str, dict[str, Cell]] = field(default_factory=dict)

    def explain(self) -> str:
        return "" if self.measured else _NOT_MEASURED.get(self.reason or "", self.reason or "")

    def as_dict(self) -> dict[str, Any]:
        return {
            "mode": "audio",
            "measured": self.measured,
            "reason": self.reason,
            "recordings": self.recordings,
            "speakers": self.speakers,
            "skipped_unknown_prompt": self.skipped_unknown_prompt,
            "skipped_bad_format": self.skipped_bad_format,
            "providers": {
                name: {
                    "overall": total(cells.values()).as_dict(),
                    "by_type": {t: c.as_dict() for t, c in cells.items()},
                }
                for name, cells in self.providers.items()
            },
        }


def is_benchmark_wav(path: Path) -> bool:
    """16 kHz mono WAV, the format the desk sends. Another format would measure
    the provider's resampler, not the provider."""
    try:
        with wave.open(str(path), "rb") as wav:
            return wav.getnchannels() == 1 and wav.getframerate() == SAMPLE_RATE and wav.getnframes() > 0
    except (wave.Error, EOFError, OSError):
        return False


def find_recordings(audio_dir: Path) -> list[tuple[str, str, Path]]:
    """``DIR/<speaker>/<prompt_id>.wav`` -> (speaker, prompt id, path), sorted."""
    found: list[tuple[str, str, Path]] = []
    if not audio_dir.is_dir():
        return found
    for speaker in sorted(p for p in audio_dir.iterdir() if p.is_dir()):
        for wav in sorted(speaker.iterdir()):
            if wav.is_file() and wav.suffix.lower() == ".wav":
                found.append((speaker.name, wav.stem, wav))
    return found


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines of a .env file. The values are never printed."""
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip().strip("\"'")
    return out


def provider_routers(env: Mapping[str, str], names: Sequence[str] = KEYED_PROVIDERS) -> dict[str, Any]:
    """One router per ready provider, with that provider alone in its chain.

    The application's chain falls through to the next provider on a failure.
    A benchmark must not: a number in the Sarvam row has to come from Sarvam.
    """
    from app.providers.router import ProviderRouter

    routers: dict[str, Any] = {}
    for name in names:
        # No cooldown: one slow answer must not turn every later recording into a failure.
        solo = {**env, "STT_CHAIN": name, "PROVIDER_COOLDOWN_S": "0.001"}
        router = ProviderRouter(solo)
        ready = [n for n, p in router.chain("stt") if p is not None and not p.client_side and p.has_key()]
        if name in ready:
            routers[name] = router
    return routers


def run_audio(
    audio_dir: Path,
    prompts: PromptSet | None = None,
    *,
    routers: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    provider_names: Sequence[str] = KEYED_PROVIDERS,
    packs_dir: Path = PACKS_DIR,
) -> AudioResult:
    """Each recording through each speech provider, then through the engine.

    ``routers`` maps a provider name to an object with the router's ``call``;
    the tests pass a fake one. The transcript lives in one local variable for
    one loop turn and is gone: only the outcome is counted.
    """
    prompts = prompts or load_prompts()
    if not audio_dir.is_dir():
        return AudioResult(measured=False, reason=NO_DIRECTORY)
    known = prompts.by_id()
    result = AudioResult(measured=False)
    usable: list[tuple[str, Prompt, Path]] = []
    for speaker, prompt_id, path in find_recordings(audio_dir):
        if prompt_id not in known:
            result.skipped_unknown_prompt += 1
        elif not is_benchmark_wav(path):
            result.skipped_bad_format += 1
        else:
            usable.append((speaker, known[prompt_id], path))
    result.recordings = len(usable)
    result.speakers = len({speaker for speaker, _, _ in usable})
    if not usable:
        result.reason = NO_RECORDINGS
        return result
    if routers is None:
        routers = provider_routers(os.environ if env is None else env, provider_names)
    if not routers:
        result.reason = NO_PROVIDER
        return result

    fields = resolve_fields(prompts, packs_dir)
    for name, router in routers.items():
        cells: dict[str, Cell] = {}
        for _, prompt, path in usable:
            cell = cells.setdefault(prompt.field_type, Cell())
            audio = path.read_bytes()
            try:
                call = router.call("stt", prompt.language, lambda p, a=audio, lang=prompt.language: p.transcribe(a, lang))
            except Exception:  # noqa: BLE001 - any provider failure is one failed call, never a crash
                cell.prompts.add(prompt.id)
                cell.stt_failed += 1
                continue
            if call.provider != name:
                # Another provider answered: not this row's measurement.
                cell.prompts.add(prompt.id)
                cell.stt_failed += 1
                continue
            transcript = call.value[0] or ""
            cell.add(prompt.id, judge(prompt.field_type, fields[prompt.id], transcript, prompt.expected, prompts.today))
            cell.latencies_ms.append(int(call.latency_ms))
            del transcript
        result.providers[name] = {t: cells[t] for t in FIELD_TYPES if t in cells}
    result.measured = True
    return result


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

SPEECH_NOT_MEASURED = "Speech accuracy: not measured yet"


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def _ms(value: int | None) -> str:
    return "-" if value is None else f"{value} ms"


def _failed_ids(cell: Cell) -> str:
    """ "date_03 (2), name_07 (1)": which prompts failed, and how often. Ids only."""
    return ", ".join(f"`{pid}` ({count})" for pid, count in sorted(cell.failed.items())) or "none"


def _text_section(text: TextResult) -> list[str]:
    overall = text.overall
    lines = [
        "## Extraction accuracy on written transcripts (text mode)",
        "",
        f"**{_pct(overall.correct, overall.n)} of {overall.n} written transcripts "
        f"({text.n_prompts} prompts) gave the expected value. This is extraction accuracy "
        "on written variants; this is not speech accuracy.**",
        "",
        "No audio and no speech provider is involved. Each prompt has the line as a speaker "
        "reads it and three or more variants a recogniser plausibly returns for it (Gujarati "
        "numerals, fillers, code-mixing, spaced digits). The variants were written by the "
        "team, not recorded. Each one goes through the rule-based extraction "
        "(`app.agent.extract`), with no model rewrite, and the result is compared with the "
        "canonical value. The percentage depends on which variants were written: use it to see "
        "which kinds of answer the rules miss and to catch a regression, not as an estimate of "
        "how often a real customer is understood.",
        "",
        "**Read the figure with this in mind.** On its first run, on 2 December 2026, this set "
        "scored 84.3% (554 of 657; 31 wrong values accepted, 72 refused). The rules were then "
        "corrected against these same prompts. A score near 100% therefore says that nothing has "
        "regressed since; it does not say how well unseen answers are understood. That needs new "
        "prompts nobody tuned for, or the audio run below.",
        "",
        "| Field type | Prompts | Transcripts | Correct | Accuracy | Wrong value accepted | Refused, asked again |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for field_type, cell in text.by_type.items():
        lines.append(
            f"| {field_type} | {len(cell.prompts)} | {cell.n} | {cell.correct} | {_pct(cell.correct, cell.n)} "
            f"| {cell.wrong} ({_pct(cell.wrong, cell.n)}) | {cell.rejected} ({_pct(cell.rejected, cell.n)}) |"
        )
    lines.append(
        f"| **all** | **{text.n_prompts}** | **{overall.n}** | **{overall.correct}** "
        f"| **{_pct(overall.correct, overall.n)}** | **{overall.wrong} ({_pct(overall.wrong, overall.n)})** "
        f"| **{overall.rejected} ({_pct(overall.rejected, overall.n)})** |"
    )
    lines += [
        "",
        "How to read it:",
        "",
        "- **Wrong value accepted**: the engine took a value that is not the expected one. "
        "The read-back is the only guard; the customer must hear it and correct it.",
        "- **Refused, asked again**: the engine did not accept the answer and asks the "
        "question again. Slower, but nothing wrong reaches the form.",
        "",
        "Prompts with a failing transcript (id, number of failing transcripts):",
        "",
    ]
    for field_type, cell in text.by_type.items():
        lines.append(f"- {field_type}: {_failed_ids(cell)}")
    return lines


def _audio_section(audio: AudioResult | None) -> list[str]:
    if audio is None or not audio.measured:
        why = "0 recordings" if audio is None else audio.explain()
        lines = [
            f"## {SPEECH_NOT_MEASURED} ({why})",
            "",
            "There is no speech accuracy number. None is claimed.",
            "",
        ]
        if audio is not None and audio.reason == NO_PROVIDER:
            lines += [f"{audio.recordings} recording(s) from {audio.speakers} speaker(s) were found, but not sent anywhere.", ""]
        lines += [
            "To measure it: record the prompt set with consenting speakers "
            "(`backend/benchmark/README.md`), then run "
            "`python -m benchmark.run --audio <directory>` from `backend/` with a speech key set.",
        ]
        return lines
    lines = [
        "## Speech accuracy (audio mode)",
        "",
        f"{audio.recordings} recording(s) from {audio.speakers} speaker(s). Each recording went to each "
        "provider alone (no fall-through), then through the same extraction as above.",
        "",
    ]
    if audio.skipped_unknown_prompt or audio.skipped_bad_format:
        lines += [
            f"Skipped: {audio.skipped_unknown_prompt} file(s) whose name is no prompt id, "
            f"{audio.skipped_bad_format} file(s) that are not 16 kHz mono WAV.",
            "",
        ]
    lines += [
        "| Provider | Field type | Recordings | Transcribed | Correct | Field accuracy | Needs a correction | Asked again | No transcript | Latency p50 | Latency p95 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, cells in audio.providers.items():
        rows = [*cells.items(), ("**all**", total(cells.values()))]
        for field_type, cell in rows:
            lines.append(
                f"| {name} | {field_type} | {cell.n + cell.stt_failed} | {cell.n} | {cell.correct} "
                f"| {_pct(cell.correct, cell.n)} | {_pct(cell.wrong, cell.n)} | {_pct(cell.rejected, cell.n)} "
                f"| {cell.stt_failed} | {_ms(percentile(cell.latencies_ms, 50))} | {_ms(percentile(cell.latencies_ms, 95))} |"
            )
    lines += [
        "| browser | all | not applicable | | | | | | | | |",
        "",
        "Field accuracy, \"needs a correction\" and \"asked again\" are shares of the transcribed "
        "recordings. \"Needs a correction\": the engine accepted a value that is not the expected "
        "one. Latency is the provider call only, nearest-rank percentile. The browser's speech "
        "engine runs on the customer's device and cannot be scripted, so it has no row of numbers.",
        "",
        "Prompts with a failing recording (id, number of failing recordings):",
        "",
    ]
    for name, cells in audio.providers.items():
        lines.append(f"- {name}: {_failed_ids(total(cells.values()))}")
    return lines


def build_report(text: TextResult, audio: AudioResult | None, run_date: dt.date) -> str:
    """docs/benchmark.md. Every number in it comes from the two results."""
    lines = [
        "# Accuracy benchmark",
        "",
        f"Run on {run_date.isoformat()} with `python -m benchmark.run` (see `backend/benchmark/README.md`). "
        "This file is generated; do not edit a number by hand.",
        "",
        "What is measured: **field accuracy after extraction**. An answer counts as correct only "
        "when the engine ends up with exactly the canonical value for the box (names and addresses "
        "compared without case, spacing and punctuation; numbers and dates exact).",
        "",
        *_text_section(text),
        "",
        *_audio_section(audio),
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _summary(text: TextResult, audio: AudioResult | None) -> str:
    """The console summary. ASCII only: the Windows console is cp1252."""
    overall = text.overall
    lines = [
        f"Text mode: {overall.correct}/{overall.n} written transcripts correct "
        f"({_pct(overall.correct, overall.n)}), {text.n_prompts} prompts. "
        "Extraction accuracy on written variants; this is not speech accuracy."
    ]
    for field_type, cell in text.by_type.items():
        failed = ", ".join(sorted(cell.failed)) or "-"
        lines.append(
            f"  {field_type:<11} {cell.correct:>3}/{cell.n:<3} {_pct(cell.correct, cell.n):>6}  "
            f"wrong {cell.wrong}, refused {cell.rejected}  failing: {failed}"
        )
    if audio is None or not audio.measured:
        why = "0 recordings" if audio is None else audio.explain()
        lines.append(f"{SPEECH_NOT_MEASURED} ({why}).")
    else:
        lines.append(f"Audio mode: {audio.recordings} recording(s), {audio.speakers} speaker(s).")
        for name, cells in audio.providers.items():
            cell = total(cells.values())
            lines.append(
                f"  {name:<8} {cell.correct}/{cell.n} correct ({_pct(cell.correct, cell.n)}), "
                f"no transcript {cell.stt_failed}, p50 {_ms(percentile(cell.latencies_ms, 50))}, "
                f"p95 {_ms(percentile(cell.latencies_ms, 95))}"
            )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.run", description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--text", action="store_true", help="text mode only: written transcripts, no audio")
    parser.add_argument("--audio", metavar="DIR", type=Path, help="recordings: DIR/<speaker>/<prompt_id>.wav, 16 kHz mono")
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT, help="the report to write (default: docs/benchmark.md)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON instead of the summary")
    parser.add_argument("--env-file", type=Path, help="a .env file with the speech keys (the values are never printed)")
    parser.add_argument(
        "--providers", default=",".join(KEYED_PROVIDERS),
        help="speech providers to measure, comma separated (default: sarvam,openai; 'hosted' only when named)",
    )
    args = parser.parse_args(argv)
    if not args.text and args.audio is None:
        parser.error("choose --text, --audio DIR, or both")

    prompts = load_prompts()
    # The text table is always in the report: it is cheap, and the report must
    # never show a speech number without the extraction number beside it.
    text = run_text(prompts)
    audio: AudioResult | None = None
    if args.audio is not None:
        env = dict(os.environ)
        if args.env_file is not None:
            env = {**read_env_file(args.env_file), **env}
        names = [n.strip().lower() for n in args.providers.split(",") if n.strip()]
        audio = run_audio(args.audio, prompts, env=env, provider_names=names)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(build_report(text, audio, india_today()), encoding="utf-8")

    if args.json:
        payload = {
            "date": india_today().isoformat(),
            "text": text.as_dict(),
            "audio": audio.as_dict() if audio is not None else AudioResult(False, NO_RECORDINGS).as_dict(),
        }
        print(json.dumps(payload, indent=2))  # ensure_ascii: safe on any console
    else:
        print(_summary(text, audio))
        print(f"Report written: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
