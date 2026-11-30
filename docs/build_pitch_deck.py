"""Build the pitch deck: docs/pitch-deck.pdf and docs/pitch-deck.md.

The judges read words, so every page still carries its argument as text. But a
page of bullets sells nothing, so the deck is built from drawn parts: a flow
diagram of the product, the character-cell boxes of a real bank form, big
numbers, and a fallback stack. Everything is drawn with ReportLab primitives.
There are no image assets.

Run from the repository root:

    python docs/build_pitch_deck.py
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
PDF_OUT = HERE / "pitch-deck.pdf"
MD_OUT = HERE / "pitch-deck.md"

PAGE = landscape(A4)
W, H = PAGE
M = 56.0

INK = HexColor("#15151A")
INK_SOFT = HexColor("#3A3A45")
MUTED = HexColor("#6E6E7C")
FAINT = HexColor("#A9A9B6")
ACCENT = HexColor("#E2571E")
ACCENT_SOFT = HexColor("#FBE4D8")
GLOW = HexColor("#F49A6E")
TEAL = HexColor("#0F766E")
TEAL_SOFT = HexColor("#D7EFEC")
CREAM = HexColor("#FDF8F3")
LINE = HexColor("#E2DED8")
PAPER = HexColor("#FFFFFF")
PANEL_DARK = HexColor("#232330")

SANS, BOLD = "Helvetica", "Helvetica-Bold"
GUJ = "Lohit-Gujarati"
_guj = False


def register_fonts() -> None:
    global _guj
    p = HERE / "fonts" / "Lohit-Gujarati.ttf"
    if p.is_file():
        try:
            pdfmetrics.registerFont(TTFont(GUJ, str(p)))
            _guj = True
        except Exception:
            _guj = False


def gujarati(text: str) -> bool:
    return any(0x0A80 <= ord(ch) <= 0x0AFF for ch in text)


def face(text: str, bold: bool = False) -> str:
    if gujarati(text):
        return GUJ if _guj else SANS
    return BOLD if bold else SANS


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    out, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(trial, font, size) <= width:
            line = trial
        else:
            if line:
                out.append(line)
            line = word
    if line:
        out.append(line)
    return out


# ---------------------------------------------------------------- primitives


def para(
    c: canvas.Canvas,
    text: str,
    x: float,
    y: float,
    size: float,
    colour: Color,
    width: float,
    *,
    bold: bool = False,
    leading: float | None = None,
) -> float:
    font = face(text, bold)
    leading = leading or size * 1.45
    c.setFillColor(colour)
    for line in wrap(text, font, size, width):
        c.setFont(font, size)
        c.drawString(x, y, line)
        y -= leading
    return y


def header(c: canvas.Canvas, kicker: str, title: str) -> float:
    c.setFillColor(ACCENT)
    c.rect(0, H - 5, W, 5, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 10.2)
    c.drawString(M, H - 72, kicker.upper())
    y = para(c, title, M, H - 104, 30, INK, W - 2 * M - 40, bold=True, leading=37)
    return y - 16


def footer(c: canvas.Canvas, number: int, *, light: bool = False) -> None:
    c.setFillColor(HexColor("#7A7A88") if light else FAINT)
    c.setFont(SANS, 8.8)
    c.drawString(M, 28, "Bolo Seva  ·  you speak, we fill the bank's form")
    c.drawRightString(W - M, 28, str(number))


def comb_row(
    c: canvas.Canvas,
    x: float,
    y: float,
    cells: int,
    text: str = "",
    *,
    cw: float = 20.0,
    ch: float = 26.0,
    ink: Color = INK,
    box: Color = LINE,
) -> None:
    """A row of character cells, the way a real bank form prints them."""
    c.setStrokeColor(box)
    c.setLineWidth(0.9)
    for i in range(cells):
        c.rect(x + i * cw, y, cw, ch, stroke=1, fill=0)
    c.setFillColor(ink)
    c.setFont("Courier-Bold", ch * 0.5)
    for i, char in enumerate(text[:cells]):
        if char != " ":
            c.drawCentredString(x + i * cw + cw / 2, y + ch * 0.31, char)


def chip(c: canvas.Canvas, x: float, y: float, text: str, fill: Color, ink: Color) -> float:
    w = pdfmetrics.stringWidth(text, BOLD, 9.6) + 18
    c.setFillColor(fill)
    c.roundRect(x, y, w, 20, 10, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont(BOLD, 9.6)
    c.drawString(x + 9, y + 6.4, text)
    return x + w + 8


def arrow(c: canvas.Canvas, x1: float, y: float, x2: float, colour: Color = ACCENT) -> None:
    c.setStrokeColor(colour)
    c.setFillColor(colour)
    c.setLineWidth(1.6)
    c.line(x1, y, x2 - 6, y)
    path = c.beginPath()
    path.moveTo(x2, y)
    path.lineTo(x2 - 8, y + 4.2)
    path.lineTo(x2 - 8, y - 4.2)
    path.close()
    c.drawPath(path, stroke=0, fill=1)


def band(c: canvas.Canvas, y: float, h: float, tag: str, body: str, *, dark: bool = True) -> None:
    c.setFillColor(INK if dark else TEAL_SOFT)
    c.roundRect(M, y, W - 2 * M, h, 9, stroke=0, fill=1)
    c.setFillColor(GLOW if dark else TEAL)
    c.setFont(BOLD, 10.6)
    c.drawString(M + 22, y + h - 22, tag)
    para(
        c,
        body,
        M + 22,
        y + h - 44,
        12.2,
        white if dark else INK_SOFT,
        W - 2 * M - 44,
        leading=16.4,
    )


# -------------------------------------------------------------------- slides


def cover(c: canvas.Canvas) -> None:
    c.setFillColor(INK)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, H - 9, W, 9, stroke=0, fill=1)

    c.setFillColor(white)
    c.setFont(BOLD, 66)
    c.drawString(M, H - 195, "Bolo Seva")
    if _guj:
        c.setFillColor(GLOW)
        c.setFont(GUJ, 29)
        c.drawString(M + 4, H - 232, "બોલો સેવા")

    c.setFillColor(GLOW)
    c.setFont(BOLD, 25)
    c.drawString(M, H - 280, "You speak. We fill the bank's form.")
    para(
        c,
        "A Gujarati-first voice agent that fills real bank forms and hands back a "
        "print-ready PDF. You sign it. You submit it. We never touch your money.",
        M,
        H - 316,
        14,
        HexColor("#C6C6D2"),
        W / 2 - M + 30,
        leading=20.5,
    )

    x = M
    for label in ("ONE COMMAND", "ZERO API KEYS", "3 REAL BANK FORMS"):
        x = chip(c, x, 124, label, PANEL_DARK, GLOW)
    c.setFillColor(HexColor("#6E6E80"))
    c.setFont(SANS, 10.4)
    c.drawString(M, 96, "github.com/mkaria2013/bolo-seva")

    sx, sy, sw, sh = W - 352, 140, 296, 330
    c.setFillColor(PAPER)
    c.setStrokeColor(HexColor("#3A3A45"))
    c.setLineWidth(1)
    c.roundRect(sx, sy, sw, sh, 6, stroke=1, fill=1)
    c.setFillColor(ACCENT)
    c.rect(sx, sy + sh - 26, sw, 26, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 9.2)
    c.drawString(sx + 12, sy + sh - 18, "ACCOUNT OPENING FORM")

    ry = sy + sh - 76
    for label, text in (("FIRST NAME", "RAMESH"), ("SURNAME", "PATEL"), ("MOBILE", "98765")):
        c.setFillColor(MUTED)
        c.setFont(SANS, 7.2)
        c.drawString(sx + 12, ry + 21, label)
        comb_row(c, sx + 12, ry, 10, text, cw=16.2, ch=17, box=HexColor("#C9C4BD"))
        ry -= 48

    c.setFillColor(MUTED)
    c.setFont(SANS, 7.2)
    c.drawString(sx + 12, ry + 28, "SIGNATURE")
    c.setStrokeColor(ACCENT)
    c.setDash(3, 3)
    c.rect(sx + 12, ry - 8, 152, 30, stroke=1, fill=0)
    c.setDash()
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 8)
    c.drawString(sx + 20, ry + 3, "LEFT BLANK — YOU SIGN")
    c.showPage()


def s_problem(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    header(c, "1 · the problem", "It does not fail at the bank. It fails at the form.")

    y = H - 176
    para(
        c,
        "A Bank of Baroda account opening form runs 20 pages. Labels in English. Names "
        "in character boxes, one letter to a box, block capitals only.",
        M,
        y,
        14.6,
        INK_SOFT,
        W / 2 - M + 20,
        leading=21,
    )

    y -= 76
    c.setFillColor(INK)
    c.setFont(BOLD, 12.4)
    c.drawString(M, y, "What the form asks of someone who cannot read English:")
    y -= 40
    for label in ("FIRST NAME", "SURNAME"):
        c.setFillColor(MUTED)
        c.setFont(SANS, 8)
        c.drawString(M, y + 28, label)
        comb_row(c, M, y, 18, "", cw=19.4, ch=24, box=HexColor("#C9C4BD"))
        y -= 52

    y -= 6
    for text in (
        "They pay an agent 100 to 200 rupees,",
        "or lose a day's wage queueing,",
        "or hand their Aadhaar number to a stranger to write for them.",
    ):
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 12.2)
        c.drawString(M, y, "•")
        c.setFillColor(INK_SOFT)
        c.setFont(SANS, 12.2)
        c.drawString(M + 16, y, text)
        y -= 20

    px = W / 2 + 46
    c.setFillColor(ACCENT_SOFT)
    c.roundRect(px, H - 340, W - M - px, 164, 10, stroke=0, fill=1)
    ty = para(
        c, "One wrong box means rejection.", px + 24, H - 212, 20, INK, W - M - px - 48, bold=True, leading=26
    )
    para(
        c,
        "Rejection means another trip, another day, another wage lost.",
        px + 24,
        ty - 8,
        12.4,
        INK_SOFT,
        W - M - px - 48,
        leading=17.5,
    )
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 13)
    c.drawString(px + 24, H - 318, "The bank is not the barrier.")
    c.drawString(px + 24, H - 336, "The paperwork is.")
    footer(c, n)
    c.showPage()


def s_frozen(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(INK)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, H - 5, W, 5, stroke=0, fill=1)

    c.setFillColor(ACCENT)
    c.setFont(BOLD, 10.2)
    c.drawString(M, H - 72, "2 · IT IS BIGGER THAN OPENING AN ACCOUNT")
    c.setFillColor(white)
    c.setFont(BOLD, 33)
    c.drawString(M, H - 114, "People are locked out of their own money")
    c.drawString(M, H - 152, "by a form they could not fill.")

    c.setFillColor(ACCENT)
    c.setFont(BOLD, 100)
    c.drawString(M, H - 272, "60%")
    c.setFillColor(white)
    c.setFont(BOLD, 13.6)
    c.drawString(M + 4, H - 298, "of 244 surveyed households in Jharkhand")
    para(
        c,
        "had at least one frozen bank account. A second survey in Latehar found nearly "
        "40% of 72 households.",
        M + 4,
        H - 320,
        11.4,
        HexColor("#A9A9B8"),
        320,
        leading=15.6,
    )

    bx = W / 2 + 10
    c.setFillColor(PANEL_DARK)
    c.roundRect(bx, H - 380, W - M - bx, 196, 10, stroke=0, fill=1)
    c.setStrokeColor(ACCENT)
    c.setLineWidth(3)
    c.line(bx + 2, H - 374, bx + 2, H - 190)
    ty = para(
        c,
        "The RBI has told banks to urgently reduce inoperative and frozen accounts, and "
        "to report the numbers every quarter.",
        bx + 22,
        H - 212,
        14.2,
        white,
        W - M - bx - 44,
        bold=True,
        leading=19.6,
    )
    para(
        c,
        "It named the cause: a large pendency of KYC updation. The account freezes "
        "because a form was not re-submitted.",
        bx + 22,
        ty - 10,
        11.6,
        HexColor("#B9B9C6"),
        W - M - bx - 44,
        leading=16,
    )

    c.setFillColor(ACCENT)
    c.roundRect(M, 92, W - 2 * M, 66, 9, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 15.2)
    c.drawString(M + 22, 128, "The form behind those frozen accounts is the CKYC declaration.")
    c.setFont(SANS, 11.4)
    c.drawString(
        M + 22,
        108,
        "Bolo Seva already maps it. The RBI has asked banks to run re-KYC camps — a queue of people "
        "with exactly our problem, in one room.",
    )
    footer(c, n, light=True)
    c.showPage()


def s_market(c: canvas.Canvas, n: int) -> None:
    y = header(c, "3 · who it is for", "The people the forms were not written for.")
    cols = (
        ("59.09 cr", "Jan Dhan accounts", "As of 19 August 2026, reported from PIB data."),
        ("45.95 cr", "Rural and semi-urban", "77.8% of all Jan Dhan accounts."),
        ("32.92 cr", "Held by women", "55.7% of all Jan Dhan accounts."),
    )
    cw = (W - 2 * M - 60) / 3
    for i, (value, label, note) in enumerate(cols):
        x = M + i * (cw + 30)
        c.setFillColor(CREAM)
        c.roundRect(x, y - 128, cw, 120, 10, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 42)
        c.drawString(x + 18, y - 62, value)
        c.setFillColor(INK)
        c.setFont(BOLD, 12.2)
        c.drawString(x + 18, y - 82, label)
        para(c, note, x + 18, y - 99, 9.8, MUTED, cw - 36, leading=13)
    y -= 160

    ty = y
    c.setFillColor(INK)
    c.setFont(BOLD, 13)
    c.drawString(M, ty, "Who they are")
    ty -= 22
    for item in (
        "Farmers and daily-wage workers opening or re-verifying an account",
        "Women opening an account for a scheme payment",
        "Elderly pensioners who must prove to a form that they are alive",
        "Parents opening a minor's account for a scholarship",
        "Bank mitras and CSP operators who fill these forms all day, by hand",
    ):
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 11.6)
        c.drawString(M, ty, "•")
        c.setFillColor(INK_SOFT)
        c.setFont(SANS, 11.6)
        c.drawString(M + 15, ty, item)
        ty -= 19

    bx = W / 2 + 30
    c.setFillColor(TEAL_SOFT)
    c.roundRect(bx, y - 122, W - M - bx, 132, 10, stroke=0, fill=1)
    ny = para(c, "Gujarat first", bx + 22, y - 14, 13.2, TEAL, W - M - bx - 44, bold=True)
    para(
        c,
        "Our estimate, still to verify: about 30 lakh households in these groups in "
        "Gujarat, each touching about three bank forms a year. Roughly 90 lakh "
        "form-fills a year, in one state, in one language. Then the Gujarati-speaking "
        "diaspora, then Hindi.",
        bx + 22,
        ny - 6,
        11.4,
        INK_SOFT,
        W - M - bx - 44,
        leading=16,
    )
    footer(c, n)
    c.showPage()


def s_flow(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    y = header(c, "4 · how it works", "Talk. The form fills itself. You sign it.")

    steps = (
        ("1", "You speak", "In Gujarati. Hindi and English work too. Or type, if the room is noisy."),
        ("2", "It fetches the form", "The bank's own official PDF, live or from a hash-verified copy."),
        ("3", "It explains the account", "Interest, minimum balance, what each card costs — each with its date."),
        ("4", "It asks, one box at a time", "Only the boxes your service needs. A minor's account needs 22 of 47."),
        ("5", "It checks every answer", "In code, not by guesswork. Numbers read back digit by digit."),
        ("6", "You say yes. PDF out.", "Read-back first. Then a printable form and a plain-language summary."),
    )
    cw = (W - 2 * M - 5 * 15) / 6
    ch = 142
    top = y - ch - 8
    for i, (num, title, body) in enumerate(steps):
        x = M + i * (cw + 15)
        c.setFillColor(ACCENT_SOFT if i in (0, 5) else PAPER)
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.roundRect(x, top, cw, ch, 9, stroke=1, fill=1)
        c.setFillColor(ACCENT)
        c.circle(x + 19, top + ch - 19, 10.5, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(BOLD, 10.6)
        c.drawCentredString(x + 19, top + ch - 22.4, num)
        ty = para(c, title, x + 13, top + ch - 46, 12.2, INK, cw - 26, bold=True, leading=15)
        para(c, body, x + 13, ty - 4, 9.8, MUTED, cw - 26, leading=13)
        if i < 5:
            arrow(c, x + cw + 2, top + ch / 2, x + cw + 13)

    band(
        c,
        top - 104,
        76,
        "THE RULE THAT MAKES IT TRUSTWORTHY",
        "A deterministic state machine chooses the next question. The language model never does. "
        "A test proves the field order does not change when the model is switched on.",
    )
    footer(c, n)
    c.showPage()


def s_output(c: canvas.Canvas, n: int) -> None:
    y = header(c, "5 · what the user is left holding", "A form a bank clerk accepts.")

    sx, sy, sw, sh = M, 112, W / 2 - M - 20, 300
    c.setFillColor(PAPER)
    c.setStrokeColor(LINE)
    c.setLineWidth(1.1)
    c.roundRect(sx, sy, sw, sh, 7, stroke=1, fill=1)
    c.setFillColor(HexColor("#F3EEE7"))
    c.rect(sx, sy + sh - 30, sw, 30, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont(BOLD, 9.8)
    c.drawString(sx + 14, sy + sh - 20, "BANK OF BARODA · ACCOUNT OPENING FORM")

    ry = sy + sh - 76
    for label, text, cells in (
        ("FIRST NAME", "RAMESHBHAI", 14),
        ("SURNAME", "PATEL", 14),
        ("DATE OF BIRTH", "17041991", 8),
        ("MOBILE", "9876543210", 14),
    ):
        c.setFillColor(MUTED)
        c.setFont(SANS, 7.4)
        c.drawString(sx + 14, ry + 21, label)
        comb_row(c, sx + 14, ry, cells, text, cw=17, ch=17, box=HexColor("#CFC9C1"))
        ry -= 46

    c.setFillColor(MUTED)
    c.setFont(SANS, 7.4)
    c.drawString(sx + 14, ry + 28, "SIGNATURE OF APPLICANT")
    c.setStrokeColor(ACCENT)
    c.setDash(3, 3)
    c.rect(sx + 14, ry - 12, 172, 32, stroke=1, fill=0)
    c.setDash()
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 8.4)
    c.drawString(sx + 24, ry + 2, "ALWAYS LEFT BLANK")

    bx = W / 2 + 20
    ty = y - 4
    for title, body in (
        ("One character to a cell", "The scanner measures the real cell pitch on the page, so the print lands inside the boxes, not across them."),
        ("Only the boxes you need", "The other 25 of the form's 47 stay empty, on purpose, and the app shows you the count."),
        ("A summary sheet on top", "Every value in plain words, where to sign, and what the account costs — each figure with its date."),
        ("Signature and photo never touched", "We print data. The citizen signs the paper. That boundary is the product."),
    ):
        c.setFillColor(ACCENT)
        c.circle(bx + 5, ty + 4, 4, stroke=0, fill=1)
        ny = para(c, title, bx + 20, ty, 12.8, INK, W - M - bx - 20, bold=True)
        ty = para(c, body, bx + 20, ny - 3, 11.2, MUTED, W - M - bx - 20, leading=15.4) - 16
    footer(c, n)
    c.showPage()


def s_built(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    y = header(c, "6 · what is built", "A working prototype, not a mock-up.")

    stats = (
        ("3", "real bank forms", "Account opening, CKYC, NEFT slip. Unmodified, each with its source URL and SHA-256."),
        ("476", "tests passing", "433 on the backend, 43 in the browser."),
        ("Rs 0", "cost per form", "The keyless path needs no vendor at all."),
        ("1", "command to run it", "docker compose up --build, then localhost:8080."),
    )
    cw = (W - 2 * M - 3 * 18) / 4
    for i, (value, label, note) in enumerate(stats):
        x = M + i * (cw + 18)
        c.setFillColor(PAPER)
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.roundRect(x, y - 148, cw, 140, 10, stroke=1, fill=1)
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 42)
        c.drawString(x + 16, y - 60, value)
        c.setFillColor(INK)
        c.setFont(BOLD, 11.4)
        c.drawString(x + 16, y - 80, label)
        para(c, note, x + 16, y - 98, 9.6, MUTED, cw - 32, leading=12.8)

    band(
        c,
        y - 242,
        74,
        "VERIFIED, NOT ASSUMED",
        "From a fresh clone with no .env file: both containers healthy, the app on port 8080, a full "
        "Gujarati conversation to the final yes, and a filled PDF downloaded.",
        dark=False,
    )
    footer(c, n)
    c.showPage()


def s_moat(c: canvas.Canvas, n: int) -> None:
    y = header(c, "7 · why it is hard to copy", "Bank forms are character boxes, not web forms.")

    bars = (
        ("610", "positions the scanner proposed on the 20-page form", 1.0),
        ("14", "curated by hand into a reviewed field map", 0.28),
        ("6", "placement bugs caught only by looking at the printed result", 0.14),
    )
    full = W / 2 - M + 20
    by = y - 16
    for value, label, frac in bars:
        c.setFillColor(ACCENT_SOFT)
        c.roundRect(M, by - 28, full, 32, 6, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.roundRect(M, by - 28, max(full * frac, 54), 32, 6, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(BOLD, 15)
        c.drawString(M + 13, by - 18, value)
        c.setFillColor(INK_SOFT)
        c.setFont(SANS, 11.6)
        c.drawString(M + full + 20, by - 18, label)
        by -= 54

    ty = by - 16
    for title, body in (
        ("Anchored to the label, not to coordinates", "A re-issued PDF shifts everything. Our positions are measured from the label text, so a small change does not silently break the map."),
        ("Adding a bank is a field map, not new code", "The engine, the validators, the language work and the PDF pipeline already exist. The asset is the library of verified maps, and it compounds with every form."),
    ):
        ny = para(c, title, M, ty, 13.2, INK, W - 2 * M, bold=True)
        ty = para(c, body, M, ny - 3, 11.6, MUTED, W - 2 * M - 120, leading=16) - 16
    footer(c, n)
    c.showPage()


def s_depends(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    y = header(c, "8 · what it depends on", "Every dependency has a fallback. The core has none.")

    rows = (
        ("Speech in", "Sarvam", "OpenAI", "Browser speech · no key"),
        ("Speech out", "Sarvam", "OpenAI", "Browser speech · no key"),
        ("Understanding", "OpenAI", "Sarvam", "Rule-based parsers"),
        ("The form itself", "Live from the bank", "Hash-checked copy", "No dependency"),
        ("Product facts", "Dated JSON packs", "—", "No model, no network"),
        ("Filling the PDF", "Local, ReportLab", "—", "No dependency at all"),
    )
    colx = (M, M + 185, M + 335, M + 495)
    c.setFillColor(MUTED)
    for i, head in enumerate(("LAYER", "FIRST CHOICE", "THEN", "IF EVERYTHING FAILS")):
        c.setFont(BOLD, 9.2)
        c.drawString(colx[i], y, head)
    y -= 13
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.line(M, y, W - M, y)
    y -= 27

    for layer, a, b, fallback in rows:
        c.setFillColor(INK)
        c.setFont(BOLD, 12)
        c.drawString(colx[0], y, layer)
        c.setFillColor(MUTED)
        c.setFont(SANS, 12)
        c.drawString(colx[1], y, a)
        c.drawString(colx[2], y, b)
        w = pdfmetrics.stringWidth(fallback, BOLD, 10.8) + 20
        c.setFillColor(TEAL_SOFT)
        c.roundRect(colx[3] - 9, y - 6, w, 22, 11, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.setFont(BOLD, 10.8)
        c.drawString(colx[3], y, fallback)
        y -= 30

    band(
        c,
        y - 72,
        76,
        "IF EVERY AI VENDOR DOUBLED THEIR PRICE TOMORROW",
        "The product still works, and still costs nothing per form. The state machine already knows each "
        "field's type, so rule-based parsing is genuinely enough. Keys buy better speech, not the product.",
    )
    footer(c, n)
    c.showPage()


def s_risks(c: canvas.Canvas, n: int) -> None:
    y = header(c, "9 · the risks we carry", "What we have not proved yet.")
    items = (
        ("Field maps unverified", "No branch has checked our maps against a printed form. Every field is marked unverified and the user is warned on the summary sheet."),
        ("Gujarati speech unproven", "Accents, code-mixing and background noise are untested on our own data. The typed path works regardless, so the demo never depends on speech."),
        ("Some forms are scans", "One 20-page form we were given is image-only: no text, no rules. It needs OCR before it can be mapped. We said so rather than faking it."),
        ("Branch acceptance", "Whether a clerk accepts a printed pre-fill at scale is not yet validated. It is the first thing the pilot measures."),
    )
    cw = (W - 2 * M - 22) / 2
    for i, (title, body) in enumerate(items):
        x = M + (i % 2) * (cw + 22)
        yy = y - (i // 2) * 126
        c.setFillColor(PAPER)
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.roundRect(x, yy - 104, cw, 98, 9, stroke=1, fill=1)
        c.setFillColor(ACCENT)
        c.rect(x, yy - 104, 3.6, 98, stroke=0, fill=1)
        ny = para(c, title, x + 18, yy - 30, 12.8, INK, cw - 36, bold=True)
        para(c, body, x + 18, ny - 4, 10.6, MUTED, cw - 36, leading=14.4)

    c.setFillColor(MUTED)
    c.setFont(SANS, 11.4)
    c.drawString(M, 104, "We would rather name these than be asked about them.")
    footer(c, n)
    c.showPage()


def s_launch(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    y = header(c, "10 · launch plan", "Start with the people who fill these forms for a living.")

    steps = (
        ("FIRST 100", "Bank mitras and CSP operators", "They fill these forms all day and are paid per account. We make them faster, so they are distribution, not competition."),
        ("THEN", "The camps", "Jan Dhan drives, scholarship season, and the re-KYC camps the RBI has asked banks to run."),
        ("THEN", "Email", "The filled PDF lands in an inbox. The operator sends it to the branch, and the applicant keeps a copy they can print anywhere."),
        ("THEN", "Breadth", "One reviewed field map per new form. More banks, more languages, then back to civic forms."),
    )
    cw = (W - 2 * M - 3 * 16) / 4
    top = y - 158
    for i, (tag, title, body) in enumerate(steps):
        x = M + i * (cw + 16)
        c.setFillColor(PAPER)
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.roundRect(x, top, cw, 150, 9, stroke=1, fill=1)
        c.setFillColor(ACCENT if i == 0 else HexColor("#EFE9E2"))
        c.roundRect(x + 14, top + 118, 64, 19, 9.5, stroke=0, fill=1)
        c.setFillColor(white if i == 0 else MUTED)
        c.setFont(BOLD, 8.2)
        c.drawCentredString(x + 46, top + 124, tag)
        ty = para(c, title, x + 14, top + 100, 12.4, INK, cw - 28, bold=True, leading=15)
        para(c, body, x + 14, ty - 4, 9.8, MUTED, cw - 28, leading=13)
        if i < 3:
            arrow(c, x + cw + 1, top + 75, x + cw + 14)

    band(
        c,
        top - 112,
        86,
        "HOW IT PAYS FOR ITSELF",
        "A per-form fee from the operator who already charges for this work, or from the bank, which pays "
        "today in rejected forms, repeat visits and frozen accounts it must reopen. The keyless path costs "
        "us nothing to run, so the unit economics start positive.",
        dark=False,
    )
    footer(c, n)
    c.showPage()


def s_future(c: canvas.Canvas, n: int) -> None:
    y = header(
        c,
        "11 \u00b7 what comes next",
        "The form you cannot read, on the phone you already have.",
    )

    cards = (
        (
            "Fill it over a phone call",
            "No smartphone. No app. No internet. The user dials a number and talks, "
            "and the same agent answers. This is the version that reaches the "
            "person who cannot use an app at all.",
            "ALREADY IN THE REPO",
            "The engine does not care what carries the audio. A WebSocket carries it "
            "today; a telephony line is one more transport in front of the same "
            "state machine.",
        ),
        (
            "Upload any form. We map it.",
            "Point it at a form we have never seen \u2014 another bank, an insurer, a "
            "school. The scanner reads the labels and the character cells and "
            "proposes the field map for review.",
            "ALREADY IN THE REPO",
            "scripts/ingest_form.py did exactly this on a 20-page bank PDF: 610 "
            "positions proposed, curated into a working map. Today we run it. "
            "Tomorrow the user does.",
        ),
    )

    cw = (W - 2 * M - 26) / 2
    top = y - 214
    for i, (title, body, chip_text, proof) in enumerate(cards):
        x = M + i * (cw + 26)
        c.setFillColor(PAPER)
        c.setStrokeColor(LINE)
        c.setLineWidth(1)
        c.roundRect(x, top, cw, 206, 10, stroke=1, fill=1)
        c.setFillColor(ACCENT)
        c.circle(x + 26, top + 176, 13, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(BOLD, 12)
        c.drawCentredString(x + 26, top + 172, str(i + 1))

        ty = para(c, title, x + 50, top + 180, 15.4, INK, cw - 68, bold=True, leading=19)
        ty = para(c, body, x + 50, ty - 6, 11.2, MUTED, cw - 68, leading=15.2)

        cy = top + 20
        c.setFillColor(TEAL_SOFT)
        c.roundRect(x + 16, cy, cw - 32, 70, 8, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.setFont(BOLD, 8.6)
        c.drawString(x + 28, cy + 54, chip_text)
        para(c, proof, x + 28, cy + 41, 9.6, INK_SOFT, cw - 56, leading=12.6)

    band(
        c,
        top - 104,
        92,
        "AND THEN",
        "More banks, one reviewed field map at a time. More languages, because the parsers are per "
        "language and the state machine is not. Status updates by voice. And back to civic forms, the "
        "day those portals publish documents instead of logged-in web flows.",
    )
    footer(c, n)
    c.showPage()


def s_close(c: canvas.Canvas, n: int) -> None:
    c.setFillColor(INK)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, H - 9, W, 9, stroke=0, fill=1)

    c.setFillColor(GLOW)
    c.setFont(BOLD, 10.2)
    c.drawString(M, H - 82, "12 · WHERE WE ARE")

    y = H - 152
    c.setFillColor(white)
    c.setFont(BOLD, 38)
    for i, line in enumerate(
        ("Bolo Seva removes the trip,", "the English, and most of the", "mistakes.")
    ):
        c.drawString(M, y - i * 46, line)
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 38)
    c.drawString(M, y - 160, "The signature")
    c.drawString(M, y - 206, "is still yours.")

    bx = W - 366
    c.setFillColor(PANEL_DARK)
    c.roundRect(bx, 116, 310, 258, 10, stroke=0, fill=1)
    ty = 346
    c.setFillColor(GLOW)
    c.setFont(BOLD, 9.8)
    c.drawString(bx + 22, ty, "WORKS TODAY")
    ty -= 22
    for item in (
        "Gujarati voice and typing",
        "Three real bank forms",
        "Validation in code",
        "Digit-by-digit confirmation",
        "Read-back and a spoken yes",
        "Filled PDF with a summary sheet",
        "One command, no keys",
    ):
        c.setFillColor(TEAL_SOFT)
        c.setFont(BOLD, 10.4)
        c.drawString(bx + 22, ty, "✓")
        c.setFillColor(HexColor("#C6C6D2"))
        c.setFont(SANS, 10.8)
        c.drawString(bx + 38, ty, item)
        ty -= 19
    ty -= 8
    c.setFillColor(GLOW)
    c.setFont(BOLD, 9.8)
    c.drawString(bx + 22, ty, "NEXT")
    para(
        c,
        "Verify the maps at a branch. Pilot with ten bank mitras. Measure time to a "
        "submit-ready form, and the first-time rejection rate.",
        bx + 22,
        ty - 18,
        10.4,
        HexColor("#9A9AA8"),
        268,
        leading=14.2,
    )

    c.setFillColor(HexColor("#6E6E80"))
    c.setFont(SANS, 10.6)
    c.drawString(M, 96, "github.com/mkaria2013/bolo-seva")
    footer(c, n, light=True)
    c.showPage()


MD = """# Bolo Seva

