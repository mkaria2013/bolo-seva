"""Spoken dates in Gujarati, Hindi, Marathi and English, and the spoken form of a date.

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
from dataclasses import dataclass

from app.language.digits import localize_digits
from app.language.normalize import fold, tokens
from app.language.numbers import hundreds_compound, parse_amount, word_value

_MONTH_NAMES = {
    "gu": ["જાન્યુઆરી", "ફેબ્રુઆરી", "માર્ચ", "એપ્રિલ", "મે", "જૂન", "જુલાઈ", "ઓગસ્ટ",
           "સપ્ટેમ્બર", "ઓક્ટોબર", "નવેમ્બર", "ડિસેમ્બર"],
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त",
           "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    # Marathi uses the English month names in its own spelling.
    "mr": ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट",
           "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
}
_MONTH_VARIANTS = {
    1: ["jan", "જાન્યુ", "जानेवरी"], 2: ["feb", "ફેબ્રુ", "फेब्रुअरी"], 3: ["mar"],
    4: ["apr", "એપ્રીલ", "एप्रील"],
    6: ["jun", "જુન"], 7: ["jul", "જુલાઇ", "जुलाय"], 8: ["aug", "ઑગસ્ટ", "ઓગષ્ટ", "ओगस्ट", "आगस्ट", "ऑगष्ट"],
    9: ["sep", "sept", "સપ્ટે", "सितम्बर", "सप्टेम्बर", "सेप्टेंबर"],
    10: ["oct", "ઑક્ટોબર", "अक्तूबर", "ओक्टोबर", "आक्टोबर"],
    11: ["nov", "नवम्बर", "नोव्हेम्बर", "नोवेंबर"], 12: ["dec", "दिसम्बर", "डिसेम्बर"],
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


# The day as an ordinal: "પહેલી જાન્યુઆરી", "दूसरी अक्टूबर", "first of May".
_ORDINAL_WORDS = {
    1: ["પહેલી", "પહેલો", "પહેલું", "પ્રથમ", "पहली", "पहला", "पहिली", "पहिला", "first"],
    2: ["બીજી", "બીજો", "બીજું", "दूसरी", "दूसरा", "दुसरी", "दुसरा", "second"],
    3: ["ત્રીજી", "ત્રીજો", "ત્રીજું", "तीसरी", "तीसरा", "तिसरी", "तिसरा", "third"],
    4: ["ચોથી", "ચોથો", "ચોથું", "चौथी", "चौथा", "fourth"],
    5: ["fifth"], 6: ["છઠ્ઠી", "છઠ્ઠો", "છઠી", "छठी", "छठा", "छठवीं", "sixth"],
    7: ["seventh"], 8: ["eighth"], 9: ["ninth"], 10: ["tenth"], 11: ["eleventh"],
    12: ["twelfth"], 13: ["thirteenth"], 14: ["fourteenth"], 15: ["fifteenth"],
    16: ["sixteenth"], 17: ["seventeenth"], 18: ["eighteenth"], 19: ["nineteenth"],
    20: ["twentieth"], 30: ["thirtieth"],
}
ORDINALS: dict[str, int] = {fold(w): n for n, words in _ORDINAL_WORDS.items() for w in words}
# "સત્તરમી", "વીસમો", "सत्रहवीं": a number word and an ordinal ending.
# Marathi: "पाचवी", "सतरावा", "विसाव्या" ("वी" is also the Hindi ending).
_ORDINAL_ENDINGS = tuple(fold(e) for e in ("મી", "મો", "મું", "મા", "वीं", "वी", "वां", "वें", "व्या", "वा"))
# "तेरा" is thirteen in Marathi and "yours" in Hindi, so it is not in the number
# table. As the day of a date ("तेरा मार्च") it can only be the number.
_DAY_ONLY_WORDS = {fold("तेरा"): 13}
_EN_TENS = {"twenty": 20, "thirty": 30}
# "17", "17th", "2જી", "1લી", "5મી", "2री", "5वीं": digits with an ordinal ending.
_DIGIT_DAY = re.compile(r"^(\d{1,2})(st|nd|rd|th|લી|જી|થી|મી|ઠ્ઠી|ठी|ली|री|थी|वीं|वी)?$")

# Words between the day and the month, and between the month and the year.
_CONNECTORS = {
    fold(w)
    for w in [
        "મી", "તારીખ", "તારીખે", "तारीख", "of", "the", "સન", "સાલ", "सन", "साल", "year", "in",
        "तारखेला", "तारखेस", "साली",  # Marathi: "17 तारखेला", "1991 साली"
    ]
}
# Words that may follow a date in a sentence: "... 1991 છે", "... ના રોજ જન્મ થયો".
# Any other word after the year stops the reading: it may be a part of the year
# the tables do not know, and a year cut short is a wrong year.
DATE_TRAILERS = {
    fold(w)
    for w in [
        "છે", "છું", "હતી", "હતો", "હતું", "ના", "ની", "નો", "નું", "ને", "રોજ", "દિવસે", "માં", "એ",
        "જન્મ", "જન્મતારીખ", "થયો", "થઈ", "થયેલ", "થયેલો", "સાલ", "વર્ષ", "મારો", "મારી",
        "है", "था", "थी", "हूं", "में", "को", "के", "का", "की", "दिन", "जन्म", "हुआ", "हुई", "साल", "वर्ष",
        "is", "was", "born", "on", "my", "birthday", "date", "of", "birth", "che", "chhe", "hai",
        # Marathi: "... 1991 आहे", "... रोजी जन्म झाला", "... ला झाला".
        "आहे", "रोजी", "ला", "झाला", "झाली", "झाले", "माझा", "माझी", "माझे", "जन्मतारीख", "दिवशी", "मध्ये",
    ]
}
_YEAR_SCALE = {fold(w) for w in ["સો", "सौ", "hundred", "હજાર", "हजार", "thousand", "शे", "शंभर"]}


@dataclass(frozen=True)
class DateReading:
    """One reading of a spoken date. ``two_digit_year``: the century was guessed."""

    date: dt.date | None
    error: str | None = None
    two_digit_year: bool = False


def _ordinal(tok: str) -> int | None:
    if tok in ORDINALS:
        return ORDINALS[tok]
    for ending in _ORDINAL_ENDINGS:
        if tok.endswith(ending) and len(tok) > len(ending):
            value = word_value(tok[: -len(ending)])
            if value is not None and 1 <= value <= 31:
                return value
    return None


def _day_token(tok: str) -> int | None:
    """The value of one token that can be (a part of) the day, or None."""
    if m := _DIGIT_DAY.match(tok):
        return int(m[1])
    value = _ordinal(tok)
    if value is None:
        value = word_value(tok)
    return value if value is not None else _DAY_ONLY_WORDS.get(tok)


def is_number_token(tok: str) -> bool:
    """A folded token that is a number, in digits or in words."""
    return (
        tok.isdigit() or _day_token(tok) is not None or tok in _YEAR_SCALE or hundreds_compound(tok) is not None
    )


def _day(run: list[str]) -> int | None:
    """ "17", "સત્તર", "પહેલી", "twenty first" -> the day of the month."""
    if len(run) == 1:
        return _day_token(run[0])
    if len(run) == 2 and run[0] in _EN_TENS:
        unit = _day_token(run[1])
        return _EN_TENS[run[0]] + unit if unit is not None and 1 <= unit <= 9 else None
    return None


def _spoken_year(run: list[str]) -> int | None:
    """The year as said: "1991", "ઓગણીસો એકાણું", "nineteen ninety four", "બે હજાર પાંચ".

    A value below 100 is a two-digit year; the caller picks the century.
    """
    if not run:
        return None
    if len(run) == 1 and run[0].isdigit():
        return int(run[0])
    values: list[int] = []
    for tok in run:
        value = word_value(tok)
        if value is None:
            values = []
            break
        if values and values[-1] in (20, 30, 40, 50, 60, 70, 80, 90) and 1 <= value <= 9 and tok.isascii():
            values[-1] += value  # English "ninety four"
        else:
            values.append(value)
    if len(values) == 2 and values[0] in (19, 20) and 10 <= values[1] <= 99:
        return values[0] * 100 + values[1]  # "nineteen ninety four", "ઓગણીસ છ્યાસી", "twenty twenty"
    if len(values) == 1:
        return values[0]
    return parse_amount(" ".join(run))


def _finish(year: int | None, month: int, day: int | None, today: dt.date) -> DateReading:
    if day is None or year is None:
        return DateReading(None, "date_format")
    two_digit = year < 100
    d = _make(_year(year, 2 if two_digit else 4, today), month, day)
    return DateReading(d, None, two_digit) if d else DateReading(None, "date_invalid")


def _year_run(toks: list[str], start: int) -> tuple[list[str], bool]:
    """The year tokens from ``start``, and whether only filler words follow them."""
    while start < len(toks) and toks[start] in _CONNECTORS:
        start += 1
    end = start
    while end < len(toks) and (toks[end].isdigit() or word_value(toks[end]) is not None
                               or toks[end] in _YEAR_SCALE or hundreds_compound(toks[end]) is not None):
        end += 1
    return toks[start:end], all(t in DATE_TRAILERS for t in toks[end:])


def _numbers_only_date(toks: list[str], today: dt.date) -> DateReading:
    """ "વીસ સાત છ્યાસી": day, month and year all said as numbers, in that order."""
    toks = [t for t in toks if t not in _CONNECTORS]
    if len(toks) < 3:
        return DateReading(None, "date_format")
    size = 2 if toks[0] in _EN_TENS and _day(toks[:2]) is not None and len(toks) >= 4 else 1
    day = _day(toks[:size])
    month = word_value(toks[size]) if not toks[size].isdigit() else int(toks[size])
    if day is None or not 1 <= day <= 31 or month is None or not 1 <= month <= 12:
        return DateReading(None, "date_format")
    year_toks, clean_end = _year_run(toks, size + 1)
    if not clean_end:
        return DateReading(None, "date_format")
    return _finish(_spoken_year(year_toks), month, day, today)


def parse_date_detail(text: str, today: dt.date | None = None) -> DateReading:
    """Read a date, and say whether its year was given as two digits."""
    today = today or india_today()
    s = fold(text)
    s = re.sub(r"\s+", " ", s).strip()

    if m := _ISO.match(s):
        d = _make(int(m[1]), int(m[2]), int(m[3]))
        return DateReading(d) if d else DateReading(None, "date_invalid")
    if m := _DMY.match(s):
        two_digit = len(m[3]) == 2
        d = _make(_year(int(m[3]), len(m[3]), today), int(m[2]), int(m[1]))
        return DateReading(d, None, two_digit) if d else DateReading(None, "date_invalid")
    compact = s.replace(" ", "")
    if compact.isdigit() and (m := _COMPACT.match(compact)):
        d = _make(int(m[3]), int(m[2]), int(m[1]))
        return DateReading(d) if d else DateReading(None, "date_invalid")

    toks = tokens(s)
    month_at = next((i for i, t in enumerate(toks) if t in MONTHS), None)
    if month_at is None:
        return _numbers_only_date(toks, today)
    month = MONTHS[toks[month_at]]

    # The day: the number words right before the month ("સત્તર", "twenty first",
    # "17 મી"). Words before them are a lead-in ("મારી જન્મ તારીખ ...").
    end = month_at
    while end > 0 and toks[end - 1] in _CONNECTORS:
        end -= 1
    start = end
    while start > 0 and end - start < 2 and _day_token(toks[start - 1]) is not None:
        start -= 1
    if end - start == 2 and _day(toks[start:end]) is None:
        start += 1  # two numbers that are not one day: the nearer one is the day
    year_from = month_at + 1
    if start < end:
        day = _day(toks[start:end])
    else:
        # "April 17 1991": the day follows the month.
        at = month_at + 1
        while at < len(toks) and toks[at] in _CONNECTORS:
            at += 1
        size = 2 if at + 1 < len(toks) and toks[at] in _EN_TENS and _day(toks[at : at + 2]) is not None else 1
        day = _day(toks[at : at + size]) if at < len(toks) else None
        year_from = at + size
    year_toks, clean_end = _year_run(toks, year_from)
    if not clean_end:
        return DateReading(None, "date_format")
    return _finish(_spoken_year(year_toks), month, day, today)


def parse_date(text: str, today: dt.date | None = None) -> tuple[dt.date | None, str | None]:
    """Return ``(date, None)``, or ``(None, error_code)``.

    The error is ``date_invalid`` for an impossible date such as 30/02/1990, and
    ``date_format`` when the text is not a date.
    """
    reading = parse_date_detail(text, today)
    return reading.date, reading.error


def format_date_spoken(iso: str, lang: str) -> str:
    """``"1991-04-17"`` -> ``"૧૭ એપ્રિલ ૧૯૯૧"`` (gu), ``"17 April 1991"`` (en)."""
    day = dt.date.fromisoformat(iso)
    key = lang[:2] if lang[:2] in _MONTH_NAMES else "en"
    text = f"{day.day} {_MONTH_NAMES[key][day.month - 1]} {day.year}"
    return localize_digits(text, lang)


def format_date_box(iso: str) -> str:
    """``"1991-04-17"`` -> ``"17/04/1991"``, for the read-back and the UI."""
    return dt.date.fromisoformat(iso).strftime("%d/%m/%Y")
