"""How a value is spoken back, shown and masked.

* Mobile and PAN are confirmed character by character: the agent says each
  one and waits for a yes.
* Aadhaar is never said in full. The agent's words go to a speech provider
  and out of a loudspeaker in a bank branch, so it confirms the last four
  digits only. The checksum has already caught a misheard digit.
* Aadhaar and PAN are masked everywhere else: the API views,
  ``form_updates``, the read-back, the audit trail and the logs.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.agent.strings import loc, t
from app.forms.models import FieldDef, FieldType, FieldValue, Language
from app.language.dates import format_date_box, format_date_spoken
from app.language.digits import localize_digits, to_ascii_digits
from app.language.numbers import format_inr
from app.language.spelling import spoken_letters
from app.validators import mask_aadhaar, mask_pan

DIGIT_BY_DIGIT = {FieldType.MOBILE_IN, FieldType.PAN}
MASKED = {FieldType.AADHAAR, FieldType.PAN}


def mask_value(field: FieldDef | None, value: FieldValue) -> FieldValue:
    if field is None or not isinstance(value, str) or not value:
        return value
    if field.type is FieldType.AADHAAR:
        return mask_aadhaar(value)
    if field.type is FieldType.PAN:
        return mask_pan(value)
    return value


# Any separator a person or a read-back uses: "2345 1234 5679", "2345-1234-5679",
# "2345.1234.5679", "2345, 1234, 5679", and digit by digit "A B C D E 1 2 3 4 F".
_SEP = r"[\s\-.,]{0,3}"
_AADHAAR_LIKE = re.compile(rf"(?<!\d)(?:\d{_SEP}){{11}}\d(?!\d)")
_PAN_LIKE = re.compile(rf"(?<![A-Za-z0-9])(?:[A-Za-z]{_SEP}){{5}}(?:\d{_SEP}){{4}}[A-Za-z](?![A-Za-z0-9])")


def mask_text(text: str) -> str:
    """Mask Aadhaar-like and PAN-like runs in free text (transcripts, logs)."""
    text = to_ascii_digits(text)
    text = _AADHAAR_LIKE.sub(lambda m: mask_aadhaar(re.sub(r"\D", "", m.group())), text)
    return _PAN_LIKE.sub(lambda m: mask_pan(re.sub(r"[^A-Za-z0-9]", "", m.group()).upper()), text)


_DIGIT_FORMS = {str(d): f"[{d}{localize_digits(str(d), 'gu-IN')}{localize_digits(str(d), 'hi-IN')}]" for d in range(10)}


def redact_aadhaar(text: str, numbers: Iterable[str]) -> str:
    """Mask these Aadhaar numbers wherever they appear in the agent's words.

    The last line of defence before the text goes to a speech provider and a
    loudspeaker. It looks for the session's own numbers only, in any digit
    script and with any spacing, so an account number or a mobile number that
    the agent must read out is never touched.
    """
    for number in numbers:
        digits = re.sub(r"\D", "", to_ascii_digits(str(number)))
        if len(digits) != 12:
            continue
        pattern = _SEP.join(_DIGIT_FORMS[d] for d in digits)
        text = re.sub(rf"(?<!\d){pattern}(?!\d)", mask_aadhaar(digits), text)
    return text


MOBILE_GROUP = 5  # 98765, 43210: two halves are checked more easily than ten digits in a row
NUMBER_GROUP = 4
LONG_NUMBER_FROM = 6  # shorter than this it is a house number or a count, said as a number


def _long_number(value: str) -> bool:
    return value.isascii() and value.isdigit() and len(value) >= LONG_NUMBER_FROM


def in_groups(value: str, size: int, lang: Language) -> str:
    """Digits one by one, with a pause after every ``size`` of them: "9 8 7 6 5, 4 3 2 1 0"."""
    digits = [localize_digits(ch, lang) for ch in value]
    return ", ".join(" ".join(digits[i : i + size]) for i in range(0, len(digits), max(1, size)))


def heard_choice(field: FieldDef, text: str) -> str:
    """A choice as it is said on a call: its name, without the examples in brackets.

    "વ્યાવસાયિક (ડૉક્ટર, વકીલ)" on a screen tells what the choice covers. Said
    aloud to a computer engineer it sounds like "you are a doctor, a lawyer".
    """
    if field.type is not FieldType.ENUM:
        return text
    return re.sub(r"\s*\([^)]*\)", "", text).strip() or text


def spoken_value(field: FieldDef, value: FieldValue, lang: Language) -> str:
    """The value as the agent says it, in the session language."""
    if value is None:
        return ""
    if field.type is FieldType.DATE and isinstance(value, str):
        return format_date_spoken(value, lang)
    if field.type is FieldType.INR_AMOUNT and isinstance(value, int):
        return localize_digits(f"₹{format_inr(value)}", lang)
    if field.type is FieldType.ENUM and isinstance(value, str):
        return loc((field.options or {}).get(value), lang) or value
    if field.type is FieldType.BOOL:
        return t("yes" if value else "no", lang)
    if isinstance(value, str) and field.type in (FieldType.MOBILE_IN, FieldType.PINCODE):
        return localize_digits(value, lang)
    return str(value)


def display_value(field: FieldDef, value: FieldValue, lang: Language) -> str:
    """The value in the read-back: masked, dates as DD/MM/YYYY."""
    if value is None:
        return ""
    if field.type in MASKED:
        return str(mask_value(field, value))
    if field.type is FieldType.DATE and isinstance(value, str):
        return localize_digits(format_date_box(value), lang)
    return spoken_value(field, value, lang)


def confirmation_text(
    field: FieldDef, value: FieldValue, lang: Language, original: str | None = None, *, heard_only: bool = False
) -> str:
    """The question that reads one value back.

    ``heard_only`` is a phone call: nothing is seen, so a long number is said
    in groups with a pause between them, and an account number digit by digit.
    On a screen the digits are read as they stand, as before.
    """
    if field.type is FieldType.AADHAAR and isinstance(value, str):
        last4 = " ".join(localize_digits(ch, lang) for ch in value[-4:])
        return t("confirm_aadhaar_last4", lang, digits=last4)
    if field.type in DIGIT_BY_DIGIT and isinstance(value, str):
        group = MOBILE_GROUP if heard_only and field.type is FieldType.MOBILE_IN else len(value)
        return t("confirm_digits", lang, digits=in_groups(value, group, lang))
    if heard_only and field.type is FieldType.TEXT and isinstance(value, str) and not original and _long_number(value):
        # An account number. Said as one number it is "twelve thousand crore...": no one can check that.
        return t("confirm_digits", lang, digits=in_groups(value, NUMBER_GROUP, lang))
    if heard_only and field.id == "email" and isinstance(value, str) and "@" in value:
        # "RAMESH12@GMAIL.COM" cannot be checked by ear as one word.
        from app.language.email_speech import spoken_email

        return t("confirm_email_spoken", lang, address=spoken_email(value, lang.value))
    if heard_only and field.type is FieldType.NAME and isinstance(value, str):
        # On a call "RAMESH (રમેશ)" is heard as the name said twice: the caller learns
        # nothing about how it will be printed. The name once, then its spelling.
        letters = spoken_letters(value, lang.value)
        if letters:
            return t("confirm_name_spelled", lang, name=original or value, letters=letters)
    # Names, and free text turned into Latin capitals: say what will print, with the words the customer used.
    if field.type is FieldType.NAME or (field.type is FieldType.TEXT and original):
        shown = f"{value} ({original})" if original and original != value else str(value)
        if heard_only and original:
            shown = original  # the same sounds twice tell a listener nothing: their own words, once
        return t("confirm_name", lang, value=shown)
    shown = spoken_value(field, value, lang)
    return t("confirm_value", lang, value=heard_choice(field, shown) if heard_only else shown)


def options_text(field: FieldDef, lang: Language, *, heard_only: bool = False) -> str:
    """The choices of a box, in one line. On a call (``heard_only``) each by its name alone."""
    names = [loc(label, lang) for label in (field.options or {}).values()]
    return ", ".join(heard_choice(field, name) if heard_only else name for name in names)
