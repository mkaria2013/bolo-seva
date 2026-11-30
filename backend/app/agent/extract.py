"""Rule-based extraction: one value from one answer (task B3.2).

The state machine already knows which field it asked, so the field type picks
the parser. No model call is needed, and none is made. A model path (B6.1)
may come later, but it fills the same ``Extraction`` and never picks the field.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.agent.yesno import YesNo, read_yes_no, is_yes_or_no_word
from app.forms.models import FieldDef, FieldType, FieldValue
from app.language.dates import parse_date
from app.language.digits import to_ascii_digits
from app.language.enum_match import match_enum, synonyms_for
from app.language.mobile import collect_digits, parse_mobile
from app.language.normalize import fold, tokens
from app.language.numbers import parse_amount
from app.language.spelling import LETTERS
from app.language.translit import plain_latin, to_latin_caps

def _spoken_code(text: str) -> str:
    """A code said aloud: "કે 1234567", "એ બી સી પી પી 1234 એફ" -> K1234567, ABCPP1234F.
    Letter names (Gujarati, Hindi, English) become letters; digits stay; the rest goes."""
    out = []
    for word in to_ascii_digits(text).split():
        letter = LETTERS.get(fold(word))
        out.append(letter if letter else word)
    return re.sub(r"[^0-9A-Za-z]", "", "".join(out)).upper()


_EMAIL = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$")
_INDIAN = {w for p in ["ભારતીય", "ભારત", "indian", "india", "भारतीय", "भारत"] for w in tokens(p)}

# Devanagari (U+0900) to Gujarati (U+0AFF): the scripts to_latin_caps transliterates.
_INDIC = (0x0900, 0x0AFF)
from app.validators import (
    validate_aadhaar,
    validate_date,
    validate_ifsc,
    validate_mobile,
    validate_pan,
    validate_pincode,
)


@dataclass(frozen=True)
class Extraction:
    ok: bool
    value: FieldValue = None
    original: str | None = None  # what the user said, kept for a name
    error: str | None = None  # a key without the "err_" prefix
    warning: str | None = None


def _bad(error: str) -> Extraction:
    return Extraction(ok=False, error=error)


# "મારું નામ રમેશ પટેલ છે" -> "રમેશ પટેલ". Longest phrases first.
_NAME_PREFIXES = sorted(
    (fold(p) for p in [
        "મારું નામ", "મારુ નામ", "એમનું નામ", "તેનું નામ", "નામ",
        "मेरा नाम", "उनका नाम", "इसका नाम", "नाम",
        "my name is", "the name is", "name is", "it is", "i am",
    ]),
    key=len,
    reverse=True,
)
_NAME_SUFFIXES = sorted((fold(s) for s in ["છે", "છું", "है", "हूँ", "हूं"]), key=len, reverse=True)


def clean_name_text(text: str) -> str:
    s = re.sub(r"\s+", " ", fold(text)).strip(" .,!?।")
    for p in _NAME_PREFIXES:
        if s.startswith(p + " "):
            s = s[len(p) + 1 :]
            break
    for suf in _NAME_SUFFIXES:
        if s.endswith(" " + suf):
            s = s[: -len(suf) - 1]
            break
    return s.strip()


# Words that are never part of a person's name: a request or a form word.
_NOT_NAME_WORDS = {
    w for p in ["જોઈએ", "જોઇએ", "બેંક", "બેન્ક", "ખાતું", "ખાતુ", "ફોર્મ", "चाहिए", "बैंक", "खाता", "फॉर्म",
                "want", "need", "bank", "account", "form"] for w in tokens(p)
}


def _only_yes_no(text: str) -> bool:
    """ "હા", "ના", "ok": a reply to a question, never a name or an address."""
    toks = tokens(text)
    return bool(toks) and all(is_yes_or_no_word(t) for t in toks)


def _name(field: FieldDef, text: str) -> Extraction:
    original = clean_name_text(text)
    if not original:
        return _bad("empty")
    if _only_yes_no(original):
        return _bad("name_invalid")
    # "મારે બેંક ઓફ બરોડા જોઈએ છે" is a request, not a person's name. A bank or branch
    # name box ("બેંક ઓફ બરોડા") is also a NAME field, and "બેંક" belongs there.
    person = not any(k in field.id for k in ("bank", "branch"))
    if person and (len(original.split()) > 5 or _NOT_NAME_WORDS & set(tokens(original))):
        return _bad("name_invalid")
    latin = to_latin_caps(original)  # accents become plain letters: JOSE, not JOS
    latin = re.sub(r"[^A-Z ]", "", latin)
    latin = re.sub(r" +", " ", latin).strip()
    if not latin or any(ch.isdigit() for ch in to_ascii_digits(original)):
        return _bad("name_invalid")
    if field.max_chars and len(latin) > field.max_chars:
        return _bad("name_too_long")
    # Keep the name as written in Gujarati or Hindi, for the read-back.
    return Extraction(ok=True, value=latin, original=None if original.isascii() else original)


def _is_dob(field: FieldDef) -> bool:
    return "dob" in field.id or "birth" in field.label.en.lower()


_TODAY_WORDS = {"આજે", "આજ", "आज", "today"}


def _date_in_sentence(text: str, today: dt.date) -> dt.date | None:
    """ "મારી જન્મ તારીખ 17/04/1991 છે": the one date among the words, or None if
    no window of 1-4 words is a date, or two different dates are said."""
    words = text.split()
    found: set[dt.date] = set()
    for size in (4, 3, 2, 1):
        for i in range(len(words) - size + 1):
            day, _ = parse_date(" ".join(words[i : i + size]), today)
            if day is not None:
                found.add(day)
        if found:
            break
    return next(iter(found)) if len(found) == 1 else None


def _date(field: FieldDef, text: str, today: dt.date) -> Extraction:
    dob = _is_dob(field)
    day, error = parse_date(text, today)
    if day is None and not dob and _TODAY_WORDS & set(tokens(text)):
        day, error = today, None  # a slip's date: "આજે"
    if day is None:
        day = _date_in_sentence(text, today)
    if day is None:
        return _bad(error or "date_format")
    if not dob:
        # A slip or declaration date is about today: a month ahead at most, a year back at most.
        if day > today + dt.timedelta(days=31):
            return _bad("date_future")
        if day < today - dt.timedelta(days=366):
            return _bad("date_too_old")
    result = validate_date(day, today=today, is_dob=dob, allow_future=not dob)
    return Extraction(ok=True, value=result.value) if result.ok else _bad(result.error or "date_invalid")


def _surname(values: Mapping[str, FieldValue]) -> str | None:
    for key in ("last_name", "surname", "full_name"):
        v = values.get(key)
        if isinstance(v, str) and v.strip():
            return v.split()[-1]
    return None


def extract(
    field: FieldDef,
    text: str,
    *,
    values: Mapping[str, FieldValue] | None = None,
    today: dt.date | None = None,
) -> Extraction:
    values = values or {}
    today = today or india_today()
    if not text or not text.strip():
        return _bad("empty")
    t = field.type

    if t is FieldType.NAME:
        return _name(field, text)
    if t is FieldType.DATE:
        return _date(field, text, today)
    if t is FieldType.MOBILE_IN:
        digits = parse_mobile(text) or collect_digits(text)
        r = validate_mobile(digits)
    elif t is FieldType.AADHAAR:
        r = validate_aadhaar(collect_digits(text))
    elif t is FieldType.PINCODE:
        r = validate_pincode(collect_digits(text))
    elif t is FieldType.PAN:
        r = validate_pan(_spoken_code(text), _surname(values))
    elif t is FieldType.IFSC:
        r = validate_ifsc(re.sub(r"[^0-9A-Za-z]", "", to_ascii_digits(text)))
    elif t is FieldType.INR_AMOUNT:
        amount = parse_amount(text)
        return Extraction(ok=True, value=amount) if amount is not None else _bad("amount")
    elif t is FieldType.ENUM:
        options = field.options or {}
        code = match_enum(text, options, synonyms_for(field.id, list(options)))
        return Extraction(ok=True, value=code) if code else _bad("enum_no_match")
    elif t is FieldType.BOOL:
        yn = read_yes_no(text)
        if yn is YesNo.UNCLEAR:
            return _bad("yes_no")
        return Extraction(ok=True, value=yn is YesNo.YES)
    elif field.id == "email":
        # "ramesh dot patel at gmail dot com", "રમેશ એટ જીમેલ ડોટ કોમ" (the read-back shows it).
        said = " " + fold(to_ascii_digits(text)) + " "
        for word, sign in ((" at the rate ", "@"), (" at ", "@"), (" એટ ", "@"), (" एट ", "@"), (" dot ", "."), (" ડોટ ", "."), (" डॉट ", ".")):
            said = said.replace(word, sign)
        email = plain_latin(said).replace(" ", "").lower()
        if not _EMAIL.match(email):
            return _bad("email")
        return Extraction(ok=True, value=email.upper())
    elif field.id == "landline":
        # With the STD code; the form prints +91 then the number without its leading 0.
        digits = collect_digits(text).lstrip("0")
        if digits.startswith("91") and len(digits) == 12:
            digits = digits[2:]
        if not digits.isdigit() or len(digits) != 10:
            return _bad("landline")
        return Extraction(ok=True, value="91" + digits)
    elif field.id == "passport_no":
        code = _spoken_code(text)
        if not re.fullmatch(r"[A-Z][0-9]{7}", code):
            return _bad("passport")
        return Extraction(ok=True, value=code)
    elif field.id == "nationality" and _INDIAN & set(tokens(text)):
        return Extraction(ok=True, value="INDIAN")
    elif field.id.endswith("account_no"):
        # A bank account number is a text box on the slip, but it is digits only:
        # "એક બે ત્રણ…" must print as 123…, never as words. Indian banks use 9 to 18 digits.
        digits = collect_digits(text)
        if not digits.isdigit() or not 9 <= len(digits) <= 18:
            return _bad("account_no")
        return Extraction(ok=True, value=digits)
    else:  # FieldType.TEXT
        clean = re.sub(r"\s+", " ", text).strip()
        if _only_yes_no(clean):
            return _bad("empty")  # "હા" is not an address: ask for the value again
        if clean.isascii():
            return Extraction(ok=True, value=clean)
        if not any(_INDIC[0] <= ord(ch) <= _INDIC[1] for ch in clean):
            # Latin with accents, emoji, or another script: keep what can print.
            printable = plain_latin(to_ascii_digits(clean))
            if not printable:
                return _bad("empty")
            return Extraction(ok=True, value=printable, original=None if printable == clean else clean)
        # Gujarati or Hindi: the form is filled in English block capitals, like names.
        # The original stays for the read-back, so the customer hears what will print.
        latin = re.sub(r" +", " ", to_latin_caps(to_ascii_digits(clean))).strip()
        return Extraction(ok=True, value=latin, original=clean) if latin else _bad("empty")

    if r.ok:
        return Extraction(ok=True, value=r.value, warning=r.warning)
    return _bad(r.error or "invalid")
