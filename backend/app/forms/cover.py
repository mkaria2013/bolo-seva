"""The Bolo Seva cover sheet..

This page is ours, not the bank's. It goes in front of the filled form, and it
is clearly separate from it. docs/design-rules.md says what it holds:

* every value we printed, so the user can check what the agent heard;
* where to sign, because we leave each signature box empty on purpose;
* what the account costs, with the date each figure was published;
* the documents to carry to the branch.

The user walks into the branch knowing what they agreed to. That is the most
useful piece of paper in the packet.

The bank's own pages are never changed. We only add a page in front.
"""

from __future__ import annotations

import datetime as dt

from app.clock import IST, today as india_today
import io
import logging
from dataclasses import dataclass, field as dataclass_field
from typing import Mapping, Sequence

from reportlab.lib.colors import Color, black
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.forms import fonts
from app.forms.models import FieldValue, Language
from app.forms.pack import FormPack
from app.forms.preflight import Report

log = logging.getLogger("app.forms.cover")

MARGIN = 42.0
LINE = 13.0
GREY = Color(0.42, 0.42, 0.42)
RULE = Color(0.80, 0.80, 0.80)
WARN = Color(0.62, 0.35, 0.02)

# The field types whose value we must not print in full on this sheet.
_MASK_TYPES = {"aadhaar", "pan"}



def _shaped(c: canvas.Canvas, text: str) -> str:
    """Gujarati and Devanagari need shaping: a vowel sign drawn before its consonant
    ("િ" in "તિથિ"), conjuncts through a virama. ReportLab's drawString(shaping=True)
    shapes only when its rlbidi add-on is installed, so shape here with its own
    shapeStr (uharfbuzz). Without uharfbuzz, or for a built-in font, the text is
    returned as it is and draws as before."""
    if fonts.script_of(text) == "latin":
        return text
    try:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import shapeStr

        if getattr(pdfmetrics.getFont(c._fontname), "shapable", False):
            return shapeStr(text, c._fontname, c._fontsize)
    except Exception:  # shaping is an improvement; never a reason to fail the PDF
        log.info("Shaping skipped for one line.")
    return text


@dataclass

class CoverData:
    """Everything the cover sheet shows. The caller assembles it."""

    form_title: str
    bank_name: str
    service_label: str
    rows: list[tuple[str, str]] = dataclass_field(default_factory=list)
    signature_places: list[str] = dataclass_field(default_factory=list)
    documents: list[str] = dataclass_field(default_factory=list)
    product_facts: list[str] = dataclass_field(default_factory=list)
    warnings: list[str] = dataclass_field(default_factory=list)
    form_origin: str = "bundled"
    source_url: str | None = None
    downloaded_at: str | None = None
    unverified_fields: int = 0
    # Set for an uploaded form: the caution in the languages to print, English first.
    auto_mapped_lines: list[str] = dataclass_field(default_factory=list)


# An uploaded form was mapped by the scanner alone. Said in the user's language
# as well, because this is the line that tells them to read the paper.
AUTO_MAPPED_TEXT = {
    "en": "Auto-mapped form — check every box before you submit.",
    "gu": "આ ફોર્મ આપમેળે મેપ થયું છે — જમા કરતાં પહેલાં દરેક ખાનું તપાસો.",
    "hi": "यह फॉर्म अपने-आप मैप हुआ है — जमा करने से पहले हर खाना जाँचें।",
    "mr": "हा फॉर्म आपोआप मॅप झाला आहे — बँकेत देण्याआधी प्रत्येक रकाना तपासा.",
}


