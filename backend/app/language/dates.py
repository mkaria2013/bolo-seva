"""Spoken dates in Gujarati, Hindi and English, and the spoken form of a date.

Accepted forms (Indian order: day, month, year):

    17/04/1991   17-4-91   17.04.1991   17041991   1991-04-17 (ISO)
    17 એપ્રિલ 1991    १७ अप्रैल १९९१    April 17, 1991
    સત્તર એપ્રિલ ઓગણીસો એકાણું    (number words for the day and the year)

A two-digit year is in this century if that date is not in the future,
else in the last century.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import re

from app.language.digits import localize_digits
from app.language.normalize import fold, tokens
from app.language.numbers import parse_amount

_MONTH_NAMES = {
    "gu": ["જાન્યુઆરી", "ફેબ્રુઆરી", "માર્ચ", "એપ્રિલ", "મે", "જૂન", "જુલાઈ", "ઓગસ્ટ",
           "સપ્ટેમ્બર", "ઓક્ટોબર", "નવેમ્બર", "ડિસેમ્બર"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त",
           "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
}
_MONTH_VARIANTS = {
    1: ["jan", "જાન્યુ"], 2: ["feb", "ફેબ્રુ"], 3: ["mar"], 4: ["apr", "એપ્રીલ"],
    6: ["jun", "જુન"], 7: ["jul", "જુલાઇ"], 8: ["aug", "ઑગસ્ટ", "ઓગષ્ટ"],
    9: ["sep", "sept", "સપ્ટે", "सितम्बर"], 10: ["oct", "ઑક્ટોબર", "अक्तूबर"],
    11: ["nov", "नवम्बर"], 12: ["dec", "दिसम्बर"],
}
MONTHS: dict[str, int] = {}
for _names in _MONTH_NAMES.values():
    for _i, _name in enumerate(_names, start=1):
        MONTHS[fold(_name)] = _i
for _m, _variants in _MONTH_VARIANTS.items():
    for _v in _variants:
        MONTHS[fold(_v)] = _m

_ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DMY = re.compile(r"^(\d{1,2})[\s/.\-]+(\d{1,2})[\s/.\-]+(\d{2}|\d{4})$")
_COMPACT = re.compile(r"^(\d{2})(\d{2})(\d{4})$")


def _year(raw: int, digits: int, today: dt.date) -> int:
    if digits == 2:
        year = 2000 + raw
        return year if year <= today.year else 1900 + raw
    return raw


def _make(y: int, m: int, d: int) -> dt.date | None:
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def parse_date(text: str, today: dt.date | None = None) -> tuple[dt.date | None, str | None]:
    """Return ``(date, None)``, or ``(None, error_code)``.

    The error is ``date_invalid`` for an impossible date such as 30/02/1990, and
    ``date_format`` when the text is not a date.
    """
    today = today or india_today()
    s = fold(text)
    s = re.sub(r"\s+", " ", s).strip()

    if m := _ISO.match(s):
        d = _make(int(m[1]), int(m[2]), int(m[3]))
        return (d, None) if d else (None, "date_invalid")
    if m := _DMY.match(s):
        d = _make(_year(int(m[3]), len(m[3]), today), int(m[2]), int(m[1]))
        return (d, None) if d else (None, "date_invalid")
    compact = s.replace(" ", "")
    if compact.isdigit() and (m := _COMPACT.match(compact)):
        d = _make(int(m[3]), int(m[2]), int(m[1]))
        return (d, None) if d else (None, "date_invalid")

    toks = tokens(s)
    month_at = next((i for i, t in enumerate(toks) if t in MONTHS), None)
    if month_at is None:
        return None, "date_format"
    month = MONTHS[toks[month_at]]
    before, after = toks[:month_at], toks[month_at + 1 :]
    if before:
        day = parse_amount(" ".join(before))
        year_toks = after
    elif after:
        # "April 17 1991": the first token after the month is the day
        day = parse_amount(after[0])
        year_toks = after[1:]
    else:
        return None, "date_format"
    year = parse_amount(" ".join(year_toks)) if year_toks else None
    if day is None or year is None:
        return None, "date_format"
    digits = len(year_toks[0]) if len(year_toks) == 1 and year_toks[0].isdigit() else 4
    d = _make(_year(year, digits, today), month, day)
    return (d, None) if d else (None, "date_invalid")


def format_date_spoken(iso: str, lang: str) -> str:
    """``"1991-04-17"`` -> ``"૧૭ એપ્રિલ ૧૯૯૧"`` (gu), ``"17 April 1991"`` (en)."""
    day = dt.date.fromisoformat(iso)
    key = lang[:2] if lang[:2] in _MONTH_NAMES else "en"
    text = f"{day.day} {_MONTH_NAMES[key][day.month - 1]} {day.year}"
    return localize_digits(text, lang)


def format_date_box(iso: str) -> str:
    """``"1991-04-17"`` -> ``"17/04/1991"``, for the read-back and the UI."""
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")
