"""A code said aloud: a PAN, an IFSC code, a passport number.

    read_code("એ બી સી પી ડી એક બે ત્રણ ચાર ઈ")        -> "ABCPD1234E"
    read_code("F D R L triple zero one nine two eight") -> "FDRL0001928"
    read_code("IFSC code is CNRB0002345", IFSC_FILLERS) -> "CNRB0002345"

People read a code one letter and one digit at a time, with the letter names
of English ("એ", "બી", "एस") and the digits in their own language. This reader
is for code fields only: in any other answer "એ" and "કે" are ordinary words.

It never guesses. A word that is neither a letter name, a digit word nor a
listed filler stays in the result (Latin) or is dropped (Gujarati, Hindi
sentence words such as "છે"); the validator then checks the exact format, so a
wrong reading is refused, not printed.
"""

from __future__ import annotations

from collections.abc import Collection

from app.language.normalize import fold, tokens
from app.language.numbers import word_value
from app.language.spelling import LETTERS

_REPEAT = {
    fold(w): n
    for words, n in (
        (("double", "ડબલ", "ડબ્બલ", "डबल"), 2),
        (("triple", "ટ્રિપલ", "ટ્રીપલ", "ત્રિપલ", "ट्रिपल", "ट्रीपल"), 3),
    )
    for w in words
}

_EN_TENS = {"twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"}

# Words around the code that are not part of it. Latin words must be listed:
# an unlisted one stays in the code and the format check refuses the answer.
_COMMON_FILLERS = [
    "my", "is", "the", "it", "its", "number", "no", "code", "card", "of", "and",
    "નંબર", "કોડ", "કાર્ડ", "नंबर", "कोड", "कार्ड", "क्रमांक",
]
PAN_FILLERS = frozenset(fold(w) for w in [*_COMMON_FILLERS, "pan", "પાન", "પેન", "पैन", "पेन", "पॅन"])
IFSC_FILLERS = frozenset(
    fold(w) for w in [*_COMMON_FILLERS, "ifsc", "ifs", "bank", "branch", "આઈએફએસસી", "આઇએફએસસી", "आईएफएससी", "आयएफएससी"]
)


def read_code(text: str, fillers: Collection[str] = ()) -> str:
    """The letters and digits of a spoken code, in Latin capitals and ASCII digits."""
    out: list[str] = []
    repeat = 1
    toks = tokens(text.replace("-", " ").replace(".", " "))
    skip = False
    for i, tok in enumerate(toks):
        if skip:
            skip = False
            continue
        if tok in _REPEAT:
            repeat = _REPEAT[tok]
            continue
        if tok in fillers:
            continue
        letter = LETTERS.get(tok)
        value = None if letter else word_value(tok)
        if letter:
            piece = letter
        elif value is not None and value < 100:
            unit = word_value(toks[i + 1]) if tok in _EN_TENS and i + 1 < len(toks) else None
            if unit is not None and 1 <= unit <= 9 and toks[i + 1] not in LETTERS:
                value, skip = value + unit, True  # English "ninety eight" is 98, not 90 8
            piece = str(value)  # "શૂન્ય" -> 0, and a pair said as one number: "બાર" -> 12
        elif tok.isascii() and tok.isalnum():
            piece = tok.upper()  # already letters and digits: "SBIN", "0001234", "abcpe"
        else:
            continue  # a sentence word in Gujarati or Hindi: "છે", "મારો"
        out.append(piece[0] * repeat + piece[1:])  # "double six" repeats the next sign
        repeat = 1
    return "".join(out)
