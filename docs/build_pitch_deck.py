"""Build the pitch deck: docs/pitch-deck.pdf and docs/pitch-deck.md.

The judges read the words, not the pictures, so the deck is text first. One
slide per page, A4 landscape, large type, high contrast.

The content lives in SLIDES below, and this script writes both the PDF and the
Markdown from it. One source, two outputs, so the two can never drift apart.

Run from the repository root:

    python docs/build_pitch_deck.py
"""

from __future__ import annotations

import re
from pathlib import Path

from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = Path(__file__).resolve().parent
PDF_OUT = HERE / "pitch-deck.pdf"
MD_OUT = HERE / "pitch-deck.md"

PAGE = landscape(A4)  # 842 x 595 points
W, H = PAGE
MARGIN = 54.0

INK = HexColor("#16161A")
MUTED = HexColor("#5B5B66")
ACCENT = HexColor("#C2410C")
RULE = HexColor("#D9D9E0")
PANEL = HexColor("#FBF7F2")
GOOD = HexColor("#15803D")

SANS, SANS_BOLD = "Helvetica", "Helvetica-Bold"
GUJ = "Lohit-Gujarati"
_has_gujarati = False


def register_fonts() -> None:
    """Load the Gujarati face. Without it the deck still builds, in English."""
    global _has_gujarati
    path = HERE / "fonts" / "Lohit-Gujarati.ttf"
    if path.is_file():
        try:
            pdfmetrics.registerFont(TTFont(GUJ, str(path)))
            _has_gujarati = True
        except Exception:
            _has_gujarati = False


def is_gujarati(text: str) -> bool:
    return any(0x0A80 <= ord(c) <= 0x0AFF for c in text)


def font_for(text: str, bold: bool = False) -> str:
    if is_gujarati(text):
        return GUJ if _has_gujarati else SANS
    return SANS_BOLD if bold else SANS


# --------------------------------------------------------------------------
# Content. Each slide: kicker, title, blocks.
#   ("lead", text)          one large opening sentence
#   ("bullets", [..])       a list
#   ("panel", title, [..])  a tinted box
#   ("table", [header], [[row]])
#   ("note", text)          small muted line
#   ("quote", text, source) a pulled quote
# --------------------------------------------------------------------------

