"""Spoken amounts in Gujarati, Hindi and English (task B1.4).

    parse_amount("દોઢ લાખ")          -> 150000
    parse_amount("ढाई लाख")          -> 250000
    parse_amount("સાડા ત્રણ હજાર")    -> 3500
    parse_amount("1,50,000")          -> 150000
    parse_amount("one lakh fifty thousand") -> 150000

The arithmetic uses ``Fraction``, so "સવા લાખ" is exactly 125000. Words that
are not numbers are ignored ("આવક દોઢ લાખ છે" works). Two numbers next to each
other with no multiplier between them are ambiguous, so the result is None and
the agent asks again. The one exception is English "twenty five".
"""

from __future__ import annotations

import re
from fractions import Fraction

from app.language.normalize import fold, tokens
from app.language.number_words import (
    CURRENCY_WORDS,
    EN_NUMBERS,
    FILLER_WORDS,
    FRACTION_MODIFIERS,
    FRACTION_VALUES,
    GU_HUNDREDS_SUFFIX,
    GU_NUMBERS,
    HI_HUNDREDS_SUFFIX,
    HI_NUMBERS,
    HUNDRED_WORDS,
    MULTIPLIERS,
    SPECIAL_HUNDREDS,
)

_NUMBER_RE = re.compile(r"^\d+(\.\d+)?$")

WORD_VALUES: dict[str, int] = {
    fold(k): v for table in (GU_NUMBERS, HI_NUMBERS, EN_NUMBERS) for k, v in table.items()
}
_MULT = {fold(k): v for k, v in MULTIPLIERS.items()}
# "50k", "50 K": thousands, as people type them. Without this "50k" was read as 50.
_MULT.setdefault("k", 1000)
# A minus sign or word: an amount on a bank form is never negative, so refuse it.
_NEGATIVE = re.compile(r"(?:^|[\s(])[-−–]\s*\d|(?<![a-z])(?:minus|માઇનસ|माइनस)", re.IGNORECASE)
_HUNDRED = {fold(k) for k in HUNDRED_WORDS}
_FRAC_VALUE = {fold(k): Fraction(*v) for k, v in FRACTION_VALUES.items()}
_FRAC_MOD = {
    fold(k): (Fraction(*off), Fraction(*alone) if alone else None)
    for k, (off, alone) in FRACTION_MODIFIERS.items()
}
_SPECIAL_HUNDREDS = {fold(k): v for k, v in SPECIAL_HUNDREDS.items()}
_CURRENCY = {fold(k) for k in CURRENCY_WORDS}
_FILLER = {fold(k) for k in FILLER_WORDS}
_HUNDRED_SUFFIXES = (fold(GU_HUNDREDS_SUFFIX), fold(HI_HUNDREDS_SUFFIX))


def word_value(token: str) -> int | None:
    """The value of one folded number word, or None."""
    return WORD_VALUES.get(token)


def _hundreds_compound(token: str) -> int | None:
    """Gujarati "પાંચસો" -> 500, "ઓગણીસો" -> 1900, "બસો" -> 200."""
    if token in _SPECIAL_HUNDREDS:
        return _SPECIAL_HUNDREDS[token]
    for suffix in _HUNDRED_SUFFIXES:
        if token.endswith(suffix) and len(token) > len(suffix):
            head = token[: -len(suffix)]
            value = WORD_VALUES.get(head)
            if value is None:
                # "ઓગણીસો" = "ઓગણીસ" + "સો": the two words share the "સ".
                value = WORD_VALUES.get(head + suffix[0])
            if value is not None and 0 < value < 100:
                return value * 100
    return None


def _prepare(text: str) -> list[str]:
    text = text.replace("₹", " ₹ ")
    text = re.sub(r"(?<=\d),(?=\d)", "", fold(text))
    # "5લાખ" -> "5 લાખ", "રૂ.500" -> "રૂ. 500"
    text = re.sub(r"(\d)(?=[^\d\s.,])", r"\1 ", text)
    text = re.sub(r"(?<=[^\d\s.,])(\d)", r" \1", text)
    return tokens(text)


def parse_amount(text: str) -> int | None:
    if _NEGATIVE.search(text):
        return None
    total = Fraction(0)
    current: Fraction | None = None  # the part below the next multiplier
    pending_mod: tuple[Fraction, Fraction | None] | None = None
    last_plain: int | None = None  # the last plain number, for "twenty five"
    seen = False

    def add_number(value: Fraction, plain: int | None) -> bool:
        nonlocal current, pending_mod, last_plain, seen
        if pending_mod is not None:
            value = value + pending_mod[0]
            pending_mod = None
            plain = None
        if current is not None and last_plain is not None:
            # "twenty five": a round ten followed by a unit
            if plain is not None and last_plain % 10 == 0 and 20 <= last_plain <= 90 and 1 <= plain <= 9:
                current += value
                last_plain = None
                return True
            return False  # two numbers side by side: ambiguous
        current = (current or 0) + value
        last_plain = plain
        seen = True
        return True

    for tok in _prepare(text):
        if tok in _CURRENCY or tok in _FILLER:
            continue
        if _NUMBER_RE.match(tok):
            value = Fraction(tok)
            plain = int(tok) if value.denominator == 1 else None
            if not add_number(value, plain):
                return None
        elif tok in WORD_VALUES:
            if not add_number(Fraction(WORD_VALUES[tok]), WORD_VALUES[tok]):
                return None
        elif tok in _FRAC_VALUE:
            if pending_mod is not None or (current is not None and last_plain is not None):
                return None
            current = (current or 0) + _FRAC_VALUE[tok]
            last_plain = None
            seen = True
        elif tok in _FRAC_MOD:
            if pending_mod is not None:
                return None
            pending_mod = _FRAC_MOD[tok]
        elif tok == "half":
            current = (current or 0) + Fraction(1, 2)
            last_plain = None
            seen = True
        elif (hundreds := _hundreds_compound(tok)) is not None:
            if not add_number(Fraction(hundreds), None):
                return None
            last_plain = None
        elif tok in _HUNDRED:
            base = _resolve_alone(pending_mod, current)
            if base is None:
                return None
            pending_mod = None
            current = base * 100
            last_plain = None
            seen = True
        elif tok in _MULT:
            base = _resolve_alone(pending_mod, current)
            if base is None:
                return None
            pending_mod = None
            total += base * _MULT[tok]
            current = None
            last_plain = None
            seen = True
        # any other word is context ("આવક", "છે", "my", "income") and is ignored

    if pending_mod is not None or not seen:
        return None
    total += current or 0
    if total.denominator != 1 or total < 0:
        return None
    return int(total)


def _resolve_alone(
    pending_mod: tuple[Fraction, Fraction | None] | None, current: Fraction | None
) -> Fraction | None:
    """The number in front of a multiplier. "સવા લાખ": a modifier alone is 1¼."""
    if pending_mod is not None:
        return pending_mod[1]  # None for "સાડા લાખ", which is not valid
    return current if current is not None else Fraction(1)


def format_inr(value: int) -> str:
    """Indian digit grouping: 150000 -> "1,50,000"."""
    s = str(abs(value))
    if len(s) <= 3:
        out = s
    else:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        out = ",".join(groups + [tail])
    return ("-" if value < 0 else "") + out
