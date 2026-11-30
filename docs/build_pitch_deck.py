"""Build the pitch deck: docs/pitch-deck.pdf and docs/pitch-deck.md.

Thirty pages. The judges read words, so every page carries its argument as
text; the drawing engine in deck_engine.py turns each one into something a
room can follow.

Run from the repository root:

    python docs/build_pitch_deck.py
"""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.colors import HexColor, white
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen import canvas

import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from deck_engine import (  # noqa: E402
    ACCENT,
    ACCENT_SOFT,
    BOLD,
    CREAM,
    DARK_PANEL,
    DIM,
    FAINT,
    GLOW,
    GUJ,
    H,
    INK,
    INK_SOFT,
    LINE,
    M,
    MONO,
    MUTED,
    PAGE,
    PAPER,
    SANS,
    TEAL,
    TEAL_SOFT,
    W,
    arrow,
    band,
    bar,
    bubble,
    bullets,
    card,
    chip,
    comb_row,
    cross_list,
    face,
    foot,
    form_sheet,
    head,
    numbered_card,
    page_base,
    para,
    register_fonts,
    speaker,
    stat_card,
    tick_list,
    wrap,
)
import deck_engine as E  # noqa: E402

PDF_OUT = HERE / "pitch-deck.pdf"
MD_OUT = HERE / "pitch-deck.md"


# ---------------------------------------------------------------- 1. cover
def s01(c, n):
    page_base(c, "dark")
    c.setFillColor(white)
    c.setFont(BOLD, 64)
    c.drawString(M, H - 190, "Bolo Seva")
    if E.HAS_GUJ:
        c.setFillColor(GLOW)
        c.setFont(GUJ, 28)
        c.drawString(M + 4, H - 226, "બોલો સેવા")
    c.setFillColor(GLOW)
    c.setFont(BOLD, 24)
    c.drawString(M, H - 272, "You speak. We fill the bank's form.")
    para(
        c,
        "A Gujarati-first voice agent. It picks the bank's own form, tells you what the "
        "account costs, fills only the boxes you need, and hands you a print-ready PDF. "
        "You sign it. You submit it. We never touch your money.",
        M,
        H - 308,
        13.4,
        DIM,
        W / 2 - M + 20,
        leading=19.6,
    )
    x = M
    for label in ("ONE COMMAND", "ZERO API KEYS", "3 REAL BANK FORMS", "WORKS OFFLINE"):
        x = chip(c, x, 118, label, DARK_PANEL, GLOW)
    c.setFillColor(HexColor("#6E6E80"))
    c.setFont(SANS, 10.2)
    c.drawString(M, 92, "github.com/mkaria2013/bolo-seva")

    form_sheet(
        c,
        W - 348,
        140,
        292,
        326,
        "ACCOUNT OPENING FORM",
        [("FIRST NAME", "RAMESH", 10), ("SURNAME", "PATEL", 10), ("MOBILE", "98765", 10)],
        signature="LEFT BLANK — YOU SIGN",
        cw=16.2,
    )
    c.showPage()


# ------------------------------------------------------- 2. one-stop promise
def s02(c, n):
    y = head(c, "the promise", "One place. Bank facts, the form, and the PDF.", "cream")
    steps = (
        ("Understand", "What the account pays, what it costs, what the card charges — each figure with the date it was published."),
        ("Fill", "The bank's own official form, only the boxes your service needs, every answer checked in code."),
        ("Download", "A print-ready PDF plus a plain-language summary sheet. Signature boxes deliberately empty."),
    )
    cw = (W - 2 * M - 2 * 26) / 3
    for i, (title, body) in enumerate(steps):
        x = M + i * (cw + 26)
        card(c, x, y - 150, cw, 142, tint=PAPER)
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 15)
        c.drawString(x + 18, y - 42, title.upper())
        para(c, body, x + 18, y - 68, 11.6, MUTED, cw - 36, leading=16)
        if i < 2:
            arrow(c, x + cw + 4, y - 80, x + cw + 22)
    band(
        c,
        y - 180,
        "WHY THAT MATTERS",
        "Today those three things live in three different places: a bank's website, a paper counter and a "
        "cyber cafe. The person who needs them most can read none of them. Bolo Seva is the one stop, and it "
        "speaks Gujarati.",
    )
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------- 3. the person
def s03(c, n):
    y = head(c, "1 · who this is for", "Rameshbhai has come to open an account.")
    left = W / 2 - M - 10
    ty = bullets(
        c,
        [
            "He farms two acres outside Ahmedabad. He speaks Gujarati and reads a little.",
            "He cannot read English block capitals, and he writes Gujarati slowly.",
            "He is holding a 20-page form with 47 boxes, and a queue behind him.",
            "He does not know which boxes apply to him, and nobody at the counter has time to explain.",
        ],
        M,
        y,
        left,
    )
    ty = para(
        c,
        "So he does what everyone does. He pays somebody 150 rupees to fill it, and hopes "
        "they wrote his name the way his Aadhaar spells it.",
        M,
        ty - 8,
        13.4,
        INK,
        left,
        bold=True,
        leading=19,
    )
    bx = W / 2 + 20
    card(c, bx, y - 236, W - M - bx, 244, tint=ACCENT_SOFT, edge=None)
    qy = y - 28
    qy = para(
        c,
        "“I can tell you everything the form asks. I just cannot write it the way it "
        "wants to be written.”",
        bx + 24,
        qy,
        16,
        INK,
        W - M - bx - 48,
        bold=True,
        leading=22,
    )
    qy = para(
        c,
        "That sentence is the whole product. The information is already in his head. The "
        "barrier is the paper, the English, and the character boxes.",
        bx + 24,
        qy - 12,
        11.8,
        INK_SOFT,
        W - M - bx - 48,
        leading=16.4,
    )
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 12.4)
    c.drawString(bx + 24, y - 214, "He does not need a portal. He needs a listener.")
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------ 4. the form
def s04(c, n):
    y = head(c, "2 · the problem", "It does not fail at the bank. It fails at the form.", "cream")
    para(
        c,
        "A Bank of Baroda account opening form runs 20 pages. Labels in English. Names in "
        "character boxes, one letter to a box, block capitals only.",
        M,
        y,
        14,
        INK_SOFT,
        W / 2 - M + 20,
        leading=20,
    )
    ry = y - 104
    for label in ("FIRST NAME", "SURNAME"):
        c.setFillColor(MUTED)
        c.setFont(SANS, 8)
        c.drawString(M, ry + 28, label)
        comb_row(c, M, ry, 18, "", cw=19.4, ch=24)
        ry -= 54
    ty = bullets(
        c,
        [
            "They pay an agent 100 to 200 rupees,",
            "or lose a day's wage queueing,",
            "or hand their Aadhaar number to a stranger to write for them.",
        ],
        M,
        ry - 8,
        W / 2 - M + 20,
    )
    px = W / 2 + 46
    card(c, px, y - 172, W - M - px, 164, tint=ACCENT_SOFT, edge=None)
    qy = para(
        c, "One wrong box means rejection.", px + 24, y - 36, 19, INK, W - M - px - 48, bold=True, leading=25
    )
    para(
        c,
        "Rejection means another trip, another day, another wage lost.",
        px + 24,
        qy - 8,
        12.2,
        INK_SOFT,
        W - M - px - 48,
        leading=17,
    )
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 12.8)
    c.drawString(px + 24, y - 142, "The bank is not the barrier.")
    c.drawString(px + 24, y - 160, "The paperwork is.")
    foot(c, n)
    c.showPage()


