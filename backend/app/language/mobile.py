"""Spoken digit strings: mobile numbers, Aadhaar, PIN codes.

    collect_digits("૯૮૭ ૬૫ ૪૩૨૧૦")       -> "9876543210"
    collect_digits("double nine eight") -> "998"
    parse_mobile("+91 98765 43210")     -> "9876543210"

People often say a mobile number in pairs ("અઠ્ઠાણું છોતેર ..."), so a number
word 10-99 gives its two digits. English "ninety eight" gives "98".
"""

from __future__ import annotations

import re

from app.language.normalize import fold, tokens
from app.language.numbers import WORD_VALUES, word_value

_REPEAT = {
    fold(w): n
    for words, n in (
        (("double", "ડબલ", "ડબ્બલ", "डबल"), 2),
        (("triple", "ટ્રિપલ", "ટ્રીપલ", "ત્રિપલ", "ट्रिपल", "ट्रीपल"), 3),
    )
    for w in words
}
_EN_TENS = {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"}


def collect_digits(text: str) -> str:
    out: list[str] = []
    repeat = 1
    toks = tokens(re.sub(r"(?<=\d)[\s\-]+(?=\d)", "", fold(text).replace("+", " ")))
    i = 0
    while i < len(toks):
        tok = toks[i]
        chunk: str | None = None
        if tok in _REPEAT:
            repeat = _REPEAT[tok]
            i += 1
            continue
        if tok.isdigit():
            chunk = tok
        elif (value := word_value(tok)) is not None and value < 100:
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if tok in _EN_TENS and nxt in WORD_VALUES and 1 <= WORD_VALUES[nxt] <= 9:
                value += WORD_VALUES[nxt]
                i += 1
            chunk = str(value)
        if chunk is not None:
            # "double nine" repeats the next digit, not the whole chunk
            out.append(chunk[0] * repeat + chunk[1:])
            repeat = 1
        i += 1
    return "".join(out)


def strip_mobile_prefix(digits: str) -> str:
    """Remove the country code 91 and the trunk prefix 0."""
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) == 13 and digits.startswith("091"):
        return digits[3:]
    if len(digits) == 11 and digits.startswith("0"):
        return digits[1:]
    return digits


def parse_mobile(text: str) -> str | None:
    """10 digits, or None. ``validators.validate_mobile`` does the final check."""
    digits = strip_mobile_prefix(collect_digits(text))
    return digits if len(digits) == 10 else None


def to_e164_digits(text: str, country_code: str = "91") -> str | None:
    """A mobile number as WhatsApp wants it: country code and number, digits only.

    ``"98765 43210"`` and ``"+91 98765-43210"`` both give ``"919876543210"``.
    None when the words do not hold a 10-digit Indian mobile number.
    """
    from app.validators.mobile_in import validate_mobile

    number = parse_mobile(text)
    if number is None or not validate_mobile(number).ok:
        return None
    return f"{country_code}{number}"
