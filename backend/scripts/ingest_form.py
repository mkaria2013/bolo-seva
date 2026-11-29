"""Propose a fieldmap.json for an official bank PDF.

This is a build-time tool. A developer runs it once for each new form.
The output is a proposal. A human must review every field and then set
``verified`` to true. The script always writes ``"verified": false``.

Usage:

    python -I ingest_form.py <input.pdf> [--out fieldmap.json] [--page N] [--json]

Three strategies run in this order:

1. AcroForm probe (pypdf). Real form fields become ``acroform`` placements.
2. Label extraction (pdfplumber). Each label gets a ``line`` placement.
   The value box goes to the right of the label, or below it.
3. Comb detection (pdfplumber). A run of equal-pitch vertical rules
   becomes a ``comb`` placement. A comb beats a line next to a label.

Offset rule for an anchored placement: ``dx`` and ``dy`` measure from the
bottom-left corner of the anchor label to the bottom-left corner of the box.
Units are PDF points. The y axis points up, as in the PDF itself.

Dependencies: pypdf and pdfplumber. Both load lazily. The module imports
without them. Install both with ``pip install pypdf pdfplumber``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent

# --- Tunable constants (PDF points) ---------------------------------------

BASELINE_TOL = 2.0  # Words within this distance share a baseline.
PITCH_TOL = 0.5  # Comb cells may differ in pitch by this much.
MIN_RULES = 3  # A comb needs this many vertical rules.
MIN_PITCH = 2.5
MAX_PITCH = 60.0
RULE_MIN_H = 4.0  # A vertical rule is at least this tall.
RULE_MAX_H = 40.0  # A taller vertical line is a table border, not a comb.
YRANGE_TOL = 1.5  # Rules in one comb share top and bottom within this.
LABEL_GAP = 4.0  # Space between a label and its value box.
MIN_LINE_WIDTH = 40.0  # A value box narrower than this does not fit.
DEFAULT_LINE_WIDTH = 200.0
DEFAULT_LINE_HEIGHT = 14.0
PAGE_MARGIN = 36.0
REGION_W = 120.0
REGION_H = 50.0
MAX_LABEL_WORDS = 8
MAX_LABEL_CHARS = 60

SIGNATURE_RE = re.compile(r"signature|thumb|photo|affix", re.IGNORECASE)

# The first matching row wins. Order matters: PAN must come before name.
TYPE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("aadhaar", (r"aadhaar", r"aadhar", r"\buid\b")),
    ("pan", (r"\bpan\b", r"permanent account")),
    ("ifsc", (r"\bifsc\b",)),
    ("mobile_in", (r"mobile", r"\bphone\b", r"\bcell\b")),
    ("pincode", (r"pin\s*code", r"\bpin\b", r"postal code", r"\bzip\b")),
    ("date", (r"date of birth", r"\bdob\b", r"birth date", r"\bdate\b")),
    ("inr_amount", (r"amount", r"deposit", r"income", r"\brs\b", r"rupees")),
    ("name", (r"\bname\b",)),
)
UPPER_TYPES = {"name", "pan", "ifsc"}


# --- Pure helpers ----------------------------------------------------------


def normalize_label(text: str) -> str:
    """Return the label text without edge colons, stars and spaces."""
    cleaned = re.sub(r"\(cid:\d+\)", " ", text)  # Drop unmapped glyph codes.
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.strip(" :*.-_–—").strip()


def derive_id(label: str, used: set[str] | None = None) -> str:
    """Return a snake_case field id from a label.

    The id matches ``^[a-z][a-z0-9_]*$``. A repeated id gets a number suffix.
    The function adds the new id to ``used``.
    """
    ascii_text = (
        unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode("ascii")
    )
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    slug = re.sub(r"^[^a-z]+", "", slug)  # The id must start with a letter.
    slug = slug[:40].strip("_") or "field"
    if used is None:
        return slug
    candidate = slug
    n = 2
    while candidate in used:
        candidate = f"{slug}_{n}"
        n += 1
    used.add(candidate)
    return candidate


def guess_type(label: str) -> tuple[str, bool]:
    """Guess the field type from the label text.

    Return the type and a flag. The flag is true when a keyword matched.
    """
    lowered = label.lower()
    for type_name, patterns in TYPE_KEYWORDS:
        if any(re.search(p, lowered) for p in patterns):
            return type_name, True
    return "text", False


def is_signature_label(label: str) -> bool:
    """Return true when the label asks for a signature, thumb or photo."""
    return SIGNATURE_RE.search(label) is not None


def is_label_text(text: str) -> bool:
    """Return true when a phrase looks like a field label."""
    cleaned = normalize_label(text)
    if len(cleaned) > MAX_LABEL_CHARS or len(cleaned.split()) > MAX_LABEL_WORDS:
        return False
    if cleaned.startswith("("):  # A hint such as "(in BLOCK CAPITALS)".
        return False
    return sum(ch.isalpha() for ch in cleaned) >= 2


def group_words_by_baseline(
    words: list[dict[str, Any]], tol: float = BASELINE_TOL
) -> list[list[dict[str, Any]]]:
    """Group words that share a baseline.

    Each word is a dict with ``x0``, ``x1``, ``top`` and ``bottom``.
    Return lines from top to bottom. Words in a line run left to right.
    """
    lines: list[list[dict[str, Any]]] = []
    for word in sorted(words, key=lambda w: (w["bottom"], w["x0"])):
        if lines:
            ref = sum(w["bottom"] for w in lines[-1]) / len(lines[-1])
            if abs(word["bottom"] - ref) <= tol:
                lines[-1].append(word)
                continue
        lines.append([word])
    return [sorted(line, key=lambda w: w["x0"]) for line in lines]


def split_phrases(
    line: list[dict[str, Any]], max_gap: float | None = None
) -> list[dict[str, Any]]:
    """Split one line of words into phrases at wide gaps.

    The default gap is 0.8 times the mean word height, at least 5 points.
    """
    if not line:
        return []
    if max_gap is None:
        mean_h = sum(w["bottom"] - w["top"] for w in line) / len(line)
        max_gap = max(5.0, 0.8 * mean_h)
    groups: list[list[dict[str, Any]]] = [[line[0]]]
    for word in line[1:]:
        if word["x0"] - groups[-1][-1]["x1"] > max_gap:
            groups.append([word])
        else:
            groups[-1].append(word)
    return [
        {
            "text": " ".join(w["text"] for w in g),
            "x0": g[0]["x0"],
            "x1": g[-1]["x1"],
            "top": min(w["top"] for w in g),
            "bottom": max(w["bottom"] for w in g),
        }
        for g in groups
    ]


def extract_phrases(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return every phrase of a page in reading order."""
    out: list[dict[str, Any]] = []
    for line_no, line in enumerate(group_words_by_baseline(words)):
        for phrase in split_phrases(line):
            phrase["line"] = line_no
            out.append(phrase)
    return out


