"""How a value is spoken back, shown and masked (task B3.6).

* Mobile, Aadhaar and PAN are confirmed digit by digit: the agent says each
  character and waits for a yes.
* Aadhaar and PAN are masked everywhere outside the confirmation: the API
  views, ``form_updates``, the read-back, the audit trail and the logs.
"""

from __future__ import annotations

import re

from app.agent.strings import loc, t
from app.forms.models import FieldDef, FieldType, FieldValue, Language
from app.language.dates import format_date_box, format_date_spoken
from app.language.digits import localize_digits, to_ascii_digits
from app.language.numbers import format_inr
from app.validators import mask_aadhaar, mask_pan

DIGIT_BY_DIGIT = {FieldType.MOBILE_IN, FieldType.AADHAAR, FieldType.PAN}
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
    field: FieldDef, value: FieldValue, lang: Language, original: str | None = None
) -> str:
    if field.type in DIGIT_BY_DIGIT and isinstance(value, str):
        digits = " ".join(localize_digits(ch, lang) for ch in value)
        return t("confirm_digits", lang, digits=digits)
    # Names, and free text turned into Latin capitals: say what will print, with the words the customer used.
    if field.type is FieldType.NAME or (field.type is FieldType.TEXT and original):
        shown = f"{value} ({original})" if original and original != value else str(value)
        return t("confirm_name", lang, value=shown)
    return t("confirm_value", lang, value=spoken_value(field, value, lang))


def options_text(field: FieldDef, lang: Language) -> str:
    return ", ".join(loc(label, lang) for label in (field.options or {}).values())