**You speak. We fill the bank's form.**

A Gujarati-first voice agent that fills real bank forms and hands back a
print-ready PDF. You sign it. You submit it. We never touch your money.

_One command · zero API keys · three real bank forms_
_github.com/mkaria2013/bolo-seva_

---

## 1 · The problem — It does not fail at the bank. It fails at the form.

A Bank of Baroda account opening form runs 20 pages. Labels in English. Names in
character boxes, one letter to a box, block capitals only.

- They pay an agent 100 to 200 rupees,
- or lose a day's wage queueing,
- or hand their Aadhaar number to a stranger to write for them.

**One wrong box means rejection.** Rejection means another trip, another day,
another wage lost. The bank is not the barrier. The paperwork is.

---

## 2 · It is bigger than opening an account

**60% of 244 surveyed households in Jharkhand had at least one frozen bank
account.** A second survey in Latehar found nearly 40% of 72 households.

The RBI has told banks to urgently reduce inoperative and frozen accounts, and
to report the numbers every quarter. It named the cause: a large pendency of KYC
updation. The account freezes because a form was not re-submitted.

**The form behind those frozen accounts is the CKYC declaration.** Bolo Seva
already maps it. The RBI has asked banks to run re-KYC camps — a queue of people
with exactly our problem, in one room.

