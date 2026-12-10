"""Put the canonical values on the official PDF..

The rule from docs/design-rules.md: we add a text layer and nothing else. We never
restyle, re-flow, re-brand or watermark the bank's own page. A watermark is the
fastest way to get a form rejected at the counter.

How it works:

1. Build one overlay page for each page of the source PDF, with ReportLab.
2. Draw each value at its position from ``fieldmap.json``.
3. Merge the overlays onto the source pages with pypdf.

Coordinates are PDF points. The origin is the bottom-left of the page. For a
box, ``(x, y)`` is its bottom-left corner.

A field with ``render.leave_blank`` is never drawn. A signature, a
thumb impression and a photo stay empty. The citizen signs the printed form.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
from dataclasses import dataclass, field as dataclass_field
from typing import Literal, Mapping, Sequence

from pypdf import PdfReader, PdfWriter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

from app.forms import fonts
from app.forms.models import (
    AcroFormPlacement,
    CheckboxGroupPlacement,
    CombPlacement,
    FieldDef,
    FieldType,
    FieldValue,
    Language,
    LinePlacement,
    Positioned,
    RegionPlacement,
)
from app.forms.pack import FormPack

log = logging.getLogger("app.forms.filler")

# The ratio of cap height to font size, for most fonts. We centre capitals in a
# box with it. A bank form holds capitals, so this is the right measure.
_CAP_RATIO = 0.70

# A label phrase is at most this many words. The ingester uses the same cap.
_MAX_ANCHOR_WORDS = 10
# Words within this many points of each other sit on one line.
_LINE_TOLERANCE = 3.0

IssueKind = Literal[
    "overflow",
    "unknown_option",
    "bad_date",
    "anchor_not_found",
    "anchor_unsupported",
    "acroform_unsupported",
    "no_position",
    "unprintable",
]


@dataclass(frozen=True)
class FillIssue:
    """One problem with one field. ``preflight`` decides if it blocks."""

    field_id: str
    kind: IssueKind
    detail: str


@dataclass
class FillResult:
    pdf: bytes
    filled: list[str] = dataclass_field(default_factory=list)
    blank_by_design: list[str] = dataclass_field(default_factory=list)
    issues: list[FillIssue] = dataclass_field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


# ---------------------------------------------------------------------------
# 1. Turn a canonical value into the exact characters for the box
# ---------------------------------------------------------------------------


def _format_date(raw: str, layout: str | None) -> tuple[str | None, str | None]:
    """ISO date to the layout the box wants. Return (text, error)."""
    try:
        day = dt.date.fromisoformat(raw)
    except ValueError:
        return None, f"not an ISO date: {raw!r}"
    pattern = (layout or "DDMMYYYY").upper()
    out = (
        pattern.replace("DD", f"{day.day:02d}")
        .replace("MM", f"{day.month:02d}")
        .replace("YYYY", f"{day.year:04d}")
        .replace("YY", f"{day.year % 100:02d}")
    )
    return out, None


def _enum_text(field: FieldDef, code: str, language: Language) -> tuple[str | None, str | None]:
    """An option code to its label. A form holds words, not our internal code."""
    options = field.options or {}
    label = options.get(code)
    if label is None:
        return None, f"{code!r} is not an option of {field.id}"
    text = getattr(label, language.value.split("-")[0], None) or label.en
    return text, None


def format_value(
    field: FieldDef, value: FieldValue, language: Language = Language.EN
) -> tuple[str | None, FillIssue | None]:
    """The characters to draw, or an issue. ``None`` text means draw nothing."""
    if value is None or value == "":
        return None, None

    if field.type is FieldType.DATE and isinstance(value, str):
        layout = field.render.format
        if layout and layout.startswith("copy_of:"):
            # "copy_of:dob|DD": a copy of a date prints its own piece of it.
            layout = layout.partition("|")[2] or None
        text, err = _format_date(value, layout)
        if err:
            return None, FillIssue(field.id, "bad_date", err)
    elif field.type is FieldType.ENUM and isinstance(value, str):
        text, err = _enum_text(field, value, language)
        if err:
            return None, FillIssue(field.id, "unknown_option", err)
    elif isinstance(value, bool):
        # A yes or no box. The form holds a word, not "True".
        text = "YES" if value else "NO"
    elif isinstance(value, int):
        text = str(value)
    else:
        text = str(value)

    if text is None:
        return None, None
    text = text.strip()
    if field.render.part is not None:
        pieces = [p.strip() for p in text.split(",")]
        text = pieces[field.render.part] if field.render.part < len(pieces) else ""
        if not text:
            return None, None
    if field.render.case == "upper":
        text = text.upper()
    if field.render.format and field.render.format.startswith("segments:"):
        return _segmented(field, text)
    return text, None


def parse_segments(layout: str) -> list[tuple[int, int]]:
    """ "segments:4+10,15+8,24+6" -> [(4, 10), (15, 8), (24, 6)]: first, middle, last."""
    out = []
    for part in layout.split(":", 1)[1].split(","):
        start, _, size = part.partition("+")
        out.append((int(start), int(size)))
    return out


def _segmented(field: FieldDef, text: str) -> tuple[str | None, FillIssue | None]:
    """A name in its sections: the first word, the middle words, the last word.

    One character per comb cell, spaces elsewhere, so the prefix and the grey
    separator cells stay empty. A part longer than its section is an overflow,
    never cut.
    """
    sections = parse_segments(field.render.format or "")
    words = text.split()
    if not words:
        return None, None
    if len(sections) == 2:  # first and last only
        parts = [words[0], " ".join(words[1:])]
    else:
        parts = [words[0], " ".join(words[1:-1]), words[-1] if len(words) > 1 else ""]
    width = max(start + size for start, size in sections)
    cells = [" "] * width
    for (start, size), part in zip(sections, parts):
        if len(part) > size:
            return None, FillIssue(field.id, "overflow", f"{part!r} has {len(part)} letters; its section holds {size}")
        for i, ch in enumerate(part):
            cells[start + i] = ch
    return "".join(cells).rstrip(), None


# ---------------------------------------------------------------------------
# 2. Find the position
# ---------------------------------------------------------------------------


def _anchor_index(pdf_bytes: bytes) -> dict[tuple[int, str, int], tuple[float, float, float, float]]:
    """Map (page, label text, occurrence) to a box, for anchored placements.

    An anchor survives a re-issue of the PDF, so docs/design-rules.md prefers it. This needs
    pdfplumber. Without pdfplumber, anchored fields report an issue and the
    absolute fields still work.
    """
    try:
        import pdfplumber  # imported here: the module is optional
    except ImportError:
        return {}

    index: dict[tuple[int, str, int], tuple[float, float, float, float]] = {}
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as doc:
        for page_no, page in enumerate(doc.pages, start=1):
            height = float(page.height)
            seen: dict[str, int] = {}
            for line in _lines_of(page):
                # A label is often several words, such as "Date of Birth". The
                # ingester writes the whole phrase as the anchor, so index every
                # run of words on a line, not single words only.
                for start in range(len(line)):
                    for length in range(1, _MAX_ANCHOR_WORDS + 1):
                        run = line[start : start + length]
                        if len(run) < length:
                            break
                        text = " ".join(str(w["text"]) for w in run).strip()
                        if not text:
                            continue
                        seen[text] = seen.get(text, 0) + 1
                        # pdfplumber measures from the top of the page. PDF
                        # measures from the bottom. Convert once, here, so the
                        # rest of this module uses one coordinate system.
                        box = (
                            min(float(w["x0"]) for w in run),
                            height - max(float(w["bottom"]) for w in run),
                            max(float(w["x1"]) for w in run),
                            height - min(float(w["top"]) for w in run),
                        )
                        index.setdefault((page_no, text, seen[text]), box)
    return index


def _lines_of(page: object) -> list[list[dict[str, object]]]:
    """Group the words of a page into lines, in reading order.

    The ingester groups by baseline in the same way. Both sides must agree, or
    an anchor stops matching.
    """
    words = page.extract_words(use_text_flow=False)  # type: ignore[attr-defined]
    rows: dict[int, list[dict[str, object]]] = {}
    for word in words:
        key = int(round(float(word["top"]) / _LINE_TOLERANCE))
        rows.setdefault(key, []).append(word)
    return [
        sorted(rows[key], key=lambda w: float(w["x0"])) for key in sorted(rows)
    ]


def _normalise(label: str) -> str:
    """Loosen a label for a second try: case, spacing and edge punctuation."""
    return " ".join(label.split()).strip(" _:*.,-–—()").casefold()


def _origin(
    placement: Positioned,
    field_id: str,
    page: int,
    anchors: Mapping[tuple[int, str, int], tuple[float, float, float, float]],
    have_plumber: bool,
) -> tuple[tuple[float, float] | None, FillIssue | None]:
    """The bottom-left corner of the box, from an anchor or an absolute x and y."""
    if placement.x is not None and placement.y is not None:
        return (placement.x + placement.dx, placement.y + placement.dy), None

    anchor = placement.anchor
    if anchor is None:
        return None, FillIssue(field_id, "no_position", "no anchor and no absolute x or y")
    if not have_plumber:
        return None, FillIssue(
            field_id,
            "anchor_unsupported",
            "an anchored field needs pdfplumber; install it or use absolute x and y",
        )
    box = anchors.get((page, anchor.text, anchor.occurrence))
    if box is None:
        # Try again on the normalised label. The ingester counts occurrences on
        # a cleaned label, and we count them on the raw text, so the two can
        # disagree whenever a writing rule of underscores differs between two
        # copies of the same label. Renumber by normalised text and take the
        # one the field map asked for, in reading order.
        want = _normalise(anchor.text)
        matches = [
            (found, text)
            for (pg, text, _occ), found in anchors.items()
            if pg == page and _normalise(text) == want
        ]
        # Reading order: down the page, then left to right.
        matches.sort(key=lambda m: (-m[0][3], m[0][0]))
        if len(matches) >= anchor.occurrence:
            box = matches[anchor.occurrence - 1][0]
    if box is None:
        return None, FillIssue(
            field_id,
            "anchor_not_found",
            f"label {anchor.text!r} occurrence {anchor.occurrence} is not on page {page}",
        )
    # dx and dy run from the label's bottom-left corner, which is the rule the
    # ingester writes into strategy_notes. Both sides must use the same corner.
    return (box[0] + placement.dx, box[1] + placement.dy), None


_ABSOLUTE_CACHE: dict[str, list[FieldDef]] = {}


def with_absolute_positions(pack: FormPack) -> list[FieldDef]:
    """The pack's fields with every anchored box turned into an absolute x and y.

    For the on-screen preview: a browser cannot search the PDF's text for a
    label. Each position comes from the same _anchor_index and _origin that
    draw the filled PDF, so the preview and the download always agree. A box
    whose label is not found keeps its anchor (no preview, never a wrong spot).
    The result is cached per PDF, because reading a long PDF takes a moment.
    """
    key = f"{pack.form_id}:{pack.source.sha256}"
    if key in _ABSOLUTE_CACHE:
        return _ABSOLUTE_CACHE[key]
    fields = list(pack.fieldmap.fields)
    anchored = [f for f in fields if _is_anchored(f)]
    try:
        import pdfplumber  # noqa: F401

        have_plumber = True
    except ImportError:
        have_plumber = False
    if not anchored or not have_plumber:
        _ABSOLUTE_CACHE[key] = fields
        return fields
    anchors = _anchor_index(pack.read_pdf())

    def absolute(placement: Positioned, field_id: str, page: int) -> Positioned | None:
        if placement.anchor is None:
            return placement
        origin, issue = _origin(placement, field_id, page, anchors, have_plumber)
        if issue or origin is None or origin[0] < 0 or origin[1] < 0:
            return None
        return placement.model_copy(update={"anchor": None, "x": origin[0], "y": origin[1], "dx": 0.0, "dy": 0.0})

    out: list[FieldDef] = []
    for f in fields:
        p = f.placement
        if isinstance(p, CheckboxGroupPlacement):
            options = {code: absolute(o, f.id, f.page) for code, o in p.options.items()}
            if all(o is not None for o in options.values()):
                f = f.model_copy(update={"placement": p.model_copy(update={"options": options})})
        elif isinstance(p, Positioned):
            moved = absolute(p, f.id, f.page)
            if moved is not None:
                f = f.model_copy(update={"placement": moved})
        out.append(f)
    _ABSOLUTE_CACHE[key] = out
    return out


def forget_positions(pack: FormPack) -> None:
    """Drop the cached positions of a pack.

    An uploaded form's map can change under the same id and the same PDF (the
    review screen turns a box on or off), and an upload must leave nothing
    behind when it expires.
    """
    _ABSOLUTE_CACHE.pop(f"{pack.form_id}:{pack.source.sha256}", None)


def _is_anchored(f: FieldDef) -> bool:
    p = f.placement
    if isinstance(p, CheckboxGroupPlacement):
        return any(o.anchor is not None for o in p.options.values())
    return isinstance(p, Positioned) and p.anchor is not None


# ---------------------------------------------------------------------------
# 3. Measure and split
# ---------------------------------------------------------------------------


def font_name(field: FieldDef) -> str:
    """The built-in font for a value. A value on a bank form is Latin."""
    return fonts.MONO if field.render.font == "mono" else fonts.SANS


def text_width(text: str, field: FieldDef) -> float:
    """The width of this text in points."""
    return pdfmetrics.stringWidth(text, font_name(field), field.render.size)


def capacity(field: FieldDef) -> int | None:
    """How many characters the box holds, or ``None`` when it is not countable."""
    if isinstance(field.placement, CombPlacement):
        cells = field.placement.cells
        return min(cells, field.max_chars) if field.max_chars else cells
    return field.max_chars


def _split_for_boxes(text: str, fields: Sequence[FieldDef]) -> list[str]:
    """Share text across a field and its ``wrap_to`` fields.

    Split on a space where possible, because a bank clerk reads words. Split
    inside a word only when one word is longer than the box.
    """
    parts: list[str] = []
    rest = text
    for index, fld in enumerate(fields):
        if not rest:
            parts.append("")
            continue
        last = index == len(fields) - 1
        room = capacity(fld)
        if isinstance(fld.placement, LinePlacement):
            # The real width decides: 10 pt Courier is 6 pt a letter, 33 letters on 200 pt.
            fit = _chars_that_fit(rest, fld)
            room = fit if room is None else min(room, fit)
        elif room is None:
            room = _chars_that_fit(rest, fld)
        if last or len(rest) <= room:
            parts.append(rest[:room])
            rest = rest[room:]
            continue
        cut = rest.rfind(" ", 0, room + 1)
        if cut <= 0:
            cut = room
        parts.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    return parts


def _chars_that_fit(text: str, field: FieldDef) -> int:
    """How many characters fit a line box, by real font width."""
    placement = field.placement
    if not isinstance(placement, LinePlacement):
        return len(text)
    for cut in range(len(text), 0, -1):
        if text_width(text[:cut], field) <= placement.width:
            return cut
    return 0


# ---------------------------------------------------------------------------
# 4. Draw
# ---------------------------------------------------------------------------


def _baseline(bottom: float, height: float, size: float) -> float:
    """Centre capitals inside a box of this height."""
    return bottom + (height - size * _CAP_RATIO) / 2.0


def _draw_comb(c: canvas.Canvas, field: FieldDef, text: str, at: tuple[float, float]) -> None:
    """One character in each cell. This is what a hand-filled form looks like."""
    placement = field.placement
    assert isinstance(placement, CombPlacement)
    x, y = at
    baseline = _baseline(y, placement.height, field.render.size)
    c.setFont(font_name(field), field.render.size)
    for index, ch in enumerate(text[: placement.cells]):
        centre = x + (index + 0.5) * placement.cell_width
        c.drawCentredString(centre, baseline, ch)


def _draw_line(c: canvas.Canvas, field: FieldDef, text: str, at: tuple[float, float]) -> None:
    placement = field.placement
    assert isinstance(placement, LinePlacement)
    x, y = at
    baseline = _baseline(y, placement.height, field.render.size)
    c.setFont(font_name(field), field.render.size)
    align = field.render.align
    if align == "center":
        c.drawCentredString(x + placement.width / 2.0, baseline, text)
    elif align == "right":
        c.drawRightString(x + placement.width, baseline, text)
    else:
        c.drawString(x, baseline, text)


def _draw_checkbox(
    c: canvas.Canvas,
    field: FieldDef,
    code: str,
    anchors: Mapping[tuple[int, str, int], tuple[float, float, float, float]],
    have_plumber: bool,
) -> FillIssue | None:
    """Mark one box of the group. Leave every other box empty."""
    placement = field.placement
    assert isinstance(placement, CheckboxGroupPlacement)
    option = placement.options.get(code)
    if option is None:
        return FillIssue(field.id, "unknown_option", f"{code!r} has no tick box")
    at, issue = _origin(option, field.id, field.page, anchors, have_plumber)
    if issue or at is None:
        return issue
    mark = field.render.mark or "X"
    size = min(option.size * 0.85, field.render.size)
    c.setFont(fonts.SANS_BOLD, size)
    c.drawCentredString(
        at[0] + option.size / 2.0,
        _baseline(at[1], option.size, size),
        mark,
    )
    return None


# ---------------------------------------------------------------------------
# 5. The public entry point
# ---------------------------------------------------------------------------


def fill(
    pack: FormPack,
    values: Mapping[str, FieldValue],
    *,
    language: Language = Language.EN,
    pdf_bytes: bytes | None = None,
) -> FillResult:
    """Draw the values on the pack PDF and return the merged file.

    ``values`` holds canonical values, keyed by field id. A field that is absent
    from ``values`` stays empty. ``pdf_bytes`` overrides the bundled file, for
    the live-fetch path.
    """
    fonts.ensure_fonts()
    source = pdf_bytes if pdf_bytes is not None else pack.read_pdf()
    reader = PdfReader(io.BytesIO(source))

    try:
        import pdfplumber  # noqa: F401

        have_plumber = True
    except ImportError:
        have_plumber = False

    needs_anchor = any(
        isinstance(f.placement, Positioned) and f.placement.anchor is not None
        for f in pack.fieldmap.fields
    ) or any(
        isinstance(f.placement, CheckboxGroupPlacement)
        and any(o.anchor is not None for o in f.placement.options.values())
        for f in pack.fieldmap.fields
    )
    anchors = _anchor_index(source) if (needs_anchor and have_plumber) else {}

    result = FillResult(pdf=b"")
    by_page: dict[int, list[FieldDef]] = {}
    for fld in pack.fieldmap.fields:
        if fld.render.leave_blank:
            result.blank_by_design.append(fld.id)
            continue
        by_page.setdefault(fld.page, []).append(fld)

    overlay = io.BytesIO()
    c = canvas.Canvas(overlay)
    for page_no, page in enumerate(reader.pages, start=1):
        width = float(page.mediabox.width)
        height = float(page.mediabox.height)
        c.setPageSize((width, height))
        c.setFillColorRGB(0, 0, 0)  # black ink, like a pen
        for fld in by_page.get(page_no, []):
            issue = _draw_field(c, fld, values, anchors, have_plumber, language, result)
            if issue:
                result.issues.append(issue)
        c.showPage()
    c.save()

    overlay.seek(0)
    stamp = PdfReader(overlay)
    # Clone into the writer first. pypdf 7 removed merging onto a page that no
    # writer owns, and this form works on pypdf 5 as well.
    writer = PdfWriter(clone_from=io.BytesIO(source))
    for index, page in enumerate(writer.pages):
        if index < len(stamp.pages):
            page.merge_page(stamp.pages[index], over=True)
    out = io.BytesIO()
    writer.write(out)
    result.pdf = out.getvalue()
    log.info(
        "Filled %s: %d value(s), %d blank by design, %d issue(s).",
        pack.form_id,
        len(result.filled),
        len(result.blank_by_design),
        len(result.issues),
    )
    return result


def _draw_field(
    c: canvas.Canvas,
    field: FieldDef,
    values: Mapping[str, FieldValue],
    anchors: Mapping[tuple[int, str, int], tuple[float, float, float, float]],
    have_plumber: bool,
    language: Language,
    result: FillResult,
) -> FillIssue | None:
    """Draw one field. Return an issue, or ``None`` on success."""
    placement = field.placement

    if isinstance(placement, AcroFormPlacement):
        return FillIssue(
            field.id,
            "acroform_unsupported",
            "this build draws an overlay; convert the field map to comb or line",
        )

    raw = values.get(field.id)
    if raw is None or raw == "":
        return None

    if isinstance(placement, CheckboxGroupPlacement):
        issue = _draw_checkbox(c, field, str(raw), anchors, have_plumber)
        if issue is None:
            result.filled.append(field.id)
        return issue

    if isinstance(placement, RegionPlacement):
        # A region with no leave_blank is an area for free text.
        pass

    text, issue = format_value(field, raw, language)
    if issue:
        return issue
    if not text:
        return None
    if not fonts.can_draw(text):
        return FillIssue(
            field.id,
            "unprintable",
            "this server has no font for that script; the value needs Latin capitals",
        )

    at, issue = _origin(placement, field.id, field.page, anchors, have_plumber)
    if issue or at is None:
        return issue

    room = capacity(field)
    # Callers share long values across continuation lines first (apply_wrap), so a
    # value that still does not fit is refused, never drawn off the page.
    if room is not None and len(text) > room:
        return FillIssue(
            field.id,
            "overflow",
            f"{len(text)} characters do not fit {room}; shorten it or add wrap_to",
        )
    if isinstance(placement, LinePlacement) and text_width(text, field) > placement.width:
        return FillIssue(
            field.id,
            "overflow",
            f"the text is {text_width(text, field):.0f}pt wide and the box is "
            f"{placement.width:.0f}pt",
        )

    if isinstance(placement, CombPlacement):
        _draw_comb(c, field, text, at)
    elif isinstance(placement, LinePlacement):
        _draw_line(c, field, text, at)
    elif isinstance(placement, RegionPlacement):
        c.setFont(font_name(field), field.render.size)
        c.drawString(at[0], _baseline(at[1], placement.h, field.render.size), text)
    result.filled.append(field.id)
    return None


def wrap_chain(pack: FormPack, field: FieldDef) -> list[FieldDef]:
    """The field and its ``wrap_to`` fields, in order. Unknown names are skipped."""
    chain = [field]
    for ref in field.render.wrap_to:
        nxt = pack.fieldmap.get(ref)
        if nxt is not None:
            chain.append(nxt)
    return chain


def chain_overflows(pack: FormPack, field: FieldDef, text: str) -> bool:
    """True when the text does not fit the field and its continuation lines together.

    _split_for_boxes cuts the last part to the room it has, so a text that is
    too long would lose its end without a word. This check finds that case.
    """
    chain = wrap_chain(pack, field)
    parts = _split_for_boxes(text, chain)
    placed = "".join(parts).replace(" ", "")
    if placed != text.replace(" ", ""):
        return True
    return any(
        isinstance(f.placement, LinePlacement) and part and text_width(part, f) > f.placement.width
        for f, part in zip(chain, parts)
    )


def chain_capacity(pack: FormPack, field: FieldDef) -> int:
    """About how many letters the field and its continuation lines hold, for the agent to say."""
    total = 0
    for f in wrap_chain(pack, field):
        room = capacity(f)
        if isinstance(f.placement, LinePlacement):
            fit = _chars_that_fit("M" * 400, f)
            room = fit if room is None else min(room, fit)
        total += room or 0
    return total


_ONES = ["", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN", "ELEVEN", "TWELVE",
         "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN", "SEVENTEEN", "EIGHTEEN", "NINETEEN"]
_TENS = ["", "", "TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY"]


def _below_hundred(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def rupees_in_words(amount: int) -> str:
    """150000 -> 'RUPEES ONE LAKH FIFTY THOUSAND ONLY': the Indian system (lakh, crore),
    as banks write it on cheques and slips."""
    if amount <= 0:
        return "RUPEES ZERO ONLY"
    parts = []
    for size, name in ((10**7, "CRORE"), (10**5, "LAKH"), (10**3, "THOUSAND"), (100, "HUNDRED")):
        count, amount = divmod(amount, size)
        if count:
            parts.append(f"{rupees_in_words(count)[7:-5] if count >= 100 else _below_hundred(count)} {name}")
    if amount:
        parts.append(_below_hundred(amount))
    return "RUPEES " + " ".join(parts) + " ONLY"


def apply_derived(pack: FormPack, values: Mapping[str, FieldValue]) -> dict[str, FieldValue]:
    """Boxes that repeat another answer: render.format "copy_of:<field>" prints it again
    ("copy_of:dob|DD" prints only the day of a date), "words_of:<field>" prints an amount
    in words. Asked once, printed everywhere, always the same: the two copies of a slip
    can never disagree."""
    out = dict(values)
    for fld in pack.fieldmap.fields:
        layout = fld.render.format or ""
        kind, _, source = layout.partition(":")
        source = source.partition("|")[0]
        if kind not in ("copy_of", "words_of") or out.get(source) in (None, ""):
            continue
        raw = out[source]
        if kind == "copy_of":
            out[fld.id] = raw
        elif isinstance(raw, int) and not isinstance(raw, bool):
            out[fld.id] = rupees_in_words(raw)
    return out


def apply_wrap(pack: FormPack, values: Mapping[str, FieldValue], language: Language = Language.EN) -> dict[str, FieldValue]:
    """Share each long value across its field and ``wrap_to`` fields, for preflight and fill.

    Only when the whole text fits: if it does not, the value stays as it is,
    so preflight blocks it with "overflow" instead of a cut-off address.
    """
    out = dict(values)
    for fld in pack.fieldmap.fields:
        raw = out.get(fld.id)
        if not fld.render.wrap_to or raw in (None, ""):
            continue
        text, issue = format_value(fld, raw, language)
        if issue or not text or chain_overflows(pack, fld, text):
            continue
        for other in wrap_chain(pack, fld)[1:]:
            out.pop(other.id, None)
        out.update(plan_wrap(pack, fld, text))
    return out


def plan_wrap(
    pack: FormPack, field: FieldDef, text: str
) -> dict[str, str]:
    """Share a long value across a field and its ``wrap_to`` fields.

    The caller writes the result into the value map before it calls ``fill``.
    """
    chain = [field]
    for ref in field.render.wrap_to:
        nxt = pack.fieldmap.get(ref)
        if nxt is not None:
            chain.append(nxt)
    parts = _split_for_boxes(text, chain)
    return {fld.id: part for fld, part in zip(chain, parts) if part}
