"""Rule-based extraction: one value from one answer.

The state machine already knows which field it asked, so the field type picks
the parser. No model call is needed, and none is made. A model path (B6.1)
may come later, but it fills the same ``Extraction`` and never picks the field.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.agent.yesno import YesNo, read_yes_no, is_yes_or_no_word
from app.forms.models import FieldDef, FieldType, FieldValue
from app.language.address import normalize_address
from app.language.banks import match_bank
from app.language.codes import IFSC_FILLERS, PAN_FILLERS, read_code
from app.language.dates import DATE_TRAILERS, DateReading, is_number_token, parse_date_detail
from app.language.digits import to_ascii_digits
from app.language.email_speech import parse_spoken_email
from app.language.enum_match import match_enum, synonyms_for
from app.language.mobile import collect_digits, parse_mobile
from app.language.normalize import fold, tokens
from app.language.numbers import is_multiplier, parse_amount
from app.language.spelling import LETTERS
from app.language.translit import plain_latin, to_latin_caps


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
    (fold(p).split() for p in [
        "મારું નામ", "મારુ નામ", "મારૂં નામ", "એમનું નામ", "તેનું નામ", "નામ", "હું",
        "मेरा नाम", "उनका नाम", "इसका नाम", "नाम", "मैं",
        # Marathi: "माझे नाव सुप्रिया देशपांडे आहे", "मी सुप्रिया देशपांडे".
        "माझे नाव", "माझं नाव", "माझ नाव", "त्यांचे नाव", "त्यांचं नाव", "त्याचे नाव", "तिचे नाव", "नाव", "मी",
        "my name is", "the name is", "name is", "it is", "i am", "this is", "myself",
        # Typed in Latin letters, as on WhatsApp.
        "maru naam", "maru nam", "maaru naam", "maru name", "mera naam", "mera nam", "mera name", "naam",
    ]),
    key=len,
    reverse=True,
)
_NAME_SUFFIXES = {fold(s) for s in ["છે", "છું", "है", "हूँ", "हूं", "आहे"]}
# Latin sentence endings. Only after a prefix was cut: alone, "Hai" may be a name.
_LATIN_NAME_SUFFIXES = {"hai", "he", "che", "chhe", "chhu", "chu", "hoon", "hun", "hu"}
# "main Ramesh Patel hoon", "hu Ramesh Patel chhu": "I am ..." typed in Latin letters.
# The first word goes only together with the last one.
_LATIN_I_AM = (({"main", "mai", "mein"}, {"hoon", "hun", "hu", "hoo"}), ({"hu", "hun"}, {"chhu", "chu", "chhun"}))
# A polite or agreeing word before the name: "જી, મારું નામ ...", "हाँ जी रमेश".
_NAME_LEAD_INS = {
    fold(w) for w in ["જી", "હા", "હાં", "जी", "हाँ", "हां", "ji", "haan", "yes", "sir", "સાહેબ", "साहब", "हो", "होय"]
}
_NAME_PUNCT = " .,!?।"
# The word that says "name" or "surname", in any of the languages. What stands before it
# says whose name it is ("મારા પિતાનું", "my father's") and is never part of the name.
_NAME_LABELS = {
    fold(w)
    for w in [
        "નામ", "અટક", "સરનેમ", "ઉપનામ",
        "नाम", "उपनाम", "सरनेम", "नाव", "आडनाव",
        "name", "surname", "naam", "nam", "atak",
    ]
}
_NAME_LINKS = {"is", "છે", "है", "आहे"}  # "name is ...": between the label and the name
_NAME_LABEL_WITHIN = 6  # the label is looked for in the first words only: a name does not hold one


def clean_name_text(text: str) -> str:
    """The name without the sentence around it: "જી, મારું નામ રમેશ પટેલ છે" -> "રમેશ પટેલ"."""
    words = re.sub(r"\s+", " ", fold(text)).strip(_NAME_PUNCT).split(" ")
    keys = [w.strip(_NAME_PUNCT) for w in words]

    def cut(head: int, tail: int = 0) -> None:
        nonlocal words, keys
        words, keys = words[head : len(words) - tail], keys[head : len(keys) - tail]

    while len(keys) > 1 and keys[0] in _NAME_LEAD_INS and not all(k in _NAME_LEAD_INS for k in keys):
        # "જી. કે. પટેલ", "જી કે પટેલ": the initials G. K., not a polite word.
        if keys[0] in LETTERS and (words[0].endswith(".") or keys[1] in LETTERS):
            break
        if keys[1] in _NOT_NAME_WORDS:  # "Yes Bank" is a bank, not "yes" and a name
            break
        cut(1)
    had_prefix = False
    # "મારા પિતાનું નામ મહેશભાઈ છે", "મારી અટક પટેલ છે", "my father's name is Mahesh": whoever's
    # name or surname it is, the name starts after the word that says "name". Without this
    # the whole sentence was printed as the name ("MARI ATAK PATEL").
    for at in range(min(len(keys), _NAME_LABEL_WITHIN) - 1, -1, -1):
        if keys[at] in _NAME_LABELS and at + 1 < len(keys):
            rest = keys[at + 1 :]
            if rest[0] in _NAME_LINKS and len(rest) > 1:  # "name is Mahesh"
                rest = rest[1:]
            if all(k in _NAME_SUFFIXES or k in _LATIN_NAME_SUFFIXES for k in rest):
                break  # "મારું નામ છે": nothing follows that could be a name
            cut(len(keys) - len(rest))
            had_prefix = True
            break
    for prefix in _NAME_PREFIXES:
        if keys[: len(prefix)] == prefix and len(keys) > len(prefix):
            cut(len(prefix))
            had_prefix = True
            break
    if len(keys) > 1 and (keys[-1] in _NAME_SUFFIXES or (had_prefix and keys[-1] in _LATIN_NAME_SUFFIXES)):
        cut(0, 1)
    for first, last in _LATIN_I_AM:
        if len(keys) > 2 and keys[0] in first and keys[-1] in last:
            cut(1, 1)
            break
    return " ".join(words).strip(_NAME_PUNCT)


# Words that are never part of a person's name: a request or a form word.
_NOT_NAME_WORDS = {
    w for p in ["જોઈએ", "જોઇએ", "બેંક", "બેન્ક", "ખાતું", "ખાતુ", "ફોર્મ", "चाहिए", "बैंक", "खाता", "फॉर्म",
                "want", "need", "bank", "account", "form",
                "पाहिजे", "हवे", "हवं", "बँक", "बॅंक", "खाते", "खातं", "अर्ज"] for w in tokens(p)
}


_YEAR_BOX = ("annual", "yearly", "per_year", "year")
_MONTH_WORDS = {
    fold(w)
    for w in [
        "મહિને", "મહિનાના", "મહિનાનો", "મહિનાની", "મહિનામાં", "માસિક", "માસે",
        "महीने", "महीना", "माह", "मासिक", "माहवार", "महिन्याला", "दरमहा",
        "monthly", "month", "mahine", "mahina", "pm",
    ]
}


def _asks_for_a_year(field: FieldDef) -> bool:
    """A box for an amount over a year: "annual_income", "Yearly income"."""
    label = (field.label.en or "").lower()
    return any(mark in field.id for mark in _YEAR_BOX) or "annual" in label or "year" in label


def _says_a_month(text: str) -> bool:
    said = set(tokens(text))
    return bool(said & _MONTH_WORDS) or "per month" in fold(text) or "a month" in fold(text)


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
    if "bank" in field.id and "branch" not in field.id:
        # A bank's name is English words said in Gujarati or Hindi: a known bank
        # prints with its official name, not letter by letter ("STET BENK OF INDIYA").
        official = match_bank(text)
        if official and not (field.max_chars and len(official) > field.max_chars):
            said = re.sub(r"\s+", " ", text).strip()
            return Extraction(ok=True, value=official, original=None if said.isascii() else said)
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
    if field.max_chars and len(latin) > field.max_chars and not field.render.wrap_to:
        # A name that goes on to more lines is measured against all of them, by the caller.
        return _bad("name_too_long")
    # Keep the name as written in Gujarati or Hindi, for the read-back.
    return Extraction(ok=True, value=latin, original=None if original.isascii() else original)


def _is_dob(field: FieldDef) -> bool:
    return "dob" in field.id or "birth" in field.label.en.lower()


_TODAY_WORDS = {"આજે", "આજ", "आज", "today"}


def _cuts_a_number(words: list[str], start: int, end: int) -> bool:
    """True if the words ``start:end`` may hold only a part of a spoken number.

    "પાંચ મે બે હજાર ચૌદ": the window "પાંચ મે બે હજાર" is a date too, in the wrong
    year. A window is trusted when no number stands beside it, and when a year
    said in words is followed by nothing or by a sentence word ("છે", "ના રોજ").
    """
    before = tokens(words[start - 1])[-1:] if start else []
    after = tokens(words[end])[:1] if end < len(words) else []
    if any(is_number_token(t) or is_multiplier(t) for t in before + after):
        return True
    last = tokens(words[end - 1])[-1:]
    year_in_digits = bool(last) and any(ch.isdigit() for ch in last[0])
    return bool(after) and not year_in_digits and after[0] not in DATE_TRAILERS


def _date_in_sentence(text: str, today: dt.date) -> DateReading | None:
    """ "મારી જન્મ તારીખ 17/04/1991 છે": the one date among the words, or None if
    no window of 1-4 words is a date, or two different dates are said."""
    words = text.split()
    found: dict[dt.date, DateReading] = {}
    for size in (4, 3, 2, 1):
        for i in range(len(words) - size + 1):
            reading = parse_date_detail(" ".join(words[i : i + size]), today)
            if reading.date is not None and not _cuts_a_number(words, i, i + size):
                found[reading.date] = reading
        if found:
            break
    return next(iter(found.values())) if len(found) == 1 else None


def _date(field: FieldDef, text: str, today: dt.date) -> Extraction:
    dob = _is_dob(field)
    reading = parse_date_detail(text, today)
    day, error = reading.date, reading.error
    if day is None and not dob and _TODAY_WORDS & set(tokens(text)):
        day, error = today, None  # a slip's date: "આજે"
        reading = DateReading(today)
    if day is None:
        reading = _date_in_sentence(text, today) or reading
        day = reading.date
    if day is None:
        return _bad(error or "date_format")
    # "17/04/26": the century is a guess (2026 or 1926), so the customer must confirm it.
    warning = "two_digit_year" if reading.two_digit_year else None
    if not dob:
        # A slip or declaration date is about today: a month ahead at most, a year back at most.
        if day > today + dt.timedelta(days=31):
            return _bad("date_future")
        if day < today - dt.timedelta(days=366):
            return _bad("date_too_old")
    result = validate_date(day, today=today, is_dob=dob, allow_future=not dob)
    if not result.ok:
        return _bad(result.error or "date_invalid")
    return Extraction(ok=True, value=result.value, warning=warning)


def _is_address_line(field: FieldDef) -> bool:
    """A street-address box ("Current address", "perm_line_2"), not a city or country box."""
    return "address" in field.label.en.lower() or re.search(r"(^|_)line_?\d", field.id) is not None


def _surname(values: Mapping[str, FieldValue]) -> str | None:
    for key in ("last_name", "surname", "full_name"):
        v = values.get(key)
        if isinstance(v, str) and v.strip():
            return v.split()[-1]
    return None


def band_for(options: Iterable[str], amount: int) -> str | None:
    """The option whose range holds the amount. An option code is "band_<low>_<high>",
    both in rupees and inclusive; an empty high has no top: "band_1500001_"."""
    for code in options:
        kind, _, rest = code.partition("_")
        low, _, high = rest.partition("_")
        if kind != "band" or not low.isdigit() or not (high.isdigit() or high == ""):
            continue
        if int(low) <= amount and (high == "" or amount <= int(high)):
            return code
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
        if not r.ok and any(is_multiplier(tok) for tok in tokens(text)):
            # "ત્રણ લાખ ચોસઠ હજાર એક": the PIN said as one number, 3,64,001.
            whole = parse_amount(text)
            r = validate_pincode(str(whole)) if whole is not None else r
    elif t is FieldType.PAN:
        r = validate_pan(read_code(text, PAN_FILLERS), _surname(values))
    elif t is FieldType.IFSC:
        r = validate_ifsc(read_code(text, IFSC_FILLERS))
    elif t is FieldType.INR_AMOUNT:
        amount = parse_amount(text)
        if amount is None:
            return _bad("amount")
        if _asks_for_a_year(field) and _says_a_month(text):
            # "મહિને દસ હજાર મળે છે" in the yearly-income box was printed as ₹10,000 a year.
            # The amount for the year is twelve times that, and the agent says so before the yes.
            return Extraction(ok=True, value=amount * 12, warning="monthly_amount")
        return Extraction(ok=True, value=amount)
    elif t is FieldType.ENUM:
        options = field.options or {}
        if options and all(code.startswith("band_") for code in options) and (said := parse_amount(text)) is not None:
            # An income in ranges: "પાંચ લાખ" ticks the range that holds it.
            if _asks_for_a_year(field) and _says_a_month(text):
                said *= 12
            if (band := band_for(options, said)) is not None:
                return Extraction(ok=True, value=band)
        code = match_enum(text, options, synonyms_for(field.id, list(options)))
        return Extraction(ok=True, value=code) if code else _bad("enum_no_match")
    elif t is FieldType.BOOL:
        yn = read_yes_no(text)
        if yn is YesNo.UNCLEAR:
            return _bad("yes_no")
        return Extraction(ok=True, value=yn is YesNo.YES)
    elif field.id == "email":
        # What speech-to-text really writes ("મારું ઈમેલ રમેશ પટેલ 123@gmail.com છે.") is read by
        # the same reader as the "where shall I send it" question. This box had its own, older
        # reader, which took none of those forms: on a call an address was never understood.
        heard = parse_spoken_email(text)
        if heard:
            return Extraction(ok=True, value=heard.upper())
        # "ramesh dot patel at gmail dot com", "રમેશ એટ જીમેલ ડોટ કોમ" (the read-back shows it).
        said = " " + fold(to_ascii_digits(text)) + " "
        for word, sign in (
            (" at the rate ", "@"), (" at ", "@"), (" એટ ", "@"), (" एट ", "@"), (" dot ", "."), (" ડોટ ", "."), (" डॉट ", "."),
            # Marathi writes the English "at" as "ॲट" (also typed "अॅट").
            (" ॲट द रेट ", "@"), (" अॅट द रेट ", "@"), (" ॲट ", "@"), (" अॅट ", "@"),
        ):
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
        code = read_code(text)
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
        # Speech-to-text ends what it heard with a full stop ("રાજકોટ મુખ્ય શાખા।"). It is never part
        # of the value: "RAJKOT MUKHYA SHAKHA." did not fit a 20-letter branch box.
        clean = clean.rstrip("।॥ ").strip() or clean
        if not clean.isascii():
            clean = clean.rstrip(". ").strip() or clean
        said = clean
        if _is_address_line(field):
            # Speech-to-text ends what it heard with a full stop ("... સરદારનગર।"): not part of an address.
            clean = clean.strip().rstrip("।॥.").strip() or clean
            # "બાર શાંતિનગર" prints as 12 SHANTINAGAR, "એ ચાર" as A 4, and the
            # sentence around the address ("મારું સરનામું ... છે") is not printed.
            clean = normalize_address(clean) or clean
        if clean.isascii():
            return Extraction(ok=True, value=clean, original=None if said.isascii() else said)
        if not any(_INDIC[0] <= ord(ch) <= _INDIC[1] for ch in clean):
            # Latin with accents, emoji, or another script: keep what can print.
            printable = plain_latin(to_ascii_digits(clean))
            if not printable:
                return _bad("empty")
            return Extraction(ok=True, value=printable, original=None if printable == clean else clean)
        # Gujarati or Hindi: the form is filled in English block capitals, like names.
        # The original stays for the read-back, so the customer hears what will print.
        latin = re.sub(r" +", " ", to_latin_caps(to_ascii_digits(clean))).strip()
        return Extraction(ok=True, value=latin, original=said) if latin else _bad("empty")

    if r.ok:
        return Extraction(ok=True, value=r.value, warning=r.warning)
    return _bad(r.error or "invalid")