# --------------------------------------------------------- 5. frozen accounts
def s05(c, n):
    head(c, "3 · it is bigger than opening", "People are locked out of their own money by a form.", "dark")
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 96)
    c.drawString(M, H - 258, "60%")
    c.setFillColor(white)
    c.setFont(BOLD, 13.4)
    c.drawString(M + 4, H - 284, "of 244 surveyed households in Jharkhand")
    para(
        c,
        "had at least one frozen bank account. A second survey in Latehar found nearly 40% "
        "of 72 households.",
        M + 4,
        H - 306,
        11.4,
        HexColor("#A9A9B8"),
        320,
        leading=15.6,
    )
    bx = W / 2 + 10
    card(c, bx, H - 376, W - M - bx, 196, tint=DARK_PANEL, edge=None)
    c.setStrokeColor(ACCENT)
    c.setLineWidth(3)
    c.line(bx + 2, H - 370, bx + 2, H - 186)
    ty = para(
        c,
        "The RBI has told banks to urgently reduce inoperative and frozen accounts, and to "
        "report the numbers every quarter.",
        bx + 22,
        H - 208,
        14,
        white,
        W - M - bx - 44,
        bold=True,
        leading=19.4,
    )
    para(
        c,
        "It named the cause: a large pendency of KYC updation. The account freezes because a "
        "form was not re-submitted.",
        bx + 22,
        ty - 10,
        11.4,
        HexColor("#B9B9C6"),
        W - M - bx - 44,
        leading=15.8,
    )
    c.setFillColor(ACCENT)
    c.roundRect(M, 90, W - 2 * M, 66, 9, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 15)
    c.drawString(M + 22, 126, "The form behind those frozen accounts is the CKYC declaration.")
    c.setFont(SANS, 11.4)
    c.drawString(
        M + 22,
        106,
        "Bolo Seva already maps it. The RBI has asked banks to run re-KYC camps — a queue of people with "
        "exactly our problem, in one room.",
    )
    foot(c, n, "dark")
    c.showPage()