def assign_occurrences(phrases: list[dict[str, Any]]) -> None:
    """Set ``label`` and ``occurrence`` on each phrase.

    The count runs in reading order. It ignores case and edge colons.
    """
    seen: dict[str, int] = {}
    for phrase in phrases:
        label = normalize_label(phrase["text"])
        key = label.casefold()
        seen[key] = seen.get(key, 0) + 1
        phrase["label"] = label
        phrase["occurrence"] = seen[key]


def dedupe_close(values: list[float], min_gap: float = 1.0) -> list[float]:
    """Sort values and drop each value closer than ``min_gap`` to the last."""
    out: list[float] = []
    for v in sorted(values):
        if not out or v - out[-1] >= min_gap:
            out.append(v)
    return out


@dataclass(frozen=True)
class PitchRun:
    """A run of equally spaced positions."""

    start: int  # Index of the first rule in the deduplicated list.
    count: int  # Number of rules.
    first_x: float
    pitch: float


def detect_pitch_runs(
    xs: list[float],
    tol: float = PITCH_TOL,
    min_rules: int = MIN_RULES,
    min_pitch: float = MIN_PITCH,
    max_pitch: float = MAX_PITCH,
) -> list[PitchRun]:
    """Find runs of at least ``min_rules`` positions with a constant pitch.

    A step may differ from the run mean by ``tol`` points at most.
    """
    pos = dedupe_close(xs)
    runs: list[PitchRun] = []
    i = 0
    while i < len(pos) - 1:
        j = i + 1
        pitch = pos[j] - pos[i]
        if not (min_pitch <= pitch <= max_pitch):
            i += 1
            continue
        while j + 1 < len(pos) and abs((pos[j + 1] - pos[j]) - pitch) <= tol:
            j += 1
            pitch = (pos[j] - pos[i]) / (j - i)
        count = j - i + 1
        if count >= min_rules:
            runs.append(PitchRun(i, count, pos[i], (pos[j] - pos[i]) / (j - i)))
            i = j + 1
        else:
            i += 1
    return runs


