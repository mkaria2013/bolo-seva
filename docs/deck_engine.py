"""Drawing engine for the pitch deck.

Layout templates and small drawn parts. The content lives in
build_pitch_deck.py; this file only knows how to put ink on a page.

Everything is drawn with ReportLab primitives. There are no image assets, so
the deck rebuilds from source alone.
"""

from __future__ import annotations

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from pathlib import Path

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
DARK_PANEL = HexColor("#232330")
DIM = HexColor("#C6C6D2")

SANS, BOLD, MONO = "Helvetica", "Helvetica-Bold", "Courier-Bold"
GUJ = "Lohit-Gujarati"
HAS_GUJ = False


def register_fonts(here: Path) -> bool:
    global HAS_GUJ
    p = here / "fonts" / "Lohit-Gujarati.ttf"
    if p.is_file():
        try:
            pdfmetrics.registerFont(TTFont(GUJ, str(p)))
            HAS_GUJ = True
        except Exception:
            HAS_GUJ = False
    return HAS_GUJ


def is_guj(text: str) -> bool:
    return any(0x0A80 <= ord(ch) <= 0x0AFF for ch in text)


def face(text: str, bold: bool = False) -> str:
    if is_guj(text):
        return GUJ if HAS_GUJ else SANS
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


# ------------------------------------------------------------------ chrome


def page_base(c: canvas.Canvas, tone: str) -> None:
    if tone == "dark":
        c.setFillColor(INK)
        c.rect(0, 0, W, H, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.rect(0, H - 7, W, 7, stroke=0, fill=1)
    else:
        if tone == "cream":
            c.setFillColor(CREAM)
            c.rect(0, 0, W, H, stroke=0, fill=1)
        c.setFillColor(ACCENT)
        c.rect(0, H - 5, W, 5, stroke=0, fill=1)


def head(c: canvas.Canvas, kicker: str, title: str, tone: str = "light") -> float:
    page_base(c, tone)
    dark = tone == "dark"
    c.setFillColor(GLOW if dark else ACCENT)
    c.setFont(BOLD, 10.2)
    c.drawString(M, H - 70, kicker.upper())
    y = para(
        c,
        title,
        M,
        H - 104,
        29,
        white if dark else INK,
        W - 2 * M - 30,
        bold=True,
        leading=35,
    )
    return y - 18


def foot(c: canvas.Canvas, n: int, tone: str = "light") -> None:
    c.setFillColor(HexColor("#7A7A88") if tone == "dark" else FAINT)
    c.setFont(SANS, 8.6)
    c.drawString(M, 26, "Bolo Seva  ·  you speak, we fill the bank's form")
    c.drawRightString(W - M, 26, str(n))


# ------------------------------------------------------------------- parts


def comb_row(
    c: canvas.Canvas,
    x: float,
    y: float,
    cells: int,
    text: str = "",
    *,
    cw: float = 18.0,
    ch: float = 22.0,
    ink: Color = INK,
    box: Color = HexColor("#CFC9C1"),
) -> None:
    c.setStrokeColor(box)
    c.setLineWidth(0.9)
    for i in range(cells):
        c.rect(x + i * cw, y, cw, ch, stroke=1, fill=0)
    c.setFillColor(ink)
    c.setFont(MONO, ch * 0.5)
    for i, char in enumerate(text[:cells]):
        if char != " ":
            c.drawCentredString(x + i * cw + cw / 2, y + ch * 0.31, char)


def chip(c: canvas.Canvas, x: float, y: float, text: str, fill: Color, ink: Color) -> float:
    w = pdfmetrics.stringWidth(text, BOLD, 9.4) + 18
    c.setFillColor(fill)
    c.roundRect(x, y, w, 20, 10, stroke=0, fill=1)
    c.setFillColor(ink)
    c.setFont(BOLD, 9.4)
    c.drawString(x + 9, y + 6.4, text)
    return x + w + 8


def arrow(c: canvas.Canvas, x1: float, y: float, x2: float, colour: Color = ACCENT) -> None:
    c.setStrokeColor(colour)
    c.setFillColor(colour)
    c.setLineWidth(1.6)
    c.line(x1, y, x2 - 6, y)
    p = c.beginPath()
    p.moveTo(x2, y)
    p.lineTo(x2 - 8, y + 4.2)
    p.lineTo(x2 - 8, y - 4.2)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


def band(
    c: canvas.Canvas, y: float, tag: str, body: str, *, dark: bool = True, pad: float = 22
) -> float:
    inner = W - 2 * M - 2 * pad
    lines = len(wrap(body, SANS, 12, inner))
    h = 34 + lines * 16.4
    c.setFillColor(INK if dark else TEAL_SOFT)
    c.roundRect(M, y - h, W - 2 * M, h, 9, stroke=0, fill=1)
    c.setFillColor(GLOW if dark else TEAL)
    c.setFont(BOLD, 10.2)
    c.drawString(M + pad, y - 20, tag)
    para(c, body, M + pad, y - 40, 12, white if dark else INK_SOFT, inner, leading=16.4)
    return y - h - 14


def bullets(
    c: canvas.Canvas, items: list[str], x: float, y: float, width: float, size: float = 12.2
) -> float:
    for item in items:
        c.setFillColor(ACCENT)
        c.setFont(BOLD, size)
        c.drawString(x, y, "•")
        y = para(c, item, x + 16, y, size, INK_SOFT, width - 16, leading=size * 1.42) - 7
    return y


def card(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    tint: Color = PAPER,
    edge: Color | None = LINE,
) -> None:
    c.setFillColor(tint)
    if edge is not None:
        c.setStrokeColor(edge)
        c.setLineWidth(1)
        c.roundRect(x, y, w, h, 9, stroke=1, fill=1)
    else:
        c.roundRect(x, y, w, h, 9, stroke=0, fill=1)


def stat_card(
    c: canvas.Canvas, x: float, y: float, w: float, h: float, value: str, label: str, note: str
) -> None:
    card(c, x, y, w, h)
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 40)
    c.drawString(x + 16, y + h - 54, value)
    c.setFillColor(INK)
    c.setFont(BOLD, 11.4)
    c.drawString(x + 16, y + h - 74, label)
    para(c, note, x + 16, y + h - 92, 9.6, MUTED, w - 32, leading=12.8)


