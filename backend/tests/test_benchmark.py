"""The accuracy benchmark (N7): the prompt set, the comparison, both modes, the report.

No test here calls a speech provider: audio mode runs against a fake router
and WAV files made in the test.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import wave
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from app.language.digits import to_ascii_digits
from app.providers.router import AllProvidersFailed, CallResult
from app.validators.aadhaar import validate_aadhaar
from app.validators.ifsc import validate_ifsc
from app.validators.pan import validate_pan
from benchmark import run as bench
from benchmark.run import (
    FIELD_TYPES,
    NO_DIRECTORY,
    NO_PROVIDER,
    NO_RECORDINGS,
    SPEECH_NOT_MEASURED,
    Cell,
    Prompt,
    PromptSet,
    build_report,
    canonical,
    load_prompts,
    percentile,
    resolve_fields,
    run_audio,
    run_text,
    same_value,
)

RUN_DATE = dt.date(2026, 12, 2)


@pytest.fixture(scope="module")
def prompts() -> PromptSet:
    return load_prompts()


# --- the prompt file ----------------------------------------------------------


def test_prompt_ids_are_unique_and_every_field_exists(prompts: PromptSet) -> None:
    ids = [p.id for p in prompts.prompts]
    assert len(ids) == len(set(ids))
    fields = resolve_fields(prompts)  # raises on an unknown pack, field or a type mismatch
    assert set(fields) == set(ids)


def test_at_least_15_prompts_per_type_and_3_variants_each(prompts: PromptSet) -> None:
    per_type = Counter(p.field_type for p in prompts.prompts)
    assert set(per_type) == set(FIELD_TYPES)
    assert all(count >= 15 for count in per_type.values()), per_type
    for p in prompts.prompts:
        assert len(p.variants) >= 3, p.id
        assert len(set(p.transcripts)) == len(p.transcripts), f"{p.id}: a variant repeats"
        assert all(t.strip() for t in p.transcripts), p.id


def test_three_languages_are_covered(prompts: PromptSet) -> None:
    for field_type in FIELD_TYPES:
        languages = {p.language for p in prompts.prompts if p.field_type == field_type}
        assert languages == {"gu-IN", "hi-IN", "en-IN"}, field_type


def test_expected_values_are_canonical(prompts: PromptSet) -> None:
    for p in prompts.prompts:
        if p.field_type == "aadhaar":
            assert validate_aadhaar(p.expected).ok, f"{p.id}: fails the Verhoeff check"
        elif p.field_type == "pan":
            assert validate_pan(p.expected).ok, p.id
        elif p.field_type == "ifsc":
            assert validate_ifsc(p.expected).ok, p.id
        elif p.field_type == "mobile":
            assert re.fullmatch(r"[6-9]\d{9}", p.expected), p.id
        elif p.field_type == "pincode":
            assert re.fullmatch(r"[1-9]\d{5}", p.expected), p.id
        elif p.field_type == "date":
            dt.date.fromisoformat(p.expected)
        elif p.field_type == "inr_amount":
            assert isinstance(p.expected, int) and p.expected > 0, p.id
        elif p.field_type == "enum":
            assert p.expected in {"M", "F", "T"}, p.id


def test_no_twelve_digit_number_outside_an_aadhaar_prompt(prompts: PromptSet) -> None:
    """A 12-digit run anywhere else could be somebody's Aadhaar number by accident."""
    for p in prompts.prompts:
        if p.field_type == "aadhaar":
            continue
        for text in (*p.transcripts, str(p.expected)):
            assert not re.search(r"\d{12,}", to_ascii_digits(text)), p.id


def test_a_bad_field_ref_is_refused(prompts: PromptSet) -> None:
    first = prompts.prompts[0]
    broken = PromptSet(prompts.today, (Prompt(**{**first.__dict__, "field_id": "no_such_field"}),))
    with pytest.raises(bench.PromptError):
        resolve_fields(broken)