def group_by_yrange(
    items: list[tuple[float, float, float]], tol: float = YRANGE_TOL
) -> list[list[tuple[float, float, float]]]:
    """Group ``(x, top, bottom)`` items that share a y range within ``tol``."""
    groups: list[list[tuple[float, float, float]]] = []
    for item in sorted(items, key=lambda t: (t[1], t[2], t[0])):
        for g in groups:
            if abs(g[0][1] - item[1]) <= tol and abs(g[0][2] - item[2]) <= tol:
                g.append(item)
                break
        else:
            groups.append([item])
    return groups


@dataclass
class Comb:
    """A detected comb. Coordinates are top-down, as pdfplumber gives them."""

    x0: float
    x1: float
    top: float
    bottom: float
    cells: int
    pitch: float


def find_combs(
    rules: list[tuple[float, float, float]],
    cell_rects: list[tuple[float, float, float]] | None = None,
) -> list[Comb]:
    """Find combs from vertical rules and from separate cell rectangles.

    ``rules`` hold ``(x, top, bottom)``. ``cell_rects`` hold ``(x0, top, bottom)``
    for boxes that have a gap between them. Cells from rules are ``rules - 1``.
    """
    found: list[Comb] = []
    for group in group_by_yrange(rules):
        top = sum(g[1] for g in group) / len(group)
        bottom = sum(g[2] for g in group) / len(group)
        pos = dedupe_close([g[0] for g in group])
        for run in detect_pitch_runs([g[0] for g in group]):
            last = pos[run.start + run.count - 1]
            found.append(Comb(run.first_x, last, top, bottom, run.count - 1, run.pitch))
    for group in group_by_yrange(cell_rects or []):
        top = sum(g[1] for g in group) / len(group)
        bottom = sum(g[2] for g in group) / len(group)
        pos = dedupe_close([g[0] for g in group])
        for run in detect_pitch_runs([g[0] for g in group]):
            last = pos[run.start + run.count - 1]
            comb = Comb(run.first_x, last + run.pitch, top, bottom, run.count, run.pitch)
            if not any(_overlaps(comb, c) for c in found):
                found.append(comb)
    return sorted(found, key=lambda c: (c.top, c.x0))


def _overlaps(a: Comb, b: Comb) -> bool:
    same_row = abs(a.top - b.top) <= YRANGE_TOL * 2
    return same_row and a.x0 < b.x1 and b.x0 < a.x1


def nearest_label_for_comb(
    comb: Comb, phrases: list[dict[str, Any]]
) -> dict[str, Any] | None:
    """Pick the label that belongs to a comb.

    A label on the left of the comb wins. Else the label just above wins.
    """
    left = [
        p
        for p in phrases
        if p["x1"] <= comb.x0 + 2
        and comb.x0 - p["x1"] <= 150
        and comb.top - 3 <= (p["top"] + p["bottom"]) / 2 <= comb.bottom + 3
    ]
    if left:
        return max(left, key=lambda p: p["x1"])
    above = [
        p
        for p in phrases
        if p["bottom"] <= comb.top + 2
        and comb.top - p["bottom"] <= 18
        and p["x0"] <= comb.x1
        and p["x1"] >= comb.x0 - 5
    ]
    if above:
        return max(above, key=lambda p: p["bottom"])
    return None