# --------------------------------------------------------------- 6. personas
def s06(c, n):
    y = head(c, "4 · who has the problem", "Not an edge case. The majority of the queue.")
    people = (
        ("Farmers and daily-wage workers", "Opening or re-verifying an account between seasons, with a day's wage at stake for every trip."),
        ("Women opening a scheme account", "The payment cannot arrive until the form is right. More than half of Jan Dhan accounts are theirs."),
        ("Elderly pensioners", "Asked once a year to prove to a form that they are still alive."),
        ("Parents of a minor", "Opening a scholarship account, and nobody tells them the guardian section even exists."),
        ("Bank mitras and CSP operators", "They fill these forms all day, by hand, for other people, and are paid per account."),
        ("Anyone who has moved", "A changed address means a fresh KYC form, or the account quietly freezes."),
    )
    cw = (W - 2 * M - 2 * 20) / 3
    for i, (title, body) in enumerate(people):
        x = M + (i % 3) * (cw + 20)
        yy = y - (i // 3) * 126
        card(c, x, yy - 104, cw, 98)
        c.setFillColor(ACCENT)
        c.rect(x, yy - 104, 3.4, 98, stroke=0, fill=1)
        ty = para(c, title, x + 16, yy - 28, 12.2, INK, cw - 32, bold=True, leading=15)
        para(c, body, x + 16, ty - 4, 10, MUTED, cw - 32, leading=13.4)
    foot(c, n)
    c.showPage()


# ----------------------------------------------------------------- 7. market
def s07(c, n):
    y = head(c, "5 · how many", "The number is not small, and it is still growing.", "cream")
    cols = (
        ("59.09 cr", "Jan Dhan accounts", "As of 19 August 2026, reported from PIB data."),
        ("45.95 cr", "Rural and semi-urban", "77.8% of all Jan Dhan accounts."),
        ("32.92 cr", "Held by women", "55.7% of all Jan Dhan accounts."),
        ("Rs 3.17 lkh cr", "Deposits in them", "Money that a frozen form can put out of reach."),
    )
    cw = (W - 2 * M - 3 * 18) / 4
    for i, (v, l, note) in enumerate(cols):
        stat_card(c, M + i * (cw + 18), y - 136, cw, 128, v, l, note)
    ty = y - 170
    card(c, M, ty - 112, W - 2 * M, 104, tint=TEAL_SOFT, edge=None)
    c.setFillColor(TEAL)
    c.setFont(BOLD, 13)
    c.drawString(M + 22, ty - 28, "Gujarat first, and why that is enough to start")
    para(
        c,
        "Our estimate, still to verify: about 30 lakh households in these groups in Gujarat, each touching "
        "about three bank forms a year — account opening, a KYC re-verification, a nomination or a transfer "
        "slip. That is roughly 90 lakh form-fills a year, in one state, in one language. Then the "
        "Gujarati-speaking diaspora. Then Hindi, where the same parsers already work.",
        M + 22,
        ty - 50,
        11.6,
        INK_SOFT,
        W - 2 * M - 44,
        leading=16,
    )
    foot(c, n)
    c.showPage()


# -------------------------------------------------------------- 8. why voice
def s08(c, n):
    y = head(c, "6 · why voice", "People already ask for help out loud.")
    ty = bullets(
        c,
        [
            "They ask the cafe operator, the neighbour, the agent. We replace that helper, not the bank.",
            "Reading English and writing Gujarati script quickly are the two real barriers. Speaking is not.",
            "A 47-box form is intimidating. Forty short questions are not.",
            "It works for someone who cannot read at all. A screen-first product never will.",
            "Without voice this is one more portal with a Gujarati label on it.",
        ],
        M,
        y,
        W - 2 * M - 300,
    )
    c.setStrokeColor(ACCENT)
    c.setLineWidth(3)
    c.line(M + 2, ty - 74, M + 2, ty - 10)
    qy = para(
        c,
        "મારે કિરણભાઈને દોઢ લાખ મોકલવા છે.",
        M + 20,
        ty - 28,
        20,
        INK,
        W - 2 * M - 40,
        leading=27,
    )
    para(
        c,
        "One sentence. From it the agent fills a NEFT slip: the beneficiary's name, bank, branch, IFSC, "
        "account number, and the amount in both figures and words.",
        M + 20,
        qy - 6,
        11.6,
        MUTED,
        W - 2 * M - 40,
        leading=16,
    )
    foot(c, n)
    c.showPage()


# ---------------------------------------------------------------- 9. the flow
def s09(c, n):
    y = head(c, "7 · how it works", "Talk. The form fills itself. You sign it.", "cream")
    steps = (
        ("1", "You speak", "In Gujarati. Hindi and English work too. Or type, if the room is noisy."),
        ("2", "It picks the form", "The bank and the service you asked for, from its library of mapped forms."),
        ("3", "It explains the account", "Interest, minimum balance, card fees — each with the date it was published."),
        ("4", "It asks what matters", "Only the boxes your service needs. A minor's account needs 22 of 47."),
        ("5", "It checks everything", "In code, not by guesswork. Numbers read back digit by digit."),
        ("6", "You say yes. PDF out.", "Read-back first. Then a printable form and a plain-language summary."),
    )
    cw = (W - 2 * M - 5 * 14) / 6
    ch = 140
    top = y - ch - 6
    for i, (num, title, body) in enumerate(steps):
        x = M + i * (cw + 14)
        numbered_card(c, x, top, cw, ch, num, title, body, tint=ACCENT_SOFT if i in (0, 5) else PAPER)
        if i < 5:
            arrow(c, x + cw + 1, top + ch / 2, x + cw + 12)
    band(
        c,
        top - 22,
        "THE RULE THAT MAKES IT TRUSTWORTHY",
        "A deterministic state machine chooses the next question. The language model never does. A test "
        "proves the field order does not change when the model is switched on.",
    )
    foot(c, n)
    c.showPage()


# ------------------------------------------------------- 10. choose the bank
def s10(c, n):
    y = head(c, "step 1 · choose", "Which bank, and what are you here to do?")
    left = W / 2 - M - 10
    ty = para(
        c,
        "The agent asks in Gujarati, lists the banks it has mapped, and confirms the service "
        "before it touches a form. Nothing is assumed.",
        M,
        y,
        13.4,
        INK_SOFT,
        left,
        leading=19,
    )
    ty = bullets(
        c,
        [
            "Four form packs load today: three real Bank of Baroda forms and one specimen.",
            "Each pack carries its source URL, its SHA-256 and a verified flag.",
            "A service is picked, not guessed: a regular savings account and a minor's account need different boxes.",
        ],
        M,
        ty - 10,
        left,
    )
    bx = W / 2 + 20
    bw = W - M - bx
    card(c, bx, y - 214, bw, 222)
    c.setFillColor(MUTED)
    c.setFont(BOLD, 8.6)
    c.drawString(bx + 20, y - 24, "FORMS IN THE LIBRARY TODAY")
    ry = y - 52
    for title, sub in (
        ("Account opening, individual", "Bank of Baroda · 20 pages · real"),
        ("CKYC declaration", "Bank of Baroda · 6 pages · real"),
        ("NEFT / RTGS paying slip", "Bank of Baroda · 2 pages · real"),
        ("Demo account opening form", "Specimen, generated by us, for testing"),
    ):
        c.setFillColor(ACCENT if "Specimen" not in sub else FAINT)
        c.circle(bx + 26, ry + 4, 4, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont(BOLD, 11.8)
        c.drawString(bx + 40, ry, title)
        c.setFillColor(MUTED)
        c.setFont(SANS, 9.8)
        c.drawString(bx + 40, ry - 14, sub)
        ry -= 42
    foot(c, n)
    c.showPage()


# ---------------------------------------------------- 11. understand the bank
def s11(c, n):
    y = head(c, "step 2 · understand", "What are you actually opening?", "cream")
    para(
        c,
        "Before a single box is filled, the agent says what the account pays and what it costs. "
        "In Gujarati, out loud, with the date each figure was published.",
        M,
        y,
        13.4,
        INK_SOFT,
        W - 2 * M - 260,
        leading=19,
    )
    facts = (
        ("Interest", "2.50% a year", "Reported effective 15 June 2025. Spoken with that date."),
        ("Minimum balance", "None, no penalty", "Waived in 2020. Previously tiered by branch location."),
        ("Debit card", "Rs 125 to Rs 399 a year", "Global Rs 125, Gold Rs 250, Platinum Rs 399, each plus GST."),
    )
    cw = (W - 2 * M - 2 * 20) / 3
    ty = y - 56
    for i, (label, value, note) in enumerate(facts):
        x = M + i * (cw + 20)
        card(c, x, ty - 122, cw, 114, tint=PAPER)
        c.setFillColor(MUTED)
        c.setFont(BOLD, 8.6)
        c.drawString(x + 16, ty - 26, label.upper())
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 18)
        c.drawString(x + 16, ty - 52, value)
        para(c, note, x + 16, ty - 72, 10, MUTED, cw - 32, leading=13.2)
    band(
        c,
        ty - 142,
        "THE RULE: WE STATE TERMS, WE DO NOT ADVISE",
        "Every figure comes from a dated JSON pack with a source URL. The model may rephrase it; it may never "
        "produce a number. A fact we do not have makes the agent say so. Asked which product is better, it "
        "shows both side by side and refuses to rank them.",
    )
    foot(c, n)
    c.showPage()


# -------------------------------------------------------- 12. the form arrives
def s12(c, n):
    y = head(c, "step 3 · fetch", "The bank's own form, and we say where it came from.")
    left = W / 2 - M - 20
    ty = bullets(
        c,
        [
            "We try the bank's own URL first, with a two-second budget.",
            "The bytes must start with %PDF and match the SHA-256 we recorded.",
            "On any failure we fall back to the bundled copy, silently and instantly.",
            "A mismatch does not overwrite anything: it keeps the reviewed copy and raises a drift warning, because the map may need review.",
            "The interface shows which source was used. So does the summary sheet.",
        ],
        M,
        y,
        left,
    )
    bx = W / 2 + 10
    bw = W - M - bx
    card(c, bx, y - 196, bw, 204, tint=CREAM, edge=None)
    sy = y - 26
    for title, sub, tint, ink in (
        ("Live from the bank", "Fetched now, hash verified", ACCENT, white),
        ("Bundled copy", "Shipped in the repo, reviewed", TEAL, white),
        ("Never: a guess", "We do not reconstruct a form", HexColor("#E7E2DB"), MUTED),
    ):
        c.setFillColor(tint)
        c.roundRect(bx + 22, sy - 44, bw - 44, 52, 8, stroke=0, fill=1)
        c.setFillColor(ink)
        c.setFont(BOLD, 12.6)
        c.drawString(bx + 38, sy - 16, title)
        c.setFont(SANS, 10)
        c.drawString(bx + 38, sy - 32, sub)
        sy -= 64
    foot(c, n)
    c.showPage()


# ------------------------------------------------------ 13. only what you need
def s13(c, n):
    y = head(c, "step 4 · scope", "Only the boxes your service needs.", "cream")
    para(
        c,
        "A 47-box form does not mean 47 questions. The planner resolves what this service "
        "actually requires, and the rest stays empty on purpose.",
        M,
        y,
        13.4,
        INK_SOFT,
        W - 2 * M - 320,
        leading=19,
    )
    gy = y - 70
    cols, rows, size, gap = 12, 4, 20, 5
    filled = 22
    for i in range(47):
        cx = M + (i % cols) * (size + gap)
        cy = gy - (i // cols) * (size + gap)
        if i < filled:
            c.setFillColor(ACCENT)
            c.roundRect(cx, cy, size, size, 3, stroke=0, fill=1)
        else:
            c.setFillColor(HexColor("#EFE9E2"))
            c.setStrokeColor(LINE)
            c.setLineWidth(0.8)
            c.roundRect(cx, cy, size, size, 3, stroke=1, fill=1)
    lx = M + cols * (size + gap) + 34
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 34)
    c.drawString(lx, gy - 4, "22 of 47")
    c.setFillColor(INK)
    c.setFont(BOLD, 12.4)
    c.drawString(lx, gy - 26, "boxes a minor's savings account needs")
    para(
        c,
        "The other 25 are for a joint holder, an NRI, a business, or a product this person is "
        "not opening. Asking about them wastes the only thing the user has: patience. The app "
        "shows the count, so nobody wonders what was skipped.",
        lx,
        gy - 48,
        11.4,
        MUTED,
        W - M - lx,
        leading=15.6,
    )
    band(
        c,
        gy - (rows * (size + gap)) - 28,
        "AND THE SET IS DECLARED, NOT INVENTED",
        "Each service lists the fields it requires and the fields it skips, in a file a human reviewed. That "
        "is also the honest answer to 'did you just let a model decide what to print?'",
        dark=False,
    )
    foot(c, n)
    c.showPage()


# ------------------------------------------------------- 14. the conversation
def s14(c, n):
    y = head(c, "step 5 · the conversation", "One question at a time, in Gujarati.")
    para(
        c,
        "This is a real transcript from the running prototype, not a mock-up.",
        M,
        y,
        12,
        MUTED,
        W - 2 * M,
    )
    bw = W / 2 - M - 10
    by = y - 30
    # Drawn explicitly so each bubble can carry its own speaker label.
    rows = (
        (True, "AGENT", "કઈ બેંકનું ફોર્મ ભરવું છે?"),
        (False, "RAMESHBHAI", "બેંક ઓફ બરોડા"),
        (True, "AGENT", "જન્મ તારીખ કહો."),
        (False, "RAMESHBHAI", "સત્તર એપ્રિલ ઓગણીસસો એકાણું"),
        (True, "AGENT", "੧੭ એપ્રિલ ੧੯੯੧. બરાબર?"),
        (False, "RAMESHBHAI", "હા"),
    )
    for agent, who, text in rows:
        speaker(c, M, by, who, agent, bw)
        by = bubble(c, M, by - 8, bw, text, agent=agent)

    bx = W / 2 + 20
    tw = W - M - bx
    ty = y - 10
    for title, body in (
        ("It never asks twice for the same thing", "The state machine knows which field is open. An answer that does not fit the field is rejected before it is stored."),
        ("A wrong answer is not a dead end", "Two failures and it offers the keypad instead of asking a third time."),
        ("Correction by speech", "“No, the mobile number is wrong” jumps to that field and only that field."),
        ("Language follows the user", "A full Hindi sentence switches the reply. A bare number or a name does not, so the language never flips mid-form."),
    ):
        c.setFillColor(ACCENT)
        c.circle(bx + 5, ty + 4, 4, stroke=0, fill=1)
        ny = para(c, title, bx + 20, ty, 12.4, INK, tw - 20, bold=True)
        ty = para(c, body, bx + 20, ny - 3, 10.8, MUTED, tw - 20, leading=14.6) - 14
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------ 15. validation
def s15(c, n):
    y = head(c, "step 6 · checking", "Validation is code, not judgement.", "cream")
    checks = (
        ("Aadhaar", "Verhoeff checksum", "A mistyped digit fails arithmetic, not a model's opinion."),
        ("PAN", "Five letters, four digits, one letter", "The fourth character states the holder type; the fifth should match the surname."),
        ("IFSC", "Four letters, a zero, six characters", "Wrong here and the money goes to the wrong branch."),
        ("Mobile", "Ten digits, +91 and 0 stripped", "Spoken in groups, stored as one number."),
        ("Dates", "Parsed, then printed to the box's format", "DDMMYYYY or DD/MM/YYYY, whichever this form wants."),
        ("Name length", "Measured against the real font", "A 26-character name does not fit a 20-cell box. We find out before printing, not after."),
    )
    cw = (W - 2 * M - 2 * 20) / 3
    for i, (label, rule, why) in enumerate(checks):
        x = M + (i % 3) * (cw + 20)
        yy = y - (i // 3) * 124
        card(c, x, yy - 104, cw, 96, tint=PAPER)
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 12.4)
        c.drawString(x + 16, yy - 28, label)
        c.setFillColor(INK)
        c.setFont(BOLD, 10)
        c.drawString(x + 16, yy - 44, rule)
        para(c, why, x + 16, yy - 60, 9.8, MUTED, cw - 32, leading=13)
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------- 16. digit read
def s16(c, n):
    y = head(c, "step 7 · confirmation", "Every number, read back one digit at a time.")
    para(
        c,
        "A wrong digit in a mobile number means the OTP never arrives. A wrong digit in an "
        "account number means the money goes somewhere else. So the agent does not ask "
        "“is that right?”. It says the digits back.",
        M,
        y,
        13.4,
        INK_SOFT,
        W - 2 * M - 330,
        leading=19,
    )
    by = y - 76
    speaker(c, M, by, "AGENT", True, W / 2)
    by = bubble(
        c,
        M,
        by - 8,
        W / 2 + 40,
        "એક એક અંક: ૉ ੮ ੭ ੬ ੫ ੪ ੩ ੨ ੧ ੦. બરાબર?",
        agent=True,
        size=14,
    )
    c.setFillColor(MUTED)
    c.setFont(SANS, 10.6)
    c.drawString(M, by - 4, "“One by one: 9 8 7 6 5 4 3 2 1 0. Correct?”")

    bx = W - 330
    card(c, bx, y - 184, 274, 192, tint=ACCENT_SOFT, edge=None)
    ty = para(c, "Which fields get this", bx + 22, y - 26, 12.6, INK, 230, bold=True)
    ty = bullets(c, ["Mobile number", "Aadhaar", "PAN", "Account number", "IFSC code"], bx + 22, ty - 8, 230, 11.4)
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 10.4)
    c.drawString(bx + 22, y - 166, "Nothing is stored until the user says yes.")
    foot(c, n)
    c.showPage()