class _Sheet:
    """A tiny layout helper. It tracks the cursor and starts a new page."""

    def __init__(self, c: canvas.Canvas, width: float, height: float) -> None:
        self.c = c
        self.width = width
        self.height = height
        self.y = height - MARGIN

    def space(self, amount: float) -> None:
        self.y -= amount
        if self.y < MARGIN + 40:
            self.c.showPage()
            self.y = self.height - MARGIN

    def text(
        self,
        value: str,
        *,
        size: float = 9.0,
        bold: bool = False,
        colour: Color = black,
        x: float | None = None,
        gap: float = LINE,
    ) -> None:
        """Draw one line. Skip a script this server has no font for."""
        if not fonts.can_draw(value):
            return
        self.c.setFont(fonts.font_for(value, bold=bold), size)
        self.c.setFillColor(colour)
        self.c.drawString(x if x is not None else MARGIN, self.y, _shaped(self.c, value))
        self.space(gap)

    def pair(self, label: str, value: str, *, size: float = 9.0) -> None:
        """A label on the left and a value on the right of the same line."""
        mid = MARGIN + 170
        if fonts.can_draw(label):
            self.c.setFont(fonts.font_for(label), size)
            self.c.setFillColor(GREY)
            self.c.drawString(MARGIN, self.y, _shaped(self.c, label))
        # Pick a font that can draw the value. Courier has no Gujarati glyph,
        # and a glyph a font does not have prints as a black box.
        self.c.setFont(fonts.font_for(value, mono=True), size)
        self.c.setFillColor(black)
        shown = value if fonts.can_draw(value) else "—"
        self.c.drawString(mid, self.y, _shaped(self.c, shown))
        self.space(LINE)

    def rule(self) -> None:
        self.c.setStrokeColor(RULE)
        self.c.setLineWidth(0.5)
        self.c.line(MARGIN, self.y + 4, self.width - MARGIN, self.y + 4)
        self.space(10)

    def heading(self, value: str) -> None:
        self.space(6)
        self.text(value, size=10.5, bold=True)
        self.rule()


def build(data: CoverData, *, today: dt.date | None = None) -> bytes:
    """Draw the cover sheet and return a one-page PDF."""
    support = fonts.ensure_fonts()
    day = today or india_today()
    width, height = A4
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle("Bolo Seva pre-fill summary")
    sheet = _Sheet(c, width, height)

    # --- masthead -----------------------------------------------------------
    sheet.text("BOLO SEVA — PRE-FILL SUMMARY", size=15, bold=True, gap=16)
    sheet.text(
        "This sheet is not a bank document. Check every value before you sign.",
        size=9.5,
        bold=True,
        colour=WARN,
        gap=15,
    )
    for line in data.auto_mapped_lines:
        sheet.text(line, size=9.5, bold=True, colour=WARN, gap=15)
    sheet.pair("Form", data.form_title)
    sheet.pair("Bank", data.bank_name)
    sheet.pair("For", data.service_label)
    sheet.pair("Prepared on", day.strftime("%d %B %Y"))
    sheet.pair(
        "Form copy",
        "the file you uploaded"
        if data.auto_mapped_lines
        else "fetched live from the bank"
        if data.form_origin == "live"
        else "bundled copy",
    )
    if data.source_url:
        sheet.pair("Source", data.source_url[:70])
    if data.downloaded_at:
        sheet.pair("Downloaded", data.downloaded_at)
    sheet.space(6)

    # --- what we printed ----------------------------------------------------
    sheet.heading("What we printed on the form")
    for label, value in data.rows:
        sheet.pair(label, value)
    if not data.rows:
        sheet.text("Nothing yet.", colour=GREY)

    # --- where to sign ------------------------------------------------------
    if data.signature_places:
        sheet.heading("You must sign here — we left these boxes empty")
        for place in data.signature_places:
            sheet.text(f"•  {place}", gap=LINE)
        sheet.text(
            "A signature, a thumb impression and a photo are always yours to add.",
            size=8.5,
            colour=GREY,
        )

    # --- what the account costs --------------------------------------------
    if data.product_facts:
        sheet.heading("What you are opening")
        for line in data.product_facts:
            sheet.text(f"•  {line}", gap=LINE)
        sheet.text(
            "These terms carry the date they were published. The bank may have "
            "changed them. Confirm at the branch.",
            size=8.5,
            colour=GREY,
        )

    # --- documents ----------------------------------------------------------
    if data.documents:
        sheet.heading("Carry these documents to the branch")
        sheet.text("This is the usual list. The branch may ask for more.", size=8, colour=GREY, gap=11)
        for doc in data.documents:
            sheet.text(f"•  {doc}", gap=LINE)

    # --- cautions -----------------------------------------------------------
    # The masthead already carries the auto-mapped caution; once is enough.
    notes = [n for n in data.warnings if n not in data.auto_mapped_lines]
    # Preflight already says this for the boxes printed; one caution is enough.
    if data.unverified_fields and not any("branch copy" in n for n in notes):
        notes.append(
            f"{data.unverified_fields} field position(s) are not yet checked against a "
            f"branch copy of this form. Read the printed form before you sign it."
        )
    if support.note:
        notes.append(support.note)
    if notes:
        sheet.heading("Please read")
        for note in notes:
            sheet.text(f"!  {note}", colour=WARN, gap=LINE)

    # --- footer -------------------------------------------------------------
    sheet.space(8)
    sheet.rule()
    sheet.text(
        "Bolo Seva is not affiliated with any bank. We filled this form from your "
        "spoken answers.",
        size=8,
        colour=GREY,
        gap=10,
    )
    sheet.text(
        "You submit it yourself at the branch, with your own signature and KYC. "
        "We never log in, never use an OTP and never submit on your behalf.",
        size=8,
        colour=GREY,
        gap=10,
    )
    c.showPage()
    c.save()
    return buffer.getvalue()


