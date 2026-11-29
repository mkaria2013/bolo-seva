"""Unit tests for the pure helpers of scripts/ingest_form.py.

The tests need no PDF, no network and no pdfplumber.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import ingest_form as ing  # noqa: E402


def _word(text: str, x0: float, x1: float, bottom: float, h: float = 8.0) -> dict:
    return {"text": text, "x0": x0, "x1": x1, "top": bottom - h, "bottom": bottom}


# --- baseline grouping ---------------------------------------------------


def test_words_on_one_baseline_form_one_line() -> None:
    words = [_word("Name", 10, 40, 100.0), _word("of", 44, 52, 100.8)]
    lines = ing.group_words_by_baseline(words)
    assert len(lines) == 1
    assert [w["text"] for w in lines[0]] == ["Name", "of"]


def test_lines_run_top_to_bottom_and_words_left_to_right() -> None:
    words = [
        _word("b", 50, 60, 200.0),
        _word("a", 10, 20, 200.0),
        _word("top", 10, 30, 100.0),
    ]
    lines = ing.group_words_by_baseline(words)
    assert [w["text"] for w in lines[0]] == ["top"]
    assert [w["text"] for w in lines[1]] == ["a", "b"]


def test_split_phrases_breaks_at_wide_gap() -> None:
    line = [_word("Date", 10, 30, 50), _word("of", 33, 40, 50), _word("Birth", 43, 70, 50),
            _word("Mobile", 150, 190, 50)]
    phrases = ing.split_phrases(line)
    assert [p["text"] for p in phrases] == ["Date of Birth", "Mobile"]


def test_occurrence_counts_repeated_labels() -> None:
    phrases = [{"text": "Name :"}, {"text": "PAN"}, {"text": "name"}]
    ing.assign_occurrences(phrases)
    assert [p["occurrence"] for p in phrases] == [1, 1, 2]
    assert phrases[0]["label"] == "Name"


# --- pitch detection -----------------------------------------------------


def test_pitch_run_found_for_equal_spacing() -> None:
    xs = [100 + 15 * i for i in range(11)]
    runs = ing.detect_pitch_runs(xs)
    assert len(runs) == 1
    assert runs[0].count == 11
    assert abs(runs[0].pitch - 15.0) < 1e-6


def test_pitch_run_accepts_small_jitter() -> None:
    xs = [100.0, 115.3, 130.0, 145.2, 160.0]
    assert len(ing.detect_pitch_runs(xs)) == 1


def test_pitch_run_rejects_uneven_spacing() -> None:
    assert ing.detect_pitch_runs([0.0, 10.0, 30.0, 35.0]) == []


def test_two_rules_are_not_a_comb() -> None:
    assert ing.detect_pitch_runs([100.0, 115.0]) == []


def test_two_combs_on_one_row_split_at_a_gap() -> None:
    xs = [100.0, 115.0, 130.0, 145.0, 300.0, 315.0, 330.0]
    runs = ing.detect_pitch_runs(xs)
    assert [r.count for r in runs] == [4, 3]


def test_find_combs_counts_cells_as_rules_minus_one() -> None:
    rules = [(100.0 + 15 * i, 50.0, 68.0) for i in range(6)]
    combs = ing.find_combs(rules)
    assert len(combs) == 1
    assert combs[0].cells == 5
    assert abs(combs[0].pitch - 15.0) < 1e-6


def test_find_combs_ignores_rules_in_other_rows() -> None:
    rules = [(100.0, 50.0, 68.0), (115.0, 80.0, 98.0), (130.0, 110.0, 128.0)]
    assert ing.find_combs(rules) == []


# --- id derivation -------------------------------------------------------


def test_derive_id_makes_snake_case() -> None:
    assert ing.derive_id("Date of Birth (DD/MM/YYYY)") == "date_of_birth_dd_mm_yyyy"


def test_derive_id_matches_field_pattern() -> None:
    for text in ["1. Name", "  ***  ", "Mobile No.", "\u0a2a\u0a42\u0a30\u0a41", "9999"]:
        assert re.fullmatch(r"[a-z][a-z0-9_]*", ing.derive_id(text))


def test_derive_id_makes_repeats_unique() -> None:
    used: set[str] = set()
    ids = [ing.derive_id("Name", used) for _ in range(3)]
    assert ids == ["name", "name_2", "name_3"]


# --- type guessing -------------------------------------------------------


def test_guess_type_keywords() -> None:
    assert ing.guess_type("Permanent Account Number (PAN)") == ("pan", True)
    assert ing.guess_type("Aadhaar No.") == ("aadhaar", True)
    assert ing.guess_type("Mobile Number") == ("mobile_in", True)
    assert ing.guess_type("PIN Code") == ("pincode", True)
    assert ing.guess_type("IFSC") == ("ifsc", True)
    assert ing.guess_type("Date of Birth") == ("date", True)
    assert ing.guess_type("Initial deposit amount") == ("inr_amount", True)
    assert ing.guess_type("Name of applicant") == ("name", True)


def test_guess_type_falls_back_to_text() -> None:
    assert ing.guess_type("Occupation") == ("text", False)


def test_pan_wins_over_name() -> None:
    assert ing.guess_type("Name on PAN card")[0] == "pan"


def test_signature_labels() -> None:
    assert ing.is_signature_label("Signature of Applicant")
    assert ing.is_signature_label("Left Thumb impression")
    assert ing.is_signature_label("Affix photograph")
    assert not ing.is_signature_label("Full Name")


def test_label_filter() -> None:
    assert ing.is_label_text("Full Name")
    assert not ing.is_label_text("(in BLOCK CAPITALS)")
    assert not ing.is_label_text("12")
    assert not ing.is_label_text("one two three four five six seven eight nine")


def test_normalize_label_strips_glyph_codes_and_colons() -> None:
    assert ing.normalize_label("Name (cid:1) :") == "Name"