SLIDES: list[dict] = [
    {
        "cover": True,
        "title": "Bolo Seva",
        "lead": "You speak. We fill the bank's form.",
        "sub": "A Gujarati-first voice agent that fills real bank forms and hands back a "
        "print-ready PDF. You sign it. You submit it. We never touch your money.",
        "meta": [
            "Working prototype · one command, no API keys",
            "github.com/mkaria2013/bolo-seva",
        ],
    },
    {
        "kicker": "1 · The problem",
        "title": "It does not fail at the bank. It fails at the form.",
        "blocks": [
            ("lead", "A Bank of Baroda account opening form runs 20 pages."),
            (
                "bullets",
                [
                    "Labels in English. Names in character boxes, one letter to a box, block capitals only.",
                    "Someone who cannot read English capitals cannot fill it alone. Nor can someone who can "
                    "speak Gujarati but not write it quickly.",
                    "So they pay an agent 100 to 200 rupees, or lose a day's wage queueing, or hand their "
                    "Aadhaar number to a stranger to write for them.",
                    "One wrong box means rejection. Rejection means another trip, another day, another wage lost.",
                ],
            ),
            (
                "note",
                "The bank is not the barrier. The paperwork is. Nobody has built for the person holding the pen.",
            ),
        ],
    },
    {
        "kicker": "2 · The problem is bigger than opening",
        "title": "Accounts are being frozen over a form.",
        "blocks": [
            (
                "bullets",
                [
                    "The RBI has told banks to urgently reduce inoperative and frozen accounts, and to "
                    "report the numbers every quarter.",
                    "It flagged a large pendency of KYC updation as the cause: the account freezes because "
                    "a form was not re-submitted.",
                    "A survey of 244 households in Jharkhand found 60% had at least one frozen account. "
                    "A second survey in Latehar found nearly 40% of 72 households.",
                    "A national survey reported 59% of families found their bank bureaucratic and "
                    "inefficient when trying to restore access.",
                ],
            ),
            (
                "panel",
                "The form behind those frozen accounts is the CKYC declaration.",
                [
                    "Bolo Seva already maps it. It is one of the three real bank forms in the prototype today.",
                    "The RBI has asked banks to run special re-KYC camps. That is a queue of people with "
                    "exactly the problem we solve, standing in one place.",
                ],
            ),
            ("note", "Figures as reported in press coverage of RBI directives and independent surveys, 2024-2026."),
        ],
    },
    {
        "kicker": "3 · Who it is for",
        "title": "The people the forms were not written for.",
        "blocks": [
            (
                "bullets",
                [
                    "Farmers and daily-wage workers opening or re-verifying an account.",
                    "Women opening an account for a scheme payment.",
                    "Elderly pensioners who must prove they are alive to a form.",
                    "Parents opening a minor's account for a scholarship.",
                    "Bank mitras and CSP operators who fill these forms all day, by hand, for other people.",
                ],
            ),
            (
                "table",
                ["Scale", "Figure", "As of"],
                [
                    ["Jan Dhan accounts", "59.09 crore", "19 Aug 2026"],
                    ["Of those, rural and semi-urban", "45.95 crore  (77.8%)", "19 Aug 2026"],
                    ["Of those, held by women", "32.92 crore  (55.7%)", "19 Aug 2026"],
                    ["Deposits in those accounts", "Rs 3.17 lakh crore", "19 Aug 2026"],
                ],
            ),
            (
                "note",
                "PMJDY figures as reported from PIB data. Gujarat first, then the Gujarati-speaking "
                "diaspora, then Hindi. Our own estimate, still to verify: about 30 lakh households in "
                "these groups in Gujarat, touching about 3 bank forms a year each.",
            ),
        ],
    },
    {
        "kicker": "4 · The solution",
        "title": "Talk. The form fills itself. You sign it.",
        "blocks": [
            (
                "bullets",
                [
                    "1.  You say what you need, in Gujarati. Hindi and English work too.",
                    "2.  Bolo Seva fetches the bank's own official PDF, and says whether it came from the "
                    "bank just now or from its verified bundled copy.",
                    "3.  It tells you what you are opening: the interest, the minimum balance, what each "
                    "debit card costs a year, each with the date it was published.",
                    "4.  It asks one question at a time and fills only the boxes your service needs. "
                    "A minor's savings account needs 22 of the form's 47 boxes. The other 25 stay empty.",
                    "5.  Every answer is checked in code. Every number is read back digit by digit.",
                    "6.  It reads the whole form back. Only after an explicit spoken yes does it produce "
                    "the PDF, with a summary sheet showing every value and every place you must sign.",
                ],
            ),
            (
                "panel",
                "What the user is left holding",
                [
                    "A printed form, filled in block capitals, with the signature boxes deliberately empty, "
                    "and a plain-language sheet saying what was written, what it costs, and what to carry "
                    "to the branch.",
                ],
            ),
        ],
    },
    {
        "kicker": "5 · Why voice",
        "title": "People already ask for help out loud.",
        "blocks": [
            (
                "bullets",
                [
                    "They ask the cafe operator, the neighbour, the agent. We replace that helper, not the bank.",
                    "Reading English and writing Gujarati script quickly are the two real barriers. Speaking is not.",
                    "A 30-field form is intimidating. Thirty short questions are not.",
                    "It works for someone who cannot read at all. A screen-first product never will.",
                    "Without voice this is one more portal with a Gujarati label on it.",
                ],
            ),
            (
                "quote",
                "મારે કિરણભાઈને દોઢ લાખ મોકલવા છે.",
                "One sentence. The agent then fills a NEFT slip: name, bank, branch, IFSC, "
                "account number, and the amount in both figures and words.",
            ),
        ],
    },
    {
        "kicker": "6 · What is built",
        "title": "A working prototype, not a mock-up.",
        "blocks": [
            (
                "bullets",
                [
                    "Four form packs. Three are real Bank of Baroda PDFs, unmodified, each recorded with "
                    "its source URL and SHA-256: the individual account opening form, the CKYC "
                    "declaration, and the NEFT / RTGS paying slip.",
                    "One command from a clean clone: docker compose up --build, then open localhost:8080.",
                    "It runs end to end with zero API keys. Speech falls back to the browser's own engine, "
                    "understanding falls back to rule-based parsers, and the PDF is produced locally.",
                    "433 backend tests and 43 frontend tests pass.",
                ],
            ),
            (
                "panel",
                "Verified, not assumed",
                [
                    "From a fresh clone with no .env file: both containers healthy, the app served on "
                    "port 8080, a full Gujarati conversation from greeting to the final yes, and a "
                    "downloadable filled PDF with the signature boxes empty.",
                ],
            ),
        ],
    },
    {
        "kicker": "7 · Why it is hard",
        "title": "Bank forms are character boxes, not web forms.",
        "blocks": [
            (
                "bullets",
                [
                    "A bank PDF has no form fields. It is lines and boxes. To fill one you must find the "
                    "label, measure the cell pitch, and write one character per cell.",
                    "We built the scanner: it reads label anchors and measures runs of vertical rules to "
                    "find character combs. It proposed 610 positions on the 20-page form; we curated the "
                    "ones one service needs.",
                    "Positions are anchored to the label text, not to raw coordinates, so a re-issued PDF "
                    "does not silently break the map.",
                    "Rendering the filled form and looking at it caught six placement bugs that no test "
                    "would have caught.",
                ],
            ),
            (
                "panel",
                "Why this compounds",
                [
                    "Adding a bank is one reviewed field map, not new code. The engine, the validators, "
                    "the language work and the PDF pipeline are already there. The asset we are building "
                    "is the library of verified maps, and it gets harder to copy with every form.",
                ],
            ),
        ],
    },
    {
        "kicker": "8 · Why it is trustworthy",
        "title": "The model never decides anything that matters.",
        "blocks": [
            (
                "bullets",
                [
                    "A deterministic state machine chooses the next question. The language model never "
                    "does. A test proves the field order does not change when the model is switched on.",
                    "Validation is code, not judgement: the Verhoeff checksum for Aadhaar, PAN and IFSC "
                    "formats, mobile numbers, dates, and whether a name physically fits its boxes.",
                    "Interest rates and card fees come from dated JSON packs with a source URL. The model "
                    "may rephrase them. It may never produce a number. A fact we do not have makes the "
                    "agent say so.",
                    "A preflight check refuses to produce a form that a clerk would reject: a missing "
                    "value, a value too long for its box, or a tick in the wrong place.",
                ],
            ),
            (
                "note",
                "This is the difference between a demo and something a person can hand to a bank.",
            ),
        ],
    },
    {
        "kicker": "9 · What we refuse to do",
        "title": "The limits are the product.",
        "blocks": [
            (
                "bullets",
                [
                    "We never log in to a bank. We never ask for or enter an OTP. We never submit anything "
                    "to any bank system. No money moves through Bolo Seva.",
                    "Signature, thumb impression and photo boxes are always left empty. The citizen signs "
                    "the printed form themselves.",
                    "Nothing is produced without an explicit spoken yes, stored with its timestamp, its "
                    "language and the original transcript.",
                    "Aadhaar is masked everywhere except the one box on the form that legitimately needs "
                    "it. Document photos are deleted the moment they are read.",
                    "No financial advice. We state published terms with their date and show two products "
                    "side by side. We refuse to say which is better.",
                ],
            ),
        ],
    },
    {
        "kicker": "10 · What it depends on",
        "title": "Every dependency has a fallback. The core has none.",
        "blocks": [
            (
                "table",
                ["Layer", "First choice", "Then", "If everything fails"],
                [
                    ["Speech in", "Sarvam", "OpenAI", "Browser speech. Free, no key."],
                    ["Speech out", "Sarvam", "OpenAI", "Browser speech."],
                    ["Understanding", "OpenAI", "Sarvam", "Rule-based parsers."],
                    ["The form itself", "Live from the bank", "Bundled, hash-checked", "No dependency."],
                    ["Product facts", "Dated JSON packs", "—", "No model. No network."],
                    ["Filling the PDF", "Local, ReportLab", "—", "No dependency at all."],
                ],
            ),
            (
                "panel",
                "If every AI vendor doubled their price tomorrow",
                [
                    "The product still works. The keyless path costs nothing per form, because the state "
                    "machine already knows each field's type, so a rule-based parser is genuinely enough. "
                    "Keys buy better speech, not the product.",
                ],
            ),
        ],
    },
    {
        "kicker": "10 · continued",
        "title": "The risks we actually carry.",
        "blocks": [
            (
                "bullets",
                [
                    "Our field maps are not yet checked against a printed branch copy. Every field is "
                    "marked unverified and the user is shown a warning on the summary sheet.",
                    "Gujarati speech recognition with local accents, code-mixing and background noise is "
                    "unproven on our own data. The typed path works regardless.",
                    "Some bank forms are image-only scans with no text layer. Those need OCR before we can "
                    "map them. We found one in testing and said so rather than faking it.",
                    "Whether a branch accepts a printed pre-fill at scale is not yet validated. That is "
                    "the first thing the pilot measures.",
                    "A bank re-issues a form: anchors survive small changes, and a SHA-256 mismatch warns "
                    "us that the map needs review.",
                ],
            ),
            ("note", "We would rather name these than be asked about them."),
        ],
    },
    {
        "kicker": "11 · Launch plan",
        "title": "Start with the people who fill these forms for a living.",
        "blocks": [
            (
                "bullets",
                [
                    "First 100 users: bank mitras, business correspondents and CSP operators. They fill "
                    "these forms all day and are paid per account opened. We make them faster, so they are "
                    "our distribution, not our competition.",
                    "Then the camps: Jan Dhan drives, scholarship season, and the re-KYC camps the RBI has "
                    "asked banks to run. A queue of people with our exact problem, in one room.",
                    "Then WhatsApp. A filled PDF is a shareable object. The person who receives one asks "
                    "where it came from.",
                    "Then breadth: one reviewed field map per new bank form, more languages, and back to "
                    "civic forms when those portals publish documents instead of logged-in web flows.",
                ],
            ),
            (
                "panel",
                "How it pays for itself",
                [
                    "A per-form fee paid by the operator who already charges for this work, or by the bank, "
                    "which pays today in rejected forms, repeat visits and frozen accounts it must reopen. "
                    "The keyless path costs us nothing to run, so the unit economics start positive.",
                ],
            ),
        ],
    },
    {
        "kicker": "12 · Where we are",
        "title": "What is true today.",
        "blocks": [
            (
                "bullets",
                [
                    "Works today: Gujarati voice and typing, three real bank forms, service-aware filling, "
                    "validation in code, digit-by-digit confirmation, read-back, spoken confirmation, and "
                    "a downloadable filled PDF with a plain-language summary sheet.",
                    "Runs today: one command, no keys, verified from a clean clone.",
                    "Next: verify the field maps against printed forms at a branch, pilot with ten bank "
                    "mitras, measure time to a submit-ready form and the first-time rejection rate.",
                ],
            ),
            (
                "panel",
                "The one line we want remembered",
                [
                    "Bolo Seva removes the trip, the English, and most of the mistakes. The signature is "
                    "still yours.",
                ],
            ),
        ],
    },
]


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if pdfmetrics.stringWidth(trial, font, size) <= width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