def consent_receipt(
    session_id: str,
    consent_at: dt.datetime | None,
    answers: int,
    keep_hours: float,
) -> list[str]:
    """The lines of the consent receipt on the summary sheet.

    A person who agreed by voice has nothing to show for it. The receipt puts
    on paper what they agreed to, what was taken, how long it is kept and how
    it is deleted sooner. It says "designed in line with" the law, because
    nobody has certified it.
    """
    import hashlib

    lines: list[str] = []
    if consent_at is not None:
        local = consent_at.astimezone(IST)
        lines.append(
            f"You agreed by voice on {local:%d %B %Y} at {local:%H:%M} IST that Bolo Seva may use your answers."
        )
    lines += [
        "Used for one thing only: to fill this form. Nothing was sent to the bank or to anyone else.",
        f"What we took: your {answers} answer(s), listed on the first page. No recording of your voice is kept.",
        f"How long we keep it: at most {keep_hours:g} hours after your last answer. Then it is deleted.",
        "Sooner: it is deleted when the helper starts the next customer. You may ask for that now.",
    ]
    stamp = consent_at.isoformat() if consent_at else ""
    receipt = hashlib.sha256(f"{session_id}|{stamp}".encode()).hexdigest()[:10].upper()
    lines.append(f"Receipt no. {receipt}. Designed in line with India's DPDP Act 2023; not a certification.")
    return lines


@dataclass
class VerifySheet:
    """What the Branch Verify page prints. See app/forms/verify_qr.py."""

    url: str  # The link the QR holds: the verify page with the signed code after "#".
    human_code: str  # Eight characters a clerk can read out.
    generated: str  # When the code was made, as printed text.
    demo_key: bool = False
    hashed_fields: int = 0  # Values too long for the QR; they went in as a hash.
    auto_mapped: bool = False
    # The bank-ready checklist: (status, text) for each line. See preflight.checklist.
    # It sits on this page, not on the summary sheet: a long form fills that
    # sheet, and a second summary page would shift the form's page numbers.
    checks: list[tuple[str, str]] = dataclass_field(default_factory=list)
    # The consent receipt: what was agreed to and how long it is kept.
    consent_lines: list[str] = dataclass_field(default_factory=list)


def build_verify_page(sheet_data: VerifySheet) -> bytes:
    """Draw the Branch Verify page and return a one-page PDF.

    The QR has a page of its own. A dense code printed small does not scan
    from paper, and the summary sheet has no room to print it large.
    """
    from reportlab.graphics import renderPDF
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    fonts.ensure_fonts()
    width, height = A4
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle("Bolo Seva branch verify")
    sheet = _Sheet(c, width, height)
    sheet.text("BOLO SEVA — BRANCH VERIFY", size=15, bold=True, gap=16)
    sheet.text(
        "For bank staff: scan this code to check every box on the form.",
        size=10.5,
        bold=True,
        gap=15,
    )
    sheet.text(
        "The scan shows each value we printed and whether the code is genuine. "
        "A box changed by hand will not match.",
        size=9,
        colour=GREY,
        gap=LINE,
    )
    sheet.text(
        "Aadhaar and PAN appear masked. Nothing is sent to a server; the check runs on your phone.",
        size=9,
        colour=GREY,
        gap=LINE,
    )
    sheet.space(8)

    side = 280.0
    widget = QrCodeWidget(sheet_data.url, barLevel="M")
    left, bottom, right, top = widget.getBounds()
    scale = side / max(right - left, top - bottom)
    drawing = Drawing(side, side, transform=[scale, 0, 0, scale, -left * scale, -bottom * scale])
    drawing.add(widget)
    sheet.y -= side
    renderPDF.draw(drawing, c, (width - side) / 2.0, sheet.y)
    sheet.space(22)

    sheet.pair("Check code", sheet_data.human_code)
    sheet.pair("Generated", sheet_data.generated)
    if sheet_data.demo_key:
        sheet.text(
            "!  Signed with the public demo key. It catches a changed box; "
            "it does not prove who printed this sheet.",
            colour=WARN,
            gap=LINE,
        )
    if sheet_data.auto_mapped:
        sheet.text(f"!  {AUTO_MAPPED_TEXT['en']}", colour=WARN, gap=LINE)
    if sheet_data.hashed_fields:
        sheet.text(
            f"{sheet_data.hashed_fields} long value(s) are in the code as a fingerprint, not as text.",
            colour=GREY,
            gap=LINE,
        )

    # --- what we checked ------------------------------------------------------
    # Plain marks, not tick glyphs: the built-in fonts have no check mark.
    if sheet_data.checks:
        sheet.heading("Checked before printing")
        marks = {"pass": "OK ", "warn": " !  ", "fail": "NO ", "todo": " -  "}
        for status, line in sheet_data.checks:
            sheet.text(
                f"{marks.get(status, ' -  ')} {line}",
                size=8.5,
                colour=WARN if status in ("warn", "fail") else black,
                gap=11,
            )

    # --- the consent receipt ---------------------------------------------------
    if sheet_data.consent_lines:
        sheet.heading("Your consent and your data")
        for line in sheet_data.consent_lines:
            sheet.text(line, size=8, colour=GREY, gap=10)

    sheet.space(6)
    sheet.rule()
    sheet.text(
        "This sheet is not a bank document. Bolo Seva is not affiliated with any bank.",
        size=8,
        colour=GREY,
        gap=10,
    )
    c.showPage()
    c.save()
    return buffer.getvalue()


