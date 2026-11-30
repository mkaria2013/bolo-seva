"""Rule-based extraction: one value from one answer (task B3.2).

The state machine already knows which field it asked, so the field type picks
the parser. No model call is needed, and none is made. A model path (B6.1)
may come later, but it fills the same ``Extraction`` and never picks the field.
"""

from __future__ import annotations

import datetime as dt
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
from app.language.translit import plain_latin, to_latin_caps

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


def _date(field: FieldDef, text: str, today: dt.date) -> Extraction:
    day, error = parse_date(text, today)
    if day is None:
        return _bad(error or "date_format")
    result = validate_date(day, today=today, is_dob=_is_dob(field))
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
    today = today or dt.date.today()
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
        r = validate_pan(re.sub(r"[^0-9A-Za-z]", "", to_ascii_digits(text)), _surname(values))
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