# --- Placement builders ----------------------------------------------------


def _render_for(type_name: str | None, cells: int | None, size: float = 10.0) -> dict[str, Any]:
    render: dict[str, Any] = {"font": "mono", "size": size}
    if type_name in UPPER_TYPES:
        render["case"] = "upper"
    if type_name == "date" and cells == 8:
        render["format"] = "DDMMYYYY"
    return render


def _anchor_offsets(
    phrase: dict[str, Any], page_h: float, box_x: float, box_bottom_td: float
) -> tuple[float, float]:
    """Return ``(dx, dy)`` from the label corner to the box corner.

    ``box_bottom_td`` is the box bottom in top-down coordinates.
    """
    anchor_y = page_h - phrase["bottom"]
    box_y = page_h - box_bottom_td
    return round(box_x - phrase["x0"], 2), round(box_y - anchor_y, 2)


def _anchor(phrase: dict[str, Any]) -> dict[str, Any]:
    return {"text": phrase["label"], "occurrence": phrase["occurrence"]}


def build_comb_field(
    comb: Comb,
    phrase: dict[str, Any] | None,
    page: int,
    page_h: float,
    used: set[str],
    index: int,
) -> tuple[dict[str, Any], list[str]]:
    """Build one comb field and its review notes."""
    notes: list[str] = []
    placement: dict[str, Any] = {"type": "comb"}
    if phrase is not None:
        label = phrase["label"]
        type_name, matched = guess_type(label)
        dx, dy = _anchor_offsets(phrase, page_h, comb.x0, comb.bottom)
        placement["anchor"] = _anchor(phrase)
        placement["dx"] = dx
        placement["dy"] = dy
        if phrase["occurrence"] > 1:
            notes.append(f"label repeats, occurrence {phrase['occurrence']}")
    else:
        label = f"Comb {index} page {page}"
        type_name, matched = "text", False
        placement["x"] = round(max(comb.x0, 0.0), 2)
        placement["y"] = round(max(page_h - comb.bottom, 0.0), 2)
        notes.append("no label near this comb")
    if not matched:
        notes.append("type not guessed, check it")
    placement["cells"] = comb.cells
    placement["cell_width"] = round(comb.pitch, 2)
    placement["height"] = round(comb.bottom - comb.top, 2)
    size = round(min(11.0, max(6.0, placement["height"] * 0.6)), 1)
    field_def = {
        "id": derive_id(label, used),
        "page": page,
        "type": type_name,
        "label": {"en": label},
        "placement": placement,
        "render": _render_for(type_name, comb.cells, size),
        "max_chars": comb.cells,
        "verified": False,
    }
    return field_def, notes


def build_region_field(
    phrase: dict[str, Any], page: int, page_h: float, used: set[str]
) -> tuple[dict[str, Any], list[str]]:
    """Build a blank-by-design region for a signature, thumb or photo label."""
    _ = page_h  # Offsets do not need the page height here.
    dy = round(-(REGION_H + 2), 2)  # The box hangs below the label baseline.
    dx = round(phrase["x1"] + LABEL_GAP - phrase["x0"], 2)
    field_def = {
        "id": derive_id(phrase["label"], used),
        "page": page,
        "label": {"en": phrase["label"]},
        "placement": {
            "type": "region",
            "anchor": _anchor(phrase),
            "dx": dx,
            "dy": dy,
            "w": REGION_W,
            "h": REGION_H,
        },
        "render": {"leave_blank": True, "reason": "signature_required_in_person"},
        "verified": False,
    }
    return field_def, ["signature area, check the box size"]