# --------------------------------------------------------------- 17. readback
def s17(c, n):
    y = head(c, "step 8 · read-back", "Nothing prints without an explicit yes.", "cream")
    left = W - 2 * M - 320
    ty = para(
        c,
        "The agent reads the whole form back, section by section, in the user's own language. "
        "Only then does it ask for the final confirmation.",
        M,
        y,
        13.4,
        INK_SOFT,
        left,
        leading=19,
    )
    ty = bullets(
        c,
        [
            "Read back by section, so a long form stays followable.",
            "After each section: is there anything to change here?",
            "The final yes must be explicit. Anything else returns to the read-back.",
            "The confirmation is stored with its timestamp, its language and the original transcript.",
        ],
        M,
        ty - 10,
        left,
    )
    bx = W - 330
    card(c, bx, y - 190, 274, 198, tint=PAPER)
    cy = para(c, "The audit trail", bx + 22, y - 26, 12.6, INK, 230, bold=True)
    cy = tick_list(
        c,
        ["Who confirmed", "In which language", "At what time", "The exact words spoken"],
        bx + 22,
        cy - 10,
    )
    para(
        c,
        "A bank form is a legal declaration. If anyone asks later what the applicant agreed "
        "to, there is a record.",
        bx + 22,
        cy - 8,
        10.4,
        MUTED,
        230,
        leading=14,
    )
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------- 18. the output
def s18(c, n):
    y = head(c, "step 9 · the output", "A form a bank clerk accepts.")
    form_sheet(
        c,
        M,
        108,
        W / 2 - M - 20,
        296,
        "BANK OF BARODA · ACCOUNT OPENING FORM",
        [
            ("FIRST NAME", "RAMESHBHAI", 14),
            ("SURNAME", "PATEL", 14),
            ("DATE OF BIRTH", "17041991", 8),
            ("MOBILE", "9876543210", 14),
        ],
    )
    bx = W / 2 + 20
    tw = W - M - bx
    ty = y - 4
    for title, body in (
        ("One character to a cell", "The scanner measures the real cell pitch on the page, so the print lands inside the boxes, not across them."),
        ("Block capitals, because banks ask for them", "The conversation is in Gujarati. The form is filled in English capitals, which is what gets accepted."),
        ("The bank's pixels are untouched", "We add a text layer. We never restyle, re-flow, re-brand or watermark the page. A watermark is the fastest way to get a form rejected."),
        ("Signature, thumb and photo stay empty", "We print data. The citizen signs the paper. That boundary is the product."),
    ):
        c.setFillColor(ACCENT)
        c.circle(bx + 5, ty + 4, 4, stroke=0, fill=1)
        ny = para(c, title, bx + 20, ty, 12.6, INK, tw - 20, bold=True)
        ty = para(c, body, bx + 20, ny - 3, 10.8, MUTED, tw - 20, leading=14.6) - 14
    foot(c, n)
    c.showPage()