class Slide:
    def __init__(self, c: canvas.Canvas, number: int) -> None:
        self.c = c
        self.y = H - MARGIN
        self.number = number

    def space(self, amount: float) -> None:
        self.y -= amount

    def para(
        self,
        text: str,
        size: float,
        colour: Color,
        *,
        bold: bool = False,
        x: float = MARGIN,
        width: float | None = None,
        leading: float | None = None,
    ) -> None:
        font = font_for(text, bold)
        width = width or (W - 2 * MARGIN - (x - MARGIN))
        leading = leading or size * 1.42
        self.c.setFillColor(colour)
        for line in wrap(text, font, size, width):
            self.c.setFont(font, size)
            self.c.drawString(x, self.y, line)
            self.y -= leading

    def bullet(self, text: str, size: float = 13.6) -> None:
        self.c.setFillColor(ACCENT)
        self.c.setFont(SANS_BOLD, size)
        marker_at = self.y
        if not re.match(r"^\d\.\s", text):
            self.c.drawString(MARGIN, marker_at, "•")
        self.para(text, size, INK, x=MARGIN + 18, width=W - 2 * MARGIN - 18, leading=size * 1.5)
        self.space(10)

    def rule(self) -> None:
        self.c.setStrokeColor(RULE)
        self.c.setLineWidth(0.7)
        self.c.line(MARGIN, self.y + 6, W - MARGIN, self.y + 6)
        self.space(14)

    def panel(self, title: str, lines: list[str]) -> None:
        inner = W - 2 * MARGIN - 28
        height = 30.0
        for line in lines:
            height += len(wrap(line, SANS, 12.4, inner)) * 17.6
        top = self.y + 4
        self.c.setFillColor(PANEL)
        self.c.setStrokeColor(HexColor("#EBD9C8"))
        self.c.setLineWidth(0.8)
        self.c.roundRect(MARGIN, top - height, W - 2 * MARGIN, height, 7, stroke=1, fill=1)
        self.c.setFillColor(ACCENT)
        self.c.setLineWidth(2.4)
        self.c.setStrokeColor(ACCENT)
        self.c.line(MARGIN + 1.2, top - height + 6, MARGIN + 1.2, top - 6)
        self.y = top - 20
        self.para(title, 12.6, ACCENT, bold=True, x=MARGIN + 14, width=inner)
        self.space(2)
        for line in lines:
            self.para(line, 12.4, INK, x=MARGIN + 14, width=inner, leading=17.6)
        self.y = top - height - 12

    def table(self, header: list[str], rows: list[list[str]]) -> None:
        cols = len(header)
        usable = W - 2 * MARGIN
        widths = [usable * 0.26] + [usable * (0.74 / (cols - 1))] * (cols - 1)
        xs, acc = [], MARGIN
        for width in widths:
            xs.append(acc)
            acc += width
        self.c.setFillColor(MUTED)
        for i, head in enumerate(header):
            self.c.setFont(SANS_BOLD, 9.6)
            self.c.drawString(xs[i], self.y, head.upper())
        self.space(14)
        self.rule()
        for row in rows:
            tallest = 1
            for i, cell in enumerate(row):
                font = font_for(cell)
                lines = wrap(cell, font, 12.6, widths[i] - 12)
                tallest = max(tallest, len(lines))
                self.c.setFillColor(INK if i == 0 else MUTED)
                self.c.setFont(SANS_BOLD if i == 0 else font, 12.6)
                yy = self.y
                for line in lines:
                    self.c.drawString(xs[i], yy, line)
                    yy -= 16
            self.space(tallest * 16 + 9)

    def quote(self, text: str, source: str) -> None:
        self.c.setFillColor(ACCENT)
        self.c.setLineWidth(2.4)
        self.c.setStrokeColor(ACCENT)
        top = self.y + 6
        self.para(text, 19, INK, x=MARGIN + 16, width=W - 2 * MARGIN - 16, leading=27)
        self.space(2)
        self.para(source, 11.4, MUTED, x=MARGIN + 16, width=W - 2 * MARGIN - 16, leading=16)
        self.c.line(MARGIN + 2, self.y + 8, MARGIN + 2, top)
        self.space(8)

    def footer(self) -> None:
        self.c.setFillColor(MUTED)
        self.c.setFont(SANS, 8.6)
        self.c.drawString(MARGIN, 26, "Bolo Seva  ·  you speak, we fill the bank's form")
        self.c.drawRightString(W - MARGIN, 26, str(self.number))