---

## 3 · Who it is for

| Scale | Figure | As of |
|---|---|---|
| Jan Dhan accounts | 59.09 crore | 19 Aug 2026 |
| Rural and semi-urban | 45.95 crore (77.8%) | 19 Aug 2026 |
| Held by women | 32.92 crore (55.7%) | 19 Aug 2026 |

- Farmers and daily-wage workers opening or re-verifying an account
- Women opening an account for a scheme payment
- Elderly pensioners who must prove to a form that they are alive
- Parents opening a minor's account for a scholarship
- Bank mitras and CSP operators who fill these forms all day, by hand

_Gujarat first. Our estimate, still to verify: about 30 lakh households in these
groups in Gujarat, each touching about three bank forms a year — roughly 90 lakh
form-fills a year, in one state, in one language._

---

## 4 · How it works

1. **You speak.** In Gujarati. Hindi and English work too. Or type, if the room is noisy.
2. **It fetches the form.** The bank's own official PDF, live or from a hash-verified copy.
3. **It explains the account.** Interest, minimum balance, what each card costs — each with its date.
4. **It asks, one box at a time.** Only the boxes your service needs. A minor's account needs 22 of 47.
5. **It checks every answer.** In code, not by guesswork. Numbers read back digit by digit.
6. **You say yes. PDF out.** Read-back first. Then a printable form and a plain-language summary.