def numbered_card(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    n: str,
    title: str,
    body: str,
    *,
    tint: Color = PAPER,
) -> None:
    card(c, x, y, w, h, tint=tint)
    c.setFillColor(ACCENT)
    c.circle(x + 19, y + h - 19, 10.5, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 10.6)
    c.drawCentredString(x + 19, y + h - 22.4, n)
    ty = para(c, title, x + 13, y + h - 46, 12.2, INK, w - 26, bold=True, leading=15)
    para(c, body, x + 13, ty - 4, 9.8, MUTED, w - 26, leading=13)


def bubble(
    c: canvas.Canvas,
    x: float,
    y: float,
    maxw: float,
    text: str,
    *,
    agent: bool = True,
    size: float = 12.4,
) -> float:
    """A chat bubble. Returns the y below it."""
    font = face(text)
    lines = wrap(text, font, size, maxw - 28)
    tw = max(pdfmetrics.stringWidth(ln, font, size) for ln in lines) + 28
    th = len(lines) * (size * 1.45) + 18
    bx = x if agent else x + maxw - tw
    c.setFillColor(HexColor("#EFEAE3") if agent else ACCENT)
    c.roundRect(bx, y - th, tw, th, 9, stroke=0, fill=1)
    ty = y - 20
    c.setFillColor(INK if agent else white)
    for ln in lines:
        c.setFont(font, size)
        c.drawString(bx + 14, ty, ln)
        ty -= size * 1.45
    return y - th - 10


def speaker(c: canvas.Canvas, x: float, y: float, text: str, agent: bool, maxw: float) -> None:
    c.setFillColor(MUTED)
    c.setFont(BOLD, 8)
    if agent:
        c.drawString(x, y, text.upper())
    else:
        c.drawRightString(x + maxw, y, text.upper())


def tick_list(
    c: canvas.Canvas, items: list[str], x: float, y: float, *, colour: Color = INK_SOFT
) -> float:
    for item in items:
        c.setFillColor(TEAL)
        c.setFont(BOLD, 10.8)
        c.drawString(x, y, "✓")
        c.setFillColor(colour)
        c.setFont(face(item), 11.4)
        c.drawString(x + 17, y, item)
        y -= 19
    return y


def cross_list(c: canvas.Canvas, items: list[str], x: float, y: float) -> float:
    for item in items:
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 11.4)
        c.drawString(x, y, "✕")
        c.setFillColor(INK_SOFT)
        c.setFont(SANS, 11.4)
        c.drawString(x + 17, y, item)
        y -= 19
    return y


def bar(
    c: canvas.Canvas, x: float, y: float, full: float, frac: float, value: str, label: str
) -> None:
    c.setFillColor(ACCENT_SOFT)
    c.roundRect(x, y, full, 30, 6, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.roundRect(x, y, max(full * frac, 50), 30, 6, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 14)
    c.drawString(x + 12, y + 9, value)
    c.setFillColor(INK_SOFT)
    c.setFont(SANS, 11.4)
    c.drawString(x + full + 18, y + 9, label)


def form_sheet(
    c: canvas.Canvas,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    rows: list[tuple[str, str, int]],
    *,
    signature: str = "ALWAYS LEFT BLANK",
    cw: float = 17.0,
) -> None:
    """A drawn bank form: header strip, character-cell rows, empty signature."""
    c.setFillColor(PAPER)
    c.setStrokeColor(LINE)
    c.setLineWidth(1.1)
    c.roundRect(x, y, w, h, 7, stroke=1, fill=1)
    c.setFillColor(HexColor("#F3EEE7"))
    c.rect(x, y + h - 28, w, 28, stroke=0, fill=1)
    c.setFillColor(INK)
    c.setFont(BOLD, 9.4)
    c.drawString(x + 14, y + h - 19, title)

    ry = y + h - 72
    for label, text, cells in rows:
        c.setFillColor(MUTED)
        c.setFont(SANS, 7.2)
        c.drawString(x + 14, ry + 26, label)
        comb_row(c, x + 14, ry, cells, text, cw=cw, ch=17)
        ry -= 44

    c.setFillColor(MUTED)
    c.setFont(SANS, 7.2)
    c.drawString(x + 14, ry + 28, "SIGNATURE OF APPLICANT")
    c.setStrokeColor(ACCENT)
    c.setDash(3, 3)
    c.rect(x + 14, ry - 10, min(170, w - 40), 32, stroke=1, fill=0)
    c.setDash()
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 8.2)
    c.drawString(x + 24, ry + 4, signature)