def draw_cover(c: canvas.Canvas, slide: dict) -> None:
    c.setFillColor(INK)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, H - 8, W, 8, stroke=0, fill=1)

    c.setFillColor(white)
    c.setFont(SANS_BOLD, 62)
    c.drawString(MARGIN, H - 190, slide["title"])

    c.setFillColor(HexColor("#F2A07B"))
    c.setFont(SANS_BOLD, 25)
    c.drawString(MARGIN, H - 236, slide["lead"])

    y = H - 292
    c.setFillColor(HexColor("#C9C9D4"))
    for line in wrap(slide["sub"], SANS, 14.4, W - 2 * MARGIN - 180):
        c.setFont(SANS, 14.4)
        c.drawString(MARGIN, y, line)
        y -= 21

    y -= 18
    for line in slide["meta"]:
        c.setFillColor(HexColor("#8C8C9C"))
        c.setFont(SANS, 11.4)
        c.drawString(MARGIN, y, line)
        y -= 17

    if _has_gujarati:
        c.setFillColor(HexColor("#F2A07B"))
        c.setFont(GUJ, 30)
        c.drawRightString(
            W - MARGIN,
            H - 190,
            "બોલો સેવા",
        )
    c.showPage()


def draw_slide(c: canvas.Canvas, slide: dict, number: int) -> None:
    s = Slide(c, number)
    c.setFillColor(ACCENT)
    c.rect(0, H - 5, W, 5, stroke=0, fill=1)

    s.space(26)
    s.para(slide["kicker"].upper(), 10.2, ACCENT, bold=True)
    s.space(20)
    s.para(slide["title"], 29, INK, bold=True, leading=36)
    s.space(14)
    s.rule()
    s.space(10)

    for block in slide["blocks"]:
        kind = block[0]
        if kind == "lead":
            s.para(block[1], 18, INK, bold=True, leading=25)
            s.space(16)
        elif kind == "bullets":
            for item in block[1]:
                s.bullet(item)
            s.space(8)
        elif kind == "panel":
            s.panel(block[1], block[2])
        elif kind == "table":
            s.table(block[1], block[2])
            s.space(4)
        elif kind == "note":
            s.space(2)
            s.para(block[1], 11.2, MUTED, leading=16)
            s.space(10)
        elif kind == "quote":
            s.quote(block[1], block[2])

    s.footer()
    c.showPage()