# --- comparison ---------------------------------------------------------------


def test_names_and_addresses_ignore_case_spaces_and_punctuation() -> None:
    assert same_value("name", "ramesh  patel", "RAMESH PATEL")
    assert same_value("address", "A-4, Sardar Patel Nagar.", "A 4 SARDAR PATEL NAGAR")
    assert not same_value("name", "RAMESH PATEL", "RAMESHBHAI PATEL")
    assert not same_value("address", "BAR SHANTI NAGAR", "12 SHANTI NAGAR")


def test_numbers_and_dates_are_exact() -> None:
    assert same_value("mobile", "9876543210", "9876543210")
    assert not same_value("mobile", "9876543211", "9876543210")
    assert not same_value("pan", "abcpd1234e", "ABCPD1234E")  # the engine must return capitals
    assert same_value("date", "1991-04-17", "1991-04-17")
    assert not same_value("date", "1991-04-18", "1991-04-17")
    assert same_value("inr_amount", 150000, 150000)
    assert not same_value("inr_amount", 100000, 150000)
    assert not same_value("inr_amount", True, 1)
    assert not same_value("enum", None, "M")
    assert canonical("pincode", "380001") == "380001"


def test_percentile_is_nearest_rank() -> None:
    values = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    assert percentile(values, 50) == 500
    assert percentile(values, 95) == 1000
    assert percentile(list(range(1, 101)), 95) == 95
    assert percentile([42], 95) == 42
    assert percentile([], 50) is None


# --- text mode ----------------------------------------------------------------


def test_text_mode_counts_every_transcript_per_type(prompts: PromptSet) -> None:
    result = run_text(prompts)
    assert set(result.by_type) == set(FIELD_TYPES)
    for field_type, cell in result.by_type.items():
        mine = [p for p in prompts.prompts if p.field_type == field_type]
        assert len(cell.prompts) == len(mine)
        assert cell.n == sum(len(p.transcripts) for p in mine)
        assert cell.correct + cell.wrong + cell.rejected == cell.n
        assert sum(cell.failed.values()) == cell.wrong + cell.rejected
    overall = result.overall
    assert overall.n == sum(len(p.transcripts) for p in prompts.prompts)
    # The rules read plain digits: these types must not fall apart without anyone noticing.
    assert result.by_type["aadhaar"].correct == result.by_type["aadhaar"].n
    assert result.by_type["mobile"].correct / result.by_type["mobile"].n > 0.9


def test_text_mode_tells_wrong_from_refused() -> None:
    ref = {"pack_id": "mock_demo_form", "field_id": "mobile"}
    raw = {
        "id": "m", "field_type": "mobile", "language": "en-IN", "say": "9876543210",
        "expected": "9876543210", "variants": ["9876543211", "hello", "98765 43210"],
    }
    one = PromptSet(dt.date(2026, 12, 1), (Prompt(pack_id=ref["pack_id"], field_id=ref["field_id"], **{**raw, "variants": tuple(raw["variants"])}),))
    cell = run_text(one).by_type["mobile"]
    assert (cell.n, cell.correct, cell.wrong, cell.rejected) == (4, 2, 1, 1)
    assert cell.failed == {"m": 2}


# --- audio mode ---------------------------------------------------------------


