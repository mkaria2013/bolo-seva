"""Spoken digit strings: mobile numbers, Aadhaar, PIN codes (task B1.5).

    collect_digits("૯૮૭ ૬૫ ૪૩૨૧૦")       -> "9876543210"
    collect_digits("double nine eight") -> "998"
    parse_mobile("+91 98765 43210")     -> "9876543210"

People often say a mobile number in pairs ("અઠ્ઠાણું છોતેર ..."), so a number
word 10-99 gives its two digits. English "ninety eight" gives "98".
"""

from __future__ import annotations

import re

from app.language.normalize import fold, tokens
from app.language.numbers import WORD_VALUES

_REPEAT = {
    fold(w): n
    for words, n in ((("double", "ડબલ", "डबल"), 2), (("triple", "ટ્રિપલ", "ट्रिपल"), 3))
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
        elif tok in WORD_VALUES and WORD_VALUES[tok] < 100:
            value = WORD_VALUES[tok]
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