def collect(
    pack: FormPack,
    values: Mapping[str, FieldValue],
    *,
    language: Language = Language.EN,
    service_label: str = "",
    filled_ids: Sequence[str] = (),
    report: Report | None = None,
    product_facts: Sequence[str] = (),
    form_origin: str = "bundled",
) -> CoverData:
    """Build the cover data from a pack and its values.

    Aadhaar and PAN are masked here. The full value goes on the bank's form,
    because the bank needs it. It does not go on our sheet.
    """
    from app.forms import filler  # imported here to avoid a cycle

    rows: list[tuple[str, str]] = []
    for field_id in filled_ids:
        fld = pack.fieldmap.get(field_id)
        if fld is None:
            continue
        raw = values.get(field_id)
        text, issue = filler.format_value(fld, raw, language)
        if issue or not text:
            continue
        if not fonts.can_draw(text):
            # No font for this script on the server: print the English form ("MALE"), never empty boxes.
            text, issue = filler.format_value(fld, raw, Language.EN)
            if issue or not text or not fonts.can_draw(text):
                continue
        if fld.type is not None and fld.type.value in _MASK_TYPES:
            text = "X" * max(len(text) - 4, 0) + text[-4:]
        # This server may have no font for the session language. Fall back to
        # the English rendering, so the user still reads what we printed.
        if not fonts.can_draw(text):
            english, _ = filler.format_value(fld, raw, Language.EN)
            text = english or text
        label = getattr(fld.label, language.value.split("-")[0], None) or fld.label.en
        if not fonts.can_draw(label):
            label = fld.label.en
        # A date reads as a date here (the form's comb wants DDMMYYYY, a person reads 17/04/1991).
        if fld.type is not None and fld.type.value == "date" and isinstance(raw, str):
            try:
                text = dt.date.fromisoformat(raw).strftime("%d/%m/%Y")
            except ValueError:
                pass
        # A name in sections is padded with spaces for its cells; the summary reads it plainly.
        rows.append((label, " ".join(text.split())))

    signature_places = []
    for fld in pack.fieldmap.fields:
        if not fld.render.leave_blank:
            continue
        signature_places.append(f"Page {fld.page} — {fld.label.en}")

    warnings = [f.message for f in (report.warnings if report else [])]
    unverified = sum(
        1 for fld in pack.fieldmap.fields if not fld.verified and fld.id in set(filled_ids)
    )

    auto_lines: list[str] = []
    if pack.auto_mapped:
        own = AUTO_MAPPED_TEXT.get(language.value.split("-")[0])
        auto_lines = [AUTO_MAPPED_TEXT["en"]] + ([own] if own and own != AUTO_MAPPED_TEXT["en"] else [])

    return CoverData(
        auto_mapped_lines=auto_lines,
        form_title=pack.source.title.en,
        bank_name=pack.source.bank.name.en,
        service_label=service_label or "—",
        rows=rows,
        signature_places=signature_places,
        documents=[],
        product_facts=list(product_facts),
        warnings=warnings,
        form_origin=form_origin,
        source_url=str(pack.source.pdf_url) if pack.source.pdf_url else None,
        downloaded_at=str(pack.source.downloaded_at) if pack.source.downloaded_at else None,
        unverified_fields=unverified,
    )