def _wav(path: Path, frames: int, rate: int = 16000, channels: int = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(b"\x00\x00" * frames * channels)


class FakeRouter:
    """Stands in for ProviderRouter: answers from a table keyed by the audio bytes."""

    def __init__(self, name: str, answers: dict[bytes, tuple[str, int]], fail: set[bytes] | None = None) -> None:
        self.name = name
        self.answers = answers
        self.fail = fail or set()
        self.languages: list[str] = []

    def transcribe(self, audio: bytes, language: str) -> tuple[str, str, int]:
        return self.answers[audio][0], language, 0

    def call(self, capability: str, language: str, fn: Any) -> CallResult:
        assert capability == "stt"
        self.languages.append(language)
        text, detected, _ = fn(self)
        audio = next(a for a, (t, _) in self.answers.items() if t == text)
        if audio in self.fail:
            raise AllProvidersFailed("stt", language, [f"{self.name}: timeout"])
        return CallResult((text, detected, 0), self.name, self.answers[audio][1])


# What the fake recogniser "hears". SECRET_* must never reach a report.
SECRET_MOBILE = "9876543299"
SECRET_NAME = "Zzyzx Qwertyname"
HEARD = {
    "mobile_01": ("9876543210", 100),  # correct
    "mobile_05": (SECRET_MOBILE, 300),  # a valid number, but not the expected one: wrong
    "mobile_08": ("no digits at all", 200),  # refused
    "name_01": ("Ramesh Patel", 400),  # correct
    "name_03": (SECRET_NAME, 1000),  # wrong
}


@pytest.fixture
def recordings(tmp_path: Path) -> tuple[Path, dict[bytes, tuple[str, int]]]:
    root = tmp_path / "recordings"
    answers: dict[bytes, tuple[str, int]] = {}
    for i, (prompt_id, heard) in enumerate(HEARD.items(), start=1):
        path = root / "speaker_a" / f"{prompt_id}.wav"
        _wav(path, frames=160 * i)  # a different length each, so the bytes are a key
        answers[path.read_bytes()] = heard
    return root, answers


def test_audio_mode_counts_accuracy_and_latency(recordings: tuple[Path, dict], prompts: PromptSet) -> None:
    root, answers = recordings
    router = FakeRouter("sarvam", answers)
    result = run_audio(root, prompts, routers={"sarvam": router})

    assert result.measured and result.reason is None
    assert (result.recordings, result.speakers) == (5, 1)
    mobile, name = result.providers["sarvam"]["mobile"], result.providers["sarvam"]["name"]
    assert (mobile.n, mobile.correct, mobile.wrong, mobile.rejected) == (3, 1, 1, 1)
    assert (name.n, name.correct, name.wrong, name.rejected) == (2, 1, 1, 0)
    assert percentile(mobile.latencies_ms, 50) == 200
    assert percentile(mobile.latencies_ms, 95) == 300
    overall = bench.total(result.providers["sarvam"].values())
    assert overall.as_dict()["accuracy"] == 0.4
    assert overall.as_dict()["needs_correction"] == 0.4
    assert overall.as_dict()["latency_p50_ms"] == 300
    assert overall.as_dict()["latency_p95_ms"] == 1000
    assert overall.failed == {"mobile_05": 1, "mobile_08": 1, "name_03": 1}
    assert set(router.languages) == {"gu-IN"}  # the prompt's language goes to the provider


def test_audio_mode_counts_a_failed_call_apart(recordings: tuple[Path, dict], prompts: PromptSet) -> None:
    root, answers = recordings
    broken = next(a for a, (t, _) in answers.items() if t == "9876543210")
    result = run_audio(root, prompts, routers={"openai": FakeRouter("openai", answers, fail={broken})})
    mobile = result.providers["openai"]["mobile"]
    assert (mobile.n, mobile.correct, mobile.stt_failed) == (2, 0, 1)
    assert len(mobile.latencies_ms) == 2  # a failed call has no latency


def test_audio_mode_skips_other_files_and_wrong_formats(recordings: tuple[Path, dict], prompts: PromptSet) -> None:
    root, answers = recordings
    _wav(root / "speaker_b" / "not_a_prompt.wav", frames=50)
    _wav(root / "speaker_b" / "mobile_02.wav", frames=50, rate=44100)
    _wav(root / "speaker_b" / "mobile_03.wav", frames=50, channels=2)
    (root / "speaker_b" / "mobile_04.wav").write_bytes(b"not a wav file")
    (root / "notes.txt").write_text("ignored", encoding="utf-8")
    result = run_audio(root, prompts, routers={"sarvam": FakeRouter("sarvam", answers)})
    assert result.recordings == 5 and result.speakers == 1
    assert result.skipped_unknown_prompt == 1
    assert result.skipped_bad_format == 3


def test_empty_or_missing_directory_is_not_measured(tmp_path: Path, prompts: PromptSet) -> None:
    empty = run_audio(tmp_path, prompts, routers={"sarvam": FakeRouter("sarvam", {})})
    assert not empty.measured and empty.reason == NO_RECORDINGS and empty.providers == {}
    missing = run_audio(tmp_path / "nowhere", prompts, routers={})
    assert not missing.measured and missing.reason == NO_DIRECTORY
    for result in (None, empty, missing):
        report = build_report(run_text(prompts), result, RUN_DATE)
        assert SPEECH_NOT_MEASURED in report
        assert "## Speech accuracy (audio mode)" not in report
    assert f"{SPEECH_NOT_MEASURED} (0 recordings)" in build_report(run_text(prompts), None, RUN_DATE)


def test_no_key_means_no_call_and_not_measured(recordings: tuple[Path, dict], prompts: PromptSet) -> None:
    root, _ = recordings
    result = run_audio(root, prompts, env={"HOSTED_SPEECH_URL": "off"})  # no SARVAM/OPENAI key
    assert not result.measured and result.reason == NO_PROVIDER
    assert result.recordings == 5
    assert bench.provider_routers({"HOSTED_SPEECH_URL": "off"}) == {}
    assert list(bench.provider_routers({"SARVAM_API_KEY": "k"})) == ["sarvam"]


# --- the report ---------------------------------------------------------------


def test_report_states_date_n_and_that_text_mode_is_not_speech(prompts: PromptSet) -> None:
    text = run_text(prompts)
    report = build_report(text, None, RUN_DATE)
    assert "2026-12-02" in report
    assert f"of {text.overall.n} written transcripts ({text.n_prompts} prompts)" in report
    assert "this is not speech accuracy" in report
    for field_type in FIELD_TYPES:
        assert f"| {field_type} |" in report
    assert "There is no speech accuracy number" in report


def test_report_and_json_never_hold_a_value_from_an_audio_run(recordings: tuple[Path, dict], prompts: PromptSet) -> None:
    root, answers = recordings
    audio = run_audio(root, prompts, routers={"sarvam": FakeRouter("sarvam", answers)})
    report = build_report(run_text(prompts), audio, RUN_DATE)
    machine = json.dumps(audio.as_dict())
    assert "## Speech accuracy (audio mode)" in report and "| sarvam | mobile | 3 | 3 | 1 |" in report
    assert "`mobile_05` (1)" in report  # the prompt id may be named
    for output in (report, machine, bench._summary(run_text(prompts), audio)):
        for secret in (SECRET_MOBILE, SECRET_NAME, SECRET_NAME.upper(), "no digits at all", "speaker_a"):
            assert secret not in output
    # Nothing in the result object can carry words: only numbers and prompt ids.
    for cells in audio.providers.values():
        for cell in cells.values():
            assert isinstance(cell, Cell)
            assert all(isinstance(v, int) for v in cell.latencies_ms)
            assert set(cell.failed) <= {p.id for p in prompts.prompts}


def test_cli_writes_the_report_and_prints_only_ids(tmp_path: Path, capsys: pytest.CaptureFixture[str], prompts: PromptSet) -> None:
    out = tmp_path / "benchmark.md"
    assert bench.main(["--text", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert printed.isascii()  # the Windows console is cp1252
    assert "this is not speech accuracy" in printed and SPEECH_NOT_MEASURED in printed
    for p in prompts.prompts:
        if not p.say.isascii():
            assert p.say not in printed
    assert f"{SPEECH_NOT_MEASURED} (0 recordings)" in out.read_text(encoding="utf-8")

    assert bench.main(["--text", "--json", "--out", str(out)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["text"]["by_type"]["mobile"]["n"] > 0
    assert payload["audio"]["measured"] is False