> **The rule that makes it trustworthy:** a deterministic state machine chooses
> the next question. The language model never does. A test proves the field order
> does not change when the model is switched on.

---

## 5 · What the user is left holding

- **One character to a cell.** The scanner measures the real cell pitch, so print lands inside the boxes.
- **Only the boxes you need.** The other 25 of the form's 47 stay empty, on purpose.
- **A summary sheet on top.** Every value in plain words, where to sign, what it costs, each figure with its date.
- **Signature and photo never touched.** We print data. The citizen signs the paper.

---

## 6 · What is built

| | |
|---|---|
| **3** | real bank forms — account opening, CKYC, NEFT slip, unmodified, each with source URL and SHA-256 |
| **476** | tests passing — 433 backend, 43 browser |
| **Rs 0** | cost per form on the keyless path |
| **1** | command to run it |

_Verified, not assumed: from a fresh clone with no .env, both containers healthy,
the app on port 8080, a full Gujarati conversation to the final yes, and a filled
PDF downloaded._

---

## 7 · Why it is hard to copy

- **610** positions the scanner proposed on the 20-page form
- **14** curated by hand into a reviewed field map
- **6** placement bugs caught only by looking at the printed result

Positions are anchored to the label text, not to raw coordinates, so a re-issued
PDF does not silently break the map. Adding a bank is a field map, not new code —
the asset is the library of verified maps, and it compounds.