def find_underline(
    phrase: dict[str, Any], hlines: list[tuple[float, float, float]]
) -> tuple[float, float] | None:
    """Find a horizontal rule right of a label on the same baseline.

    Each rule is ``(x0, x1, y)`` in top-down coordinates. Return ``(x0, x1)``.
    """
    best: tuple[float, float] | None = None
    for x0, x1, y in hlines:
        if x0 < phrase["x1"] - 5 or not (phrase["bottom"] - 3 <= y <= phrase["bottom"] + 8):
            continue
        if best is None or x0 < best[0]:
            best = (x0, x1)
    return best


def build_line_field(
    phrase: dict[str, Any],
    phrases: list[dict[str, Any]],
    hlines: list[tuple[float, float, float]],
    page: int,
    page_w: float,
    page_h: float,
    used: set[str],
) -> tuple[dict[str, Any], list[str]]:
    """Build a line field. Try the right of the label first, then below."""
    notes: list[str] = []
    label = phrase["label"]
    type_name, matched = guess_type(label)
    if not matched:
        notes.append("type not guessed, check it")
    if phrase["occurrence"] > 1:
        notes.append(f"label repeats, occurrence {phrase['occurrence']}")

    right_phrases = [
        q for q in phrases if q["line"] == phrase["line"] and q["x0"] > phrase["x1"]
    ]
    end = (min(q["x0"] for q in right_phrases) - LABEL_GAP) if right_phrases else page_w - PAGE_MARGIN
    start = phrase["x1"] + LABEL_GAP
    rule = find_underline(phrase, hlines)
    if rule is not None:
        start = max(start, rule[0])
        end = min(end, rule[1])
    width = end - start

    if width >= MIN_LINE_WIDTH:
        box_x = start
        box_bottom_td = phrase["bottom"] + 2
        box_w = min(width, DEFAULT_LINE_WIDTH)
    else:
        box_x = phrase["x0"]
        box_bottom_td = phrase["bottom"] + 3 + DEFAULT_LINE_HEIGHT
        box_w = min(DEFAULT_LINE_WIDTH, page_w - PAGE_MARGIN - phrase["x0"])
        notes.append("no room on the right, placed below")
        top_td = box_bottom_td - DEFAULT_LINE_HEIGHT
        blocked = any(
            q is not phrase
            and q["top"] < box_bottom_td
            and q["bottom"] > top_td
            and q["x0"] < box_x + box_w
            and q["x1"] > box_x
            for q in phrases
        )
        if blocked:
            notes.append("text sits below the label, check the position")
    dx, dy = _anchor_offsets(phrase, page_h, box_x, box_bottom_td)
    field_def = {
        "id": derive_id(label, used),
        "page": page,
        "type": type_name,
        "label": {"en": label},
        "placement": {
            "type": "line",
            "anchor": _anchor(phrase),
            "dx": dx,
            "dy": dy,
            "width": round(max(box_w, 1.0), 2),
            "height": DEFAULT_LINE_HEIGHT,
        },
        "render": _render_for(type_name, None),
        "verified": False,
    }
    return field_def, notes


# --- Strategy 1: AcroForm probe --------------------------------------------


def _resolve(obj: Any) -> Any:
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _inherited(widget: Any, key: str) -> Any:
    node = widget
    for _ in range(20):
        if node is None:
            return None
        if key in node:
            return _resolve(node[key])
        node = _resolve(node["/Parent"]) if "/Parent" in node else None
    return None


def _qualified_name(widget: Any) -> str:
    parts: list[str] = []
    node = widget
    for _ in range(20):
        if node is None:
            break
        if "/T" in node:
            parts.insert(0, str(_resolve(node["/T"])))
        node = _resolve(node["/Parent"]) if "/Parent" in node else None
    return ".".join(parts)