# -------------------------------------------------------------- 19. the sheet
def s19(c, n):
    y = head(c, "step 10 · the summary sheet", "The most useful piece of paper in the packet.", "cream")
    para(
        c,
        "Page one of the download is ours, clearly separate from the bank's form. It is the "
        "only thing in the packet the user can actually read.",
        M,
        y,
        13.4,
        INK_SOFT,
        W - 2 * M - 330,
        leading=19,
    )
    items = (
        ("Every value we printed", "In Gujarati and English, so the user can check what the agent heard. Aadhaar and PAN masked here, printed only in the box that needs them."),
        ("Where to sign", "Page and box, listed. We left them empty on purpose and we say so."),
        ("What you are opening", "Interest, minimum balance, the card you chose and its yearly fee — each with the date it was published."),
        ("What to carry to the branch", "The documents this service needs, in plain words."),
        ("What we are not", "Not affiliated with any bank. We never log in, never use an OTP, never submit."),
    )
    ty = y - 56
    cw = (W - 2 * M - 20) / 2
    for i, (title, body) in enumerate(items):
        x = M + (i % 2) * (cw + 20)
        yy = ty - (i // 2) * 98
        c.setFillColor(ACCENT)
        c.circle(x + 6, yy + 4, 4.5, stroke=0, fill=1)
        ny = para(c, title, x + 22, yy, 12.4, INK, cw - 30, bold=True)
        para(c, body, x + 22, ny - 3, 10.4, MUTED, cw - 30, leading=14)
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------- 20. the minor
def s20(c, n):
    head(c, "8 · the case nobody plans for", "Who fills the form when the customer is under 18?", "dark")
    y = H - 170
    ty = para(
        c,
        "A scholarship account, a school account, a child's savings book. The customer is a "
        "minor, and almost nothing on the form is addressed to them.",
        M,
        y,
        14.4,
        DIM,
        W / 2 - M + 20,
        leading=20,
    )
    lw = W / 2 - M - 10
    ty -= 10
    for text in (
        "A minor cannot operate the account. A guardian must.",
        "The guardian section is elsewhere on the form, and unlabelled as optional.",
        "The relationship, the guardian's own KYC and signature are all required.",
        "Get it wrong and the form comes back — after the scholarship deadline.",
    ):
        c.setFillColor(ACCENT)
        c.setFont(BOLD, 12)
        c.drawString(M, ty, "•")
        ty = para(c, text, M + 16, ty, 12, HexColor("#C6C6D2"), lw - 16, leading=17) - 7

    bx = W / 2 + 20
    card(c, bx, H - 420, W - M - bx, 254, tint=DARK_PANEL, edge=None)
    c.setFillColor(GLOW)
    c.setFont(BOLD, 10)
    c.drawString(bx + 22, H - 190, "WHAT BOLO SEVA DOES ABOUT IT")
    cy = H - 216
    for title, body in (
        ("It notices", "The moment a date of birth under 18 is confirmed, the plan changes mid-conversation. Nobody has to know the rule in advance."),
        ("It switches the service", "The savings service becomes the minor-and-guardian service, which needs a different set of boxes."),
        ("It asks for the guardian", "Name, relationship and details, as required fields, in the same one-question-at-a-time way."),
        ("It blocks what a minor cannot have", "A cheque book and an international debit card are not offered, because they do not apply."),
    ):
        c.setFillColor(white)
        c.setFont(BOLD, 11.8)
        c.drawString(bx + 22, cy, title)
        cy = para(c, body, bx + 22, cy - 15, 10.2, HexColor("#A9A9B8"), W - M - bx - 44, leading=13.4) - 8

    c.setFillColor(ACCENT)
    c.roundRect(M, 88, W / 2 - M + 20, 62, 9, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont(BOLD, 12.4)
    c.drawString(M + 20, 124, "The rule lives in a JSON file, not in a model.")
    c.setFont(SANS, 10.6)
    c.drawString(M + 20, 106, "age(dob) < 18 → switch service, require guardian, block the rest.")
    foot(c, n, "dark")
    c.showPage()


# ------------------------------------------------------- 21. the hidden rules
def s21(c, n):
    y = head(c, "9 · the rules nobody tells you", "The form assumes you already know these.")
    rules = (
        ("A nomination may name only one person", "Section 45ZA. Two names is a rejection. People routinely write both parents."),
        ("A minor nominee needs an appointee", "If the nominee is under 18, an adult must be named to receive on their behalf."),
        ("A nominee cannot be an institution", "Not a trust, not a society, not an office-bearer in their official capacity."),
        ("No PAN means Form 60", "A separate declaration, which most people do not know exists until they are turned away."),
        ("CKYC wants the name exactly as the ID spells it", "A spelling that differs from the Aadhaar is the commonest reason a CKYC record is rejected."),
        ("A thumb impression needs two witnesses", "A signature does not. The RBI had to clarify this because banks were getting it wrong."),
    )
    cw = (W - 2 * M - 20) / 2
    for i, (title, body) in enumerate(rules):
        x = M + (i % 2) * (cw + 20)
        yy = y - (i // 2) * 106
        card(c, x, yy - 88, cw, 82)
        c.setFillColor(ACCENT)
        c.rect(x, yy - 88, 3.4, 82, stroke=0, fill=1)
        ny = para(c, title, x + 16, yy - 24, 12, INK, cw - 32, bold=True, leading=14.6)
        para(c, body, x + 16, ny - 3, 9.8, MUTED, cw - 32, leading=13)
    c.setFillColor(MUTED)
    c.setFont(SANS, 11.2)
    c.drawString(M, 96, "Every one of these is encoded as a rule the agent speaks aloud, in Gujarati, before it asks.")
    foot(c, n)
    c.showPage()


# ------------------------------------------------------------ 22. the refusals
def s22(c, n):
    y = head(c, "10 · what we refuse to do", "The limits are the product.", "cream")
    left = W / 2 - M - 10
    c.setFillColor(INK)
    c.setFont(BOLD, 13)
    c.drawString(M, y, "Never, under any circumstances")
    ty = cross_list(
        c,
        [
            "Log in to a bank",
            "Ask for or enter an OTP",
            "Submit anything to a bank system",
            "Move money, or hold it",
            "Sign on the citizen's behalf",
            "Give financial advice or rank products",
            "Store a password",
        ],
        M,
        y - 26,
    )
    bx = W / 2 + 10
    c.setFillColor(INK)
    c.setFont(BOLD, 13)
    c.drawString(bx, y, "Always, by design")
    tick_list(
        c,
        [
            "Signature, thumb and photo boxes left empty",
            "An explicit spoken yes before anything prints",
            "Aadhaar masked everywhere but its own box",
            "Document photos deleted the moment they are read",
            "Every stated figure carries its date and source",
            "Every field map marked unverified until checked",
            "The bank's own page left pixel-perfect",
        ],
        bx,
        y - 26,
    )
    band(
        c,
        y - 200,
        "WHY A PRODUCT BRAGS ABOUT WHAT IT WILL NOT DO",
        "Because this is somebody's bank account. The fastest way to destroy trust in rural banking would be "
        "an app that logs in on your behalf. We fill paper. You sign it. The boundary is not a limitation we "
        "are working around — it is the reason this is safe to hand to a stranger.",
        dark=False,
    )
    foot(c, n)
    c.showPage()


# -------------------------------------------------------------- 23. what built
def s23(c, n):
    y = head(c, "11 · what is built", "A working prototype, not a mock-up.")
    stats = (
        ("3", "real bank forms", "Account opening, CKYC, NEFT slip. Unmodified, each with its source URL and SHA-256."),
        ("476", "tests passing", "433 on the backend, 43 in the browser."),
        ("Rs 0", "cost per form", "The keyless path needs no vendor at all."),
        ("1", "command to run it", "docker compose up --build, then localhost:8080."),
    )
    cw = (W - 2 * M - 3 * 18) / 4
    for i, (v, l, note) in enumerate(stats):
        stat_card(c, M + i * (cw + 18), y - 138, cw, 130, v, l, note)
    band(
        c,
        y - 162,
        "VERIFIED, NOT ASSUMED",
        "From a fresh clone with no .env file: both containers healthy, the app served on port 8080, a full "
        "Gujarati conversation from greeting to the final yes, and a filled PDF downloaded. That is the "
        "judges' exact path, and it has been run.",
        dark=False,
    )
    foot(c, n)
    c.showPage()


# ----------------------------------------------------------------- 24. moat
def s24(c, n):
    y = head(c, "12 · why it is hard to copy", "Bank forms are character boxes, not web forms.", "cream")
    full = W / 2 - M + 10
    by = y - 20
    for value, label, frac in (
        ("610", "positions the scanner proposed on the 20-page form", 1.0),
        ("14", "curated by hand into a reviewed field map", 0.28),
        ("6", "placement bugs caught only by looking at the printed result", 0.14),
    ):
        bar(c, M, by - 30, full, frac, value, label)
        by -= 52
    ty = by - 14
    for title, body in (
        ("Anchored to the label, not to coordinates", "A re-issued PDF shifts everything. Our positions are measured from the label text, so a small change does not silently break the map."),
        ("Adding a bank is a field map, not new code", "The engine, the validators, the language work and the PDF pipeline already exist. The asset is the library of reviewed maps, and it compounds with every form."),
    ):
        ny = para(c, title, M, ty, 13, INK, W - 2 * M, bold=True)
        ty = para(c, body, M, ny - 3, 11.4, MUTED, W - 2 * M - 120, leading=15.8) - 14
    foot(c, n)
    c.showPage()


# ---------------------------------------------------------- 25. architecture
def s25(c, n):
    y = head(c, "13 · how it stays trustworthy", "The model never decides anything that matters.")
    boxes = (
        ("The state machine", "Decides what to ask next, in code. Deterministic, testable, the same every run."),
        ("The validators", "Decide whether an answer is acceptable. Arithmetic and format, not opinion."),
        ("The field map", "Decides where ink goes on the page. Reviewed by a human, marked unverified until checked."),
        ("The language model", "Only hears a sentence and offers a value. It never chooses the question, never produces a figure, never prints."),
    )
    cw = (W - 2 * M - 3 * 14) / 4
    for i, (title, body) in enumerate(boxes):
        x = M + i * (cw + 14)
        last = i == 3
        card(c, x, y - 164, cw, 156, tint=ACCENT_SOFT if last else PAPER)
        c.setFillColor(ACCENT if last else TEAL)
        c.setFont(BOLD, 8.6)
        c.drawString(x + 16, y - 30, "ADVISORY ONLY" if last else "IN CODE")
        ty = para(c, title, x + 16, y - 52, 12.6, INK, cw - 32, bold=True, leading=15.4)
        para(c, body, x + 16, ty - 4, 10, MUTED, cw - 32, leading=13.4)
    band(
        c,
        y - 186,
        "THE TEST THAT PROVES IT",
        "A test runs the same answers with the model switched on and off, and asserts the field order is "
        "identical. If a future change let the model steer the conversation, that test fails.",
    )
    foot(c, n)
    c.showPage()


# ----------------------------------------------------------- 26. dependencies
def s26(c, n):
    y = head(c, "14 · what it depends on", "Every dependency has a fallback. The core has none.", "cream")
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
    for i, h in enumerate(("LAYER", "FIRST CHOICE", "THEN", "IF EVERYTHING FAILS")):
        c.setFont(BOLD, 9.2)
        c.drawString(colx[i], y, h)
    y -= 13
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.line(M, y, W - M, y)
    y -= 27
    for layer, a, b, fb in rows:
        c.setFillColor(INK)
        c.setFont(BOLD, 12)
        c.drawString(colx[0], y, layer)
        c.setFillColor(MUTED)
        c.setFont(SANS, 12)
        c.drawString(colx[1], y, a)
        c.drawString(colx[2], y, b)
        w = pdfmetrics.stringWidth(fb, BOLD, 10.8) + 20
        c.setFillColor(TEAL_SOFT)
        c.roundRect(colx[3] - 9, y - 6, w, 22, 11, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.setFont(BOLD, 10.8)
        c.drawString(colx[3], y, fb)
        y -= 30
    band(
        c,
        y - 10,
        "IF EVERY AI VENDOR DOUBLED THEIR PRICE TOMORROW",
        "The product still works, and still costs nothing per form. The state machine already knows each "
        "field's type, so rule-based parsing is genuinely enough. Keys buy better speech, not the product.",
    )
    foot(c, n)
    c.showPage()


# ----------------------------------------------------------------- 27. risks
def s27(c, n):
    y = head(c, "15 · the risks we carry", "What we have not proved yet.")
    items = (
        ("Field maps unverified", "No branch has checked our maps against a printed form. Every field is marked unverified and the user is warned on the summary sheet."),
        ("Gujarati speech unproven", "Accents, code-mixing and background noise are untested on our own data. The typed path works regardless, so the demo never depends on speech."),
        ("Some forms are scans", "One 20-page form we were given is image-only: no text, no rules. It needs OCR before it can be mapped. We said so rather than faking it."),
        ("Branch acceptance", "Whether a clerk accepts a printed pre-fill at scale is not yet validated. It is the first thing the pilot measures."),
        ("Forms get re-issued", "A bank changes its PDF and a map can drift. Anchors survive small changes and a hash mismatch warns us, but a redesign needs review."),
        ("We are not a bank", "We depend on banks continuing to publish their forms publicly. If they stop, the library stops growing."),
    )
    cw = (W - 2 * M - 20) / 2
    for i, (title, body) in enumerate(items):
        x = M + (i % 2) * (cw + 20)
        yy = y - (i // 2) * 112
        card(c, x, yy - 94, cw, 88)
        c.setFillColor(ACCENT)
        c.rect(x, yy - 94, 3.4, 88, stroke=0, fill=1)
        ny = para(c, title, x + 16, yy - 26, 12.2, INK, cw - 32, bold=True)
        para(c, body, x + 16, ny - 4, 9.8, MUTED, cw - 32, leading=13)
    c.setFillColor(MUTED)
    c.setFont(SANS, 11.2)
    c.drawString(M, 92, "We would rather name these than be asked about them.")
    foot(c, n)
    c.showPage()


# ---------------------------------------------------------------- 28. launch
def s28(c, n):
    y = head(c, "16 · launch plan", "Start with the people who fill these forms for a living.", "cream")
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
        card(c, x, top, cw, 150)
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
        top - 22,
        "HOW IT PAYS FOR ITSELF",
        "A per-form fee from the operator who already charges for this work, or from the bank, which pays "
        "today in rejected forms, repeat visits and frozen accounts it must reopen. The keyless path costs us "
        "nothing to run, so the unit economics start positive.",
        dark=False,
    )
    foot(c, n)
    c.showPage()


# --------------------------------------------------------------- 29. roadmap
def s29(c, n):
    y = head(c, "17 · what comes next", "The form you cannot read, on the phone you already have.")
    cards = (
        ("Fill it over a phone call", "No smartphone. No app. No internet. The user dials a number and talks, and the same agent answers. This is the version that reaches the person who cannot use an app at all.", "The engine does not care what carries the audio. A WebSocket carries it today; a telephony line is one more transport in front of the same state machine."),
        ("Upload any form. We map it.", "Point it at a form we have never seen — another bank, an insurer, a school. The scanner reads the labels and the character cells and proposes the field map for review.", "scripts/ingest_form.py did exactly this on a 20-page bank PDF: 610 positions proposed, curated into a working map. Today we run it. Tomorrow the user does."),
    )
    cw = (W - 2 * M - 26) / 2
    top = y - 212
    for i, (title, body, proof) in enumerate(cards):
        x = M + i * (cw + 26)
        card(c, x, top, cw, 204)
        c.setFillColor(ACCENT)
        c.circle(x + 26, top + 174, 13, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont(BOLD, 12)
        c.drawCentredString(x + 26, top + 170, str(i + 1))
        ty = para(c, title, x + 50, top + 178, 15, INK, cw - 68, bold=True, leading=18.6)
        para(c, body, x + 50, ty - 6, 11, MUTED, cw - 68, leading=14.8)
        c.setFillColor(TEAL_SOFT)
        c.roundRect(x + 16, top + 18, cw - 32, 70, 8, stroke=0, fill=1)
        c.setFillColor(TEAL)
        c.setFont(BOLD, 8.6)
        c.drawString(x + 28, top + 72, "ALREADY IN THE REPO")
        para(c, proof, x + 28, top + 59, 9.4, INK_SOFT, cw - 56, leading=12.4)
    band(
        c,
        top - 22,
        "AND THEN",
        "More banks, one reviewed field map at a time. More languages, because the parsers are per language "
        "and the state machine is not. Status updates by voice. And back to civic forms, the day those "
        "portals publish documents instead of logged-in web flows.",
    )
    foot(c, n)
    c.showPage()


# ----------------------------------------------------------------- 30. close
def s30(c, n):
    page_base(c, "dark")
    c.setFillColor(GLOW)
    c.setFont(BOLD, 10.2)
    c.drawString(M, H - 80, "18 · WHERE WE ARE")
    y = H - 150
    c.setFillColor(white)
    c.setFont(BOLD, 37)
    for i, line in enumerate(("Bolo Seva removes the trip,", "the English, and most of the", "mistakes.")):
        c.drawString(M, y - i * 45, line)
    c.setFillColor(ACCENT)
    c.setFont(BOLD, 37)
    c.drawString(M, y - 158, "The signature")
    c.drawString(M, y - 203, "is still yours.")

    bx = W - 364
    card(c, bx, 112, 308, 262, tint=DARK_PANEL, edge=None)
    ty = 348
    c.setFillColor(GLOW)
    c.setFont(BOLD, 9.8)
    c.drawString(bx + 22, ty, "WORKS TODAY")
    ty = tick_list(
        c,
        [
            "Gujarati voice and typing",
            "Three real bank forms",
            "Bank facts with their dates",
            "Validation in code",
            "Digit-by-digit confirmation",
            "Read-back and a spoken yes",
            "Filled PDF with a summary sheet",
            "One command, no keys",
        ],
        bx + 22,
        ty - 22,
        colour=DIM,
    )
    c.setFillColor(GLOW)
    c.setFont(BOLD, 9.8)
    c.drawString(bx + 22, ty - 4, "NEXT")
    para(
        c,
        "Verify the maps at a branch. Pilot with ten bank mitras. Measure time to a "
        "submit-ready form, and the first-time rejection rate.",
        bx + 22,
        ty - 22,
        10.2,
        HexColor("#9A9AA8"),
        266,
        leading=13.8,
    )
    c.setFillColor(HexColor("#6E6E80"))
    c.setFont(SANS, 10.4)
    c.drawString(M, 92, "github.com/mkaria2013/bolo-seva")
    foot(c, n, "dark")
    c.showPage()


SLIDES = [
    s01, s02, s03, s04, s05, s06, s07, s08, s09, s10,
    s11, s12, s13, s14, s15, s16, s17, s18, s19, s20,
    s21, s22, s23, s24, s25, s26, s27, s28, s29, s30,
]


def build() -> None:
    c = canvas.Canvas(str(PDF_OUT), pagesize=PAGE)
    c.setTitle("Bolo Seva - pitch deck")
    c.setAuthor("Bolo Seva")
    c.setSubject("A Gujarati-first voice agent that fills official bank forms")
    for i, fn in enumerate(SLIDES):
        fn(c, i)  # page 1 is the cover and prints no number
    c.save()
    MD_OUT.write_text(MD, encoding="utf-8")


MD = """# Bolo Seva

**You speak. We fill the bank's form.**

A Gujarati-first voice agent. It picks the bank's own form, tells you what the
account costs, fills only the boxes you need, and hands you a print-ready PDF.
You sign it. You submit it. We never touch your money.

_One command · zero API keys · three real bank forms · works offline_
_github.com/mkaria2013/bolo-seva_

---

## The promise — one place: bank facts, the form, and the PDF

**Understand** what the account pays, what it costs, what the card charges —
each figure with the date it was published. **Fill** the bank's own official
form, only the boxes your service needs, every answer checked in code.
**Download** a print-ready PDF plus a plain-language summary sheet, with the
signature boxes deliberately empty.

Today those three things live in three different places: a bank's website, a
paper counter and a cyber cafe. The person who needs them most can read none of
them.

---

## 1 · Rameshbhai has come to open an account

- He farms two acres outside Ahmedabad. He speaks Gujarati and reads a little.
- He cannot read English block capitals, and he writes Gujarati slowly.
- He is holding a 20-page form with 47 boxes, and a queue behind him.
- He does not know which boxes apply to him, and nobody at the counter has time to explain.

> "I can tell you everything the form asks. I just cannot write it the way it
> wants to be written."

He does not need a portal. He needs a listener.

---

## 2 · The problem — it does not fail at the bank, it fails at the form

A Bank of Baroda account opening form runs 20 pages. Labels in English. Names in
character boxes, one letter to a box, block capitals only.

- They pay an agent 100 to 200 rupees,
- or lose a day's wage queueing,
- or hand their Aadhaar number to a stranger to write for them.

**One wrong box means rejection.** The bank is not the barrier. The paperwork is.

---

## 3 · It is bigger than opening an account

**60% of 244 surveyed households in Jharkhand had at least one frozen bank
account.** A second survey in Latehar found nearly 40% of 72 households.

The RBI has told banks to urgently reduce inoperative and frozen accounts and to
report the numbers every quarter. It named the cause: a large pendency of KYC
updation. The account freezes because a form was not re-submitted.

**The form behind those frozen accounts is the CKYC declaration.** Bolo Seva
already maps it.

---

## 4 · Who has the problem

- **Farmers and daily-wage workers** — a day's wage at stake for every trip
- **Women opening a scheme account** — more than half of Jan Dhan accounts are theirs
- **Elderly pensioners** — asked yearly to prove to a form that they are alive
- **Parents of a minor** — nobody tells them the guardian section exists
- **Bank mitras and CSP operators** — they fill these forms all day, by hand
- **Anyone who has moved** — a changed address means a fresh KYC form

---

## 5 · How many

| Scale | Figure | As of |
|---|---|---|
| Jan Dhan accounts | 59.09 crore | 19 Aug 2026 |
| Rural and semi-urban | 45.95 crore (77.8%) | 19 Aug 2026 |
| Held by women | 32.92 crore (55.7%) | 19 Aug 2026 |
| Deposits in them | Rs 3.17 lakh crore | 19 Aug 2026 |

_Gujarat first. Our estimate, still to verify: about 30 lakh households in these
groups, each touching about three bank forms a year — roughly 90 lakh form-fills
a year, in one state, in one language._

---

## 6 · Why voice

- They already ask the cafe operator, the neighbour, the agent. We replace that helper, not the bank.
- Reading English and writing Gujarati script quickly are the two real barriers. Speaking is not.
- A 47-box form is intimidating. Forty short questions are not.
- It works for someone who cannot read at all. A screen-first product never will.

---

## 7 · How it works

1. **You speak** — in Gujarati. Hindi and English work too.
2. **It picks the form** — the bank and service you asked for.
3. **It explains the account** — interest, minimum balance, card fees, each with its date.
4. **It asks what matters** — only the boxes your service needs.
5. **It checks everything** — in code. Numbers read back digit by digit.
6. **You say yes. PDF out.**

> **The rule that makes it trustworthy:** a deterministic state machine chooses
> the next question. The language model never does.

---

## Steps 1 to 10, in detail

**Choose** — the agent lists the banks it has mapped and confirms the service
before touching a form. **Understand** — interest 2.50% a year, no minimum
balance, debit cards from Rs 125 to Rs 399 a year, each figure with its date.
**Fetch** — the bank's own URL first, hash-verified, falling back to the bundled
copy. **Scope** — 22 of 47 boxes for a minor's savings account; the rest stay
empty on purpose. **Converse** — one question at a time, with correction by
speech. **Check** — Verhoeff for Aadhaar, format for PAN and IFSC, and the name
measured against the real font so it fits its boxes. **Confirm** — every number
read back one digit at a time. **Read back** — section by section, then an
explicit yes, stored with its timestamp, language and transcript. **Output** —
one character to a cell, block capitals, the bank's pixels untouched, signature
empty. **Summary sheet** — every value in plain words, where to sign, what the
account costs, what to carry.

---

## 8 · The case nobody plans for: the customer is under 18

A scholarship account, a school account, a child's savings book. The customer is
a minor, and almost nothing on the form is addressed to them.

- A minor cannot operate the account. A guardian must.
- The guardian section is elsewhere on the form, and unlabelled as optional.
- The relationship, the guardian's own KYC and signature are all required.
- Get it wrong and the form comes back — after the scholarship deadline.

**What Bolo Seva does about it:** the moment a date of birth under 18 is
confirmed, the plan changes mid-conversation. The service switches to the
minor-and-guardian service, the guardian's details become required fields, and
what a minor cannot have — a cheque book, an international debit card — is not
offered. The rule lives in a JSON file, not in a model:
`age(dob) < 18 → switch service, require guardian, block the rest`.

---

## 9 · The rules nobody tells you

- **A nomination may name only one person.** Section 45ZA. Two names is a rejection.
- **A minor nominee needs an appointee.** An adult must be named to receive on their behalf.
- **A nominee cannot be an institution.** Not a trust, society or office-bearer.
- **No PAN means Form 60** — a separate declaration most people do not know exists.
- **CKYC wants the name exactly as the ID spells it.** The commonest reason a record is rejected.
- **A thumb impression needs two witnesses.** A signature does not.

---

## 10 · What we refuse to do

**Never:** log in to a bank · ask for or enter an OTP · submit anything to a bank
system · move or hold money · sign on the citizen's behalf · give financial
advice or rank products · store a password.

**Always:** signature, thumb and photo boxes left empty · an explicit spoken yes
before anything prints · Aadhaar masked everywhere but its own box · document
photos deleted the moment they are read · every figure with its date and source ·
every field map marked unverified until checked · the bank's page left
pixel-perfect.

---

## 11 · What is built

| | |
|---|---|
| **3** | real bank forms — unmodified, each with source URL and SHA-256 |
| **476** | tests passing — 433 backend, 43 browser |
| **Rs 0** | cost per form on the keyless path |
| **1** | command to run it |

_Verified, not assumed: from a fresh clone with no .env, both containers healthy,
the app on port 8080, a full Gujarati conversation to the final yes, and a filled
PDF downloaded. That is the judges' exact path, and it has been run._

---

## 12 · Why it is hard to copy

- **610** positions the scanner proposed on the 20-page form
- **14** curated by hand into a reviewed field map
- **6** placement bugs caught only by looking at the printed result

Positions are anchored to the label text, not to raw coordinates. Adding a bank
is a field map, not new code — the asset is the library of reviewed maps.

---

## 13 · How it stays trustworthy

The **state machine** decides what to ask next, in code. The **validators**
decide whether an answer is acceptable. The **field map** decides where ink goes.
The **language model** only hears a sentence and offers a value — it never
chooses the question, never produces a figure, never prints.

A test runs the same answers with the model on and off and asserts the field
order is identical.

---

## 14 · What it depends on

| Layer | First choice | Then | If everything fails |
|---|---|---|---|
| Speech in | Sarvam | OpenAI | Browser speech · no key |
| Speech out | Sarvam | OpenAI | Browser speech · no key |
| Understanding | OpenAI | Sarvam | Rule-based parsers |
| The form itself | Live from the bank | Hash-checked copy | No dependency |
| Product facts | Dated JSON packs | — | No model, no network |
| Filling the PDF | Local, ReportLab | — | No dependency at all |

**If every AI vendor doubled their price tomorrow,** the product still works and
still costs nothing per form.

---

## 15 · The risks we carry

- **Field maps unverified** against a printed branch copy.
- **Gujarati speech unproven** on our own data. The typed path works regardless.
- **Some forms are scans** and need OCR before they can be mapped.
- **Branch acceptance** at scale is not yet validated.
- **Forms get re-issued** — anchors survive small changes, a hash mismatch warns us.
- **We are not a bank** — we depend on banks publishing their forms publicly.

---

## 16 · Launch plan

1. **First 100 — bank mitras and CSP operators.** They fill these forms all day and are paid per account.
2. **Then the camps.** Jan Dhan drives, scholarship season, re-KYC camps.
3. **Then email.** The filled PDF lands in an inbox and goes to the branch.
4. **Then breadth.** One reviewed field map per new form, more banks, more languages.

**How it pays for itself:** a per-form fee from the operator who already charges
for this work, or from the bank, which pays today in rejected forms, repeat
visits and frozen accounts it must reopen.

---

## 17 · What comes next

**Fill it over a phone call.** No smartphone, no app, no internet. _Already in
the repo: the engine does not care what carries the audio._

**Upload any form. We map it.** Point it at a form we have never seen. _Already
in the repo: scripts/ingest_form.py did exactly this on a 20-page bank PDF._

---

## 18 · Where we are

**Bolo Seva removes the trip, the English, and most of the mistakes. The
signature is still yours.**

Next: verify the maps at a branch, pilot with ten bank mitras, measure time to a
submit-ready form and the first-time rejection rate.
"""


if __name__ == "__main__":
    register_fonts(HERE)
    build()
    print(f"wrote {PDF_OUT.name} ({PDF_OUT.stat().st_size // 1024} kB), {len(SLIDES)} pages")
    print("Gujarati font:", "embedded" if E.HAS_GUJ else "MISSING")