---

## 8 · What it depends on

| Layer | First choice | Then | If everything fails |
|---|---|---|---|
| Speech in | Sarvam | OpenAI | Browser speech · no key |
| Speech out | Sarvam | OpenAI | Browser speech · no key |
| Understanding | OpenAI | Sarvam | Rule-based parsers |
| The form itself | Live from the bank | Hash-checked copy | No dependency |
| Product facts | Dated JSON packs | — | No model, no network |
| Filling the PDF | Local, ReportLab | — | No dependency at all |

**If every AI vendor doubled their price tomorrow,** the product still works and
still costs nothing per form. The state machine already knows each field's type,
so rule-based parsing is genuinely enough. Keys buy better speech, not the product.

---

## 9 · The risks we carry

- **Field maps unverified.** No branch has checked our maps against a printed form. Every field is marked unverified and the user is warned.
- **Gujarati speech unproven.** Accents, code-mixing and noise are untested on our own data. The typed path works regardless.
- **Some forms are scans.** One 20-page form we were given is image-only. It needs OCR before it can be mapped. We said so rather than faking it.
- **Branch acceptance.** Whether a clerk accepts a printed pre-fill at scale is the first thing the pilot measures.

---

## 10 · Launch plan

1. **First 100 — bank mitras and CSP operators.** They fill these forms all day and are paid per account. We make them faster, so they are distribution, not competition.
2. **Then the camps.** Jan Dhan drives, scholarship season, and the re-KYC camps the RBI has asked banks to run.
3. **Then email.** The filled PDF lands in an inbox. The operator sends it to the branch, and the applicant keeps a copy they can print anywhere.
4. **Then breadth.** One reviewed field map per new form, more banks, more languages, then back to civic forms.