def probe_acroform(reader: Any, only_page: int | None) -> list[dict[str, Any]]:
    """Read the AcroForm widgets with pypdf. Return one dict for each field."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for page_no, page in enumerate(reader.pages, start=1):
        if only_page is not None and page_no != only_page:
            continue
        for annot in _resolve(page.get("/Annots")) or []:
            widget = _resolve(annot)
            if widget.get("/Subtype") != "/Widget":
                continue
            name = _qualified_name(widget)
            if not name or name in seen:
                continue
            seen.add(name)
            rect = [float(_resolve(v)) for v in widget.get("/Rect", [0, 0, 0, 0])]
            options: list[str] = []
            for opt in _inherited(widget, "/Opt") or []:
                opt = _resolve(opt)
                options.append(str(_resolve(opt[-1])) if isinstance(opt, list) else str(opt))
            tooltip = widget.get("/TU") or _inherited(widget, "/TU")
            max_len = _inherited(widget, "/MaxLen")
            out.append(
                {
                    "name": name,
                    "page": page_no,
                    "ft": str(_inherited(widget, "/FT") or ""),
                    "tooltip": str(tooltip) if tooltip else "",
                    "rect": rect,
                    "options": options,
                    "max_len": int(max_len) if max_len else None,
                }
            )
    return out


def build_acroform_field(
    widget: dict[str, Any], used: set[str]
) -> tuple[dict[str, Any], list[str]]:
    """Build a field from one AcroForm widget."""
    notes: list[str] = []
    label = widget["tooltip"] or widget["name"].split(".")[-1]
    ft = widget["ft"]
    if ft == "/Sig" or is_signature_label(label):
        x0, y0, x1, y1 = (
            min(widget["rect"][0], widget["rect"][2]),
            min(widget["rect"][1], widget["rect"][3]),
            max(widget["rect"][0], widget["rect"][2]),
            max(widget["rect"][1], widget["rect"][3]),
        )
        field_def = {
            "id": derive_id(label, used),
            "page": widget["page"],
            "label": {"en": label},
            "placement": {
                "type": "region",
                "x": round(max(x0, 0.0), 2),
                "y": round(max(y0, 0.0), 2),
                "w": round(max(x1 - x0, 1.0), 2),
                "h": round(max(y1 - y0, 1.0), 2),
            },
            "render": {"leave_blank": True, "reason": "signature_required_in_person"},
            "verified": False,
        }
        return field_def, ["signature area"]
    options: dict[str, dict[str, str]] | None = None
    if ft == "/Btn":
        type_name = "bool"
    elif ft == "/Ch" and widget["options"]:
        type_name = "enum"
        options = {}
        option_ids: set[str] = set()
        for text in widget["options"]:
            options[derive_id(text, option_ids)] = {"en": text}
    else:
        type_name, matched = guess_type(label)
        if not matched:
            notes.append("type not guessed, check it")
    field_def: dict[str, Any] = {
        "id": derive_id(label, used),
        "page": widget["page"],
        "type": type_name,
        "label": {"en": label},
        "placement": {"type": "acroform", "field_name": widget["name"]},
        "render": _render_for(type_name, None),
        "verified": False,
    }
    if options:
        field_def["options"] = options
    if widget["max_len"]:
        field_def["max_chars"] = widget["max_len"]
    if not widget["tooltip"]:
        notes.append("label taken from the field name")
    return field_def, notes


# --- Strategies 2 and 3: pdfplumber ----------------------------------------


def collect_geometry(
    page: Any,
) -> tuple[list[tuple[float, float, float]], list[tuple[float, float, float]], list[tuple[float, float, float]]]:
    """Return vertical rules, cell rectangles and horizontal rules of a page.

    Vertical rules are ``(x, top, bottom)``. Cell rectangles are
    ``(x0, top, bottom)``. Horizontal rules are ``(x0, x1, y)``.
    """
    vrules: list[tuple[float, float, float]] = []
    cells: list[tuple[float, float, float]] = []
    hlines: list[tuple[float, float, float]] = []
    for ln in page.lines:
        w, h = abs(ln["x1"] - ln["x0"]), abs(ln["bottom"] - ln["top"])
        if w <= 0.5 and RULE_MIN_H <= h <= RULE_MAX_H:
            vrules.append(((ln["x0"] + ln["x1"]) / 2, ln["top"], ln["bottom"]))
        elif h <= 0.5 and w >= 20:
            hlines.append((ln["x0"], ln["x1"], (ln["top"] + ln["bottom"]) / 2))
    for r in page.rects:
        w, h = r["x1"] - r["x0"], r["bottom"] - r["top"]
        if w <= 1.5 and RULE_MIN_H <= h <= RULE_MAX_H:
            vrules.append(((r["x0"] + r["x1"]) / 2, r["top"], r["bottom"]))
        elif h <= 1.5 and w >= 20:
            hlines.append((r["x0"], r["x1"], (r["top"] + r["bottom"]) / 2))
        elif MIN_PITCH <= w <= MAX_PITCH and RULE_MIN_H <= h <= RULE_MAX_H:
            cells.append((r["x0"], r["top"], r["bottom"]))
            vrules.append((r["x0"], r["top"], r["bottom"]))
            vrules.append((r["x1"], r["top"], r["bottom"]))
    return vrules, cells, hlines


def process_page(
    page: Any, page_no: int, used: set[str]
) -> tuple[list[dict[str, Any]], list[tuple[str, str]], dict[str, int], int]:
    """Run strategies 2 and 3 on one pdfplumber page.

    Return fields, review notes, counts, and the number of words found.
    """
    page_w, page_h = float(page.width), float(page.height)
    words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
    phrases = extract_phrases(words)
    assign_occurrences(phrases)
    labels = [p for p in phrases if is_label_text(p["text"])]
    vrules, cell_rects, hlines = collect_geometry(page)
    combs = find_combs(vrules, cell_rects)

    entries: list[tuple[float, float, dict[str, Any], list[str]]] = []
    used_labels: set[int] = set()
    comb_labels = [p for p in labels if not is_signature_label(p["label"])]
    for i, comb in enumerate(combs, start=1):
        phrase = nearest_label_for_comb(comb, comb_labels)
        if phrase is not None:
            used_labels.add(id(phrase))
        fd, notes = build_comb_field(comb, phrase, page_no, page_h, used, i)
        entries.append((comb.top, comb.x0, fd, notes))
    for phrase in labels:
        if id(phrase) in used_labels:
            continue
        if is_signature_label(phrase["label"]):
            fd, notes = build_region_field(phrase, page_no, page_h, used)
        else:
            fd, notes = build_line_field(
                phrase, labels, hlines, page_no, page_w, page_h, used
            )
        entries.append((phrase["top"], phrase["x0"], fd, notes))
    entries.sort(key=lambda e: (round(e[0]), e[1]))
    counts = {
        "comb": sum(1 for e in entries if e[2]["placement"]["type"] == "comb"),
        "line": sum(1 for e in entries if e[2]["placement"]["type"] == "line"),
        "region": sum(1 for e in entries if e[2]["placement"]["type"] == "region"),
    }
    fields = [e[2] for e in entries]
    review = [(e[2]["id"], n) for e in entries for n in e[3]]
    return fields, review, counts, len(words)


# --- Orchestration ---------------------------------------------------------


@dataclass
class Report:
    """The result of one ingest run."""

    pages: int = 0
    has_text_layer: bool | None = None
    counts: dict[str, int] = field(
        default_factory=lambda: {"acroform": 0, "line": 0, "comb": 0, "region": 0}
    )
    review: list[tuple[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)


def ingest(pdf_path: Path, only_page: int | None = None) -> Report:
    """Run the three strategies on a PDF and return a report."""
    report = Report()
    used: set[str] = set()
    acro_pages: set[int] = set()

    try:
        from pypdf import PdfReader  # Lazy import. The module loads without it.
    except ImportError:
        report.warnings.append("pypdf is missing. Run: pip install pypdf")
        reader = None
    else:
        reader = PdfReader(str(pdf_path))
        report.pages = len(reader.pages)
        for widget in probe_acroform(reader, only_page):
            fd, notes = build_acroform_field(widget, used)
            report.fields.append(fd)
            report.review.extend((fd["id"], n) for n in notes)
            report.counts["acroform"] += 1
            acro_pages.add(widget["page"])

    try:
        import pdfplumber  # Lazy import. The module loads without it.
    except ImportError:
        report.warnings.append(
            "pdfplumber is missing. Label and comb detection skipped. "
            "Run: pip install pdfplumber"
        )
        return report

    word_total = 0
    with pdfplumber.open(str(pdf_path)) as pdf:
        report.pages = len(pdf.pages)
        for page_no, page in enumerate(pdf.pages, start=1):
            if only_page is not None and page_no != only_page:
                continue
            if page_no in acro_pages:
                continue
            fields, review, counts, n_words = process_page(page, page_no, used)
            word_total += n_words
            report.fields.extend(fields)
            report.review.extend(review)
            for key, value in counts.items():
                report.counts[key] += value
    report.has_text_layer = word_total > 0 or bool(acro_pages)
    if reader is not None and word_total == 0 and not acro_pages:
        report.warnings.append("No text layer found. The PDF is a scan. Use OCR.")
    report.fields.sort(key=lambda f: f["page"])  # Stable: keeps order inside a page.
    return report


def build_fieldmap(report: Report) -> dict[str, Any]:
    """Wrap the fields in the FieldMap shape."""
    return {
        "strategy_notes": (
            "Proposed by backend/scripts/ingest_form.py. Every field is "
            "unverified. Anchored offsets (dx, dy) run from the bottom-left "
            "of the label to the bottom-left of the box, in PDF points, "
            "y up. A human must review each field."
        ),
        "fields": report.fields,
    }


def validate_fieldmap(data: dict[str, Any]) -> str | None:
    """Validate against the FieldMap model. Return an error text or None."""
    sys.path.insert(0, str(BACKEND_DIR))
    try:
        from app.forms.models import FieldMap
    except ImportError as exc:
        return f"could not import FieldMap, validation skipped: {exc}"
    try:
        FieldMap.model_validate(data)
    except Exception as exc:  # Pydantic raises ValidationError.
        return str(exc)
    return None


def print_summary(report: Report, as_json: bool) -> None:
    """Print the human summary, or a JSON summary, to stderr."""
    if as_json:
        print(
            json.dumps(
                {
                    "pages": report.pages,
                    "text_layer": report.has_text_layer,
                    "counts": report.counts,
                    "review": [{"id": i, "note": n} for i, n in report.review],
                    "warnings": report.warnings,
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return
    err = sys.stderr
    print("Ingest summary", file=err)
    print(f"  pages: {report.pages}", file=err)
    layer = {True: "yes", False: "no", None: "unknown"}[report.has_text_layer]
    print(f"  text layer: {layer}", file=err)
    for name, count in report.counts.items():
        print(f"  {name}: {count}", file=err)
    print(f"  fields proposed: {len(report.fields)} (all unverified)", file=err)
    for warning in report.warnings:
        print(f"  WARNING: {warning}", file=err)
    if report.review:
        print("Fields that need review:", file=err)
        for field_id, note in report.review:
            print(f"  - {field_id}: {note}", file=err)


def main(argv: list[str] | None = None) -> int:
    """Run the command line tool."""
    parser = argparse.ArgumentParser(description="Propose a fieldmap.json for a bank PDF.")
    parser.add_argument("pdf", type=Path, help="input PDF")
    parser.add_argument("--out", type=Path, help="write the JSON here, not to stdout")
    parser.add_argument("--page", type=int, help="scan only this page (1-based)")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    args = parser.parse_args(argv)

    if not args.pdf.is_file():
        print(f"error: file not found: {args.pdf}", file=sys.stderr)
        return 2
    try:
        report = ingest(args.pdf, args.page)
    except Exception as exc:  # A damaged PDF raises many error types.
        print(f"error: could not read the PDF: {exc}", file=sys.stderr)
        return 2

    data = build_fieldmap(report)
    print_summary(report, args.json)
    status = 0
    if not report.fields:
        print("warning: no fields found. The map is empty.", file=sys.stderr)
        status = 1
    else:
        problem = validate_fieldmap(data)
        if problem:
            print(f"warning: FieldMap validation: {problem}", file=sys.stderr)
            status = 1

    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"wrote {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return status


if __name__ == "__main__":
    sys.exit(main())