def build_pdf() -> None:
    c = canvas.Canvas(str(PDF_OUT), pagesize=PAGE)
    c.setTitle("Bolo Seva - pitch deck")
    c.setAuthor("Bolo Seva")
    c.setSubject("A Gujarati-first voice agent that fills official bank forms")
    number = 0
    for slide in SLIDES:
        if slide.get("cover"):
            draw_cover(c, slide)
        else:
            number += 1
            draw_slide(c, slide, number)
    c.save()


def build_md() -> None:
    out: list[str] = []
    for slide in SLIDES:
        if slide.get("cover"):
            out += [
                f"# {slide['title']}",
                "",
                f"**{slide['lead']}**",
                "",
                slide["sub"],
                "",
                *[f"_{m}_" for m in slide["meta"]],
                "",
                "---",
                "",
            ]
            continue
        out += [f"## {slide['kicker']} — {slide['title']}", ""]
        for block in slide["blocks"]:
            kind = block[0]
            if kind == "lead":
                out += [f"**{block[1]}**", ""]
            elif kind == "bullets":
                out += [f"- {item}" for item in block[1]] + [""]
            elif kind == "panel":
                out += [f"> **{block[1]}**", ">"] + [f"> {line}" for line in block[2]] + [""]
            elif kind == "table":
                out += [
                    "| " + " | ".join(block[1]) + " |",
                    "|" + "---|" * len(block[1]),
                    *["| " + " | ".join(r) + " |" for r in block[2]],
                    "",
                ]
            elif kind == "note":
                out += [f"_{block[1]}_", ""]
            elif kind == "quote":
                out += [f"> {block[1]}", ">", f"> — {block[2]}", ""]
        out += ["---", ""]
    MD_OUT.write_text("\n".join(out), encoding="utf-8")


if __name__ == "__main__":
    register_fonts()
    build_pdf()
    build_md()
    print(f"wrote {PDF_OUT.name} ({PDF_OUT.stat().st_size // 1024} kB) and {MD_OUT.name}")
    print("Gujarati font:", "embedded" if _has_gujarati else "MISSING, English only")