**How it pays for itself:** a per-form fee from the operator who already charges
for this work, or from the bank, which pays today in rejected forms, repeat
visits and frozen accounts it must reopen. The keyless path costs us nothing to
run, so the unit economics start positive.

---

## 11 · What comes next

**Fill it over a phone call.** No smartphone. No app. No internet. The user
dials a number and talks, and the same agent answers. This is the version that
reaches the person who cannot use an app at all.

_Already in the repo: the engine does not care what carries the audio. A
WebSocket carries it today; a telephony line is one more transport in front of
the same state machine._

**Upload any form. We map it.** Point it at a form we have never seen — another
bank, an insurer, a school. The scanner reads the labels and the character cells
and proposes the field map for review.

_Already in the repo: scripts/ingest_form.py did exactly this on a 20-page bank
PDF — 610 positions proposed, curated into a working map. Today we run it.
Tomorrow the user does._

**And then:** more banks, one reviewed field map at a time. More languages,
because the parsers are per language and the state machine is not. Status
updates by voice. And back to civic forms, the day those portals publish
documents instead of logged-in web flows.

---

## 12 · Where we are

**Bolo Seva removes the trip, the English, and most of the mistakes. The
signature is still yours.**

Works today: Gujarati voice and typing · three real bank forms · validation in
code · digit-by-digit confirmation · read-back and a spoken yes · filled PDF with
a summary sheet · one command, no keys.

Next: verify the maps at a branch, pilot with ten bank mitras, measure time to a
submit-ready form and the first-time rejection rate.
"""


def build() -> None:
    c = canvas.Canvas(str(PDF_OUT), pagesize=PAGE)
    c.setTitle("Bolo Seva - pitch deck")
    c.setAuthor("Bolo Seva")
    c.setSubject("A Gujarati-first voice agent that fills official bank forms")
    cover(c)
    slides = (
        s_problem,
        s_frozen,
        s_market,
        s_flow,
        s_output,
        s_built,
        s_moat,
        s_depends,
        s_risks,
        s_launch,
        s_future,
        s_close,
    )
    for i, fn in enumerate(slides, start=1):
        fn(c, i)
    c.save()
    MD_OUT.write_text(MD, encoding="utf-8")


if __name__ == "__main__":
    register_fonts()
    build()
    print(f"wrote {PDF_OUT.name} ({PDF_OUT.stat().st_size // 1024} kB) and {MD_OUT.name}")
    print("Gujarati font:", "embedded" if _guj else "MISSING")
