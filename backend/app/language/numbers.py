"""Spoken amounts in Gujarati, Hindi, Marathi and English.

    parse_amount("દોઢ લાખ")          -> 150000
    parse_amount("ढाई लाख")          -> 250000
    parse_amount("अडीच लाख")         -> 250000
    parse_amount("साडेतीन हजार")      -> 3500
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
    BEFORE_BARE_MULTIPLIER,
    JOINED_FRACTION_PREFIXES,
    MR_HUNDREDS_SUFFIX,
    MR_NUMBERS,
    MULTIPLIERS,
    ROMAN_HUNDRED_WORDS,
    ROMAN_NUMBERS,
    SPECIAL_HUNDREDS,
)

_NUMBER_RE = re.compile(r"^\d+(\.\d+)?$")

WORD_VALUES: dict[str, int] = {
    fold(k): v for table in (GU_NUMBERS, HI_NUMBERS, MR_NUMBERS, EN_NUMBERS) for k, v in table.items()
}

# One number word has many spellings: "વીસ"/"વીશ", "ચાલીસ"/"ચાળીસ", "પચ્ચીસ"/"પચીસ",
# "એકાણું"/"એકાણુ", "बाईस"/"बाइस". The loose key drops what does not change the
# word: vowel length, a doubled consonant, શ for સ, ળ for લ, a final anusvara.
_LOOSE = str.maketrans({
    "ી": "િ", "ૂ": "ુ", "ઈ": "ઇ", "ઊ": "ઉ", "શ": "સ", "ળ": "લ",
    "ी": "ि", "ू": "ु", "ई": "इ", "ऊ": "उ",
})
_DOUBLED = re.compile(r"(.)[્्]\1")
_ASPIRATED_PAIR = re.compile(r"[ટट][્्](?=[ઠठ])|[ચच][્्](?=[છछ])")


def loose_key(token: str) -> str:
    """The spelling-tolerant form of a Gujarati or Hindi number word."""
    key = _ASPIRATED_PAIR.sub("", _DOUBLED.sub(r"\1", token.translate(_LOOSE)))
    return key[:-1] if len(key) > 2 and key[-1] in "ંं" else key


def _loose_table() -> dict[str, int]:
    """Loose key -> value. A key two different numbers share is left out: never guess."""
    out: dict[str, int] = {}
    clash: set[str] = set()
    for word, value in WORD_VALUES.items():
        if word.isascii():
            continue
        key = loose_key(word)
        if out.setdefault(key, value) != value or WORD_VALUES.get(key, value) != value:
            clash.add(key)
    return {k: v for k, v in out.items() if k not in clash}


_LOOSE_VALUES = _loose_table()
_ROMAN = {fold(k): v for k, v in ROMAN_NUMBERS.items()}
_ROMAN_HUNDRED = {fold(k) for k in ROMAN_HUNDRED_WORDS}
_BEFORE_BARE = {fold(k) for k in BEFORE_BARE_MULTIPLIER}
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
_HUNDRED_SUFFIXES = (fold(GU_HUNDREDS_SUFFIX), fold(HI_HUNDREDS_SUFFIX), fold(MR_HUNDREDS_SUFFIX))
_JOINED_FRACTIONS = tuple(fold(p) for p in JOINED_FRACTION_PREFIXES)


def word_value(token: str) -> int | None:
    """The value of one folded number word, or None. A Gujarati or Hindi word
    may be spelled loosely (see ``loose_key``); an English one must be exact."""
    value = WORD_VALUES.get(token)
    if value is None and token and not token.isascii():
        value = _LOOSE_VALUES.get(loose_key(token))
    return value


def _hundreds_compound(token: str) -> int | None:
    """Gujarati "પાંચસો" -> 500, "ઓગણીસો" -> 1900, "બસો" -> 200."""
    if token in _SPECIAL_HUNDREDS:
        return _SPECIAL_HUNDREDS[token]
    for suffix in _HUNDRED_SUFFIXES:
        if token.endswith(suffix) and len(token) > len(suffix):
            head = token[: -len(suffix)]
            value = word_value(head)
            if value is None:
                # "ઓગણીસો" = "ઓગણીસ" + "સો": the two words share the "સ".
                value = word_value(head + suffix[0])
            if value is not None and 0 < value < 100:
                return value * 100
    return None


hundreds_compound = _hundreds_compound  # the date and address readers use it too


def is_multiplier(token: str) -> bool:
    """A folded "hundred", "thousand", "lakh" or "crore" word, in any of the languages."""
    return token in _HUNDRED or token in _MULT


def _prepare(text: str) -> list[str]:
    text = text.replace("₹", " ₹ ")
    text = re.sub(r"(?<=\d),(?=\d)", "", fold(text))
    # "5લાખ" -> "5 લાખ", "રૂ.500" -> "રૂ. 500"
    text = re.sub(r"(\d)(?=[^\d\s.,])", r"\1 ", text)
    text = re.sub(r"(?<=[^\d\s.,])(\d)", r" \1", text)
    out: list[str] = []
    for tok in tokens(text):
        out.extend(_split_joined_fraction(tok))
    return out


def _split_joined_fraction(tok: str) -> list[str]:
    """Marathi "साडेतीन" -> ["साडे", "तीन"]; any other word comes back as it is.

    Only a word that is not a number by itself and whose second part is a
    number word is split, so no existing reading changes.
    """
    if tok.isascii() or word_value(tok) is not None:
        return [tok]
    for prefix in _JOINED_FRACTIONS:
        rest = tok[len(prefix):]
        if tok.startswith(prefix) and rest and word_value(rest) is not None:
            return [prefix, rest]
    return [tok]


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

    toks = _prepare(text)
    prev_roman = False  # the token before this one was a number in Latin letters
    for i, tok in enumerate(toks):
        if tok in _CURRENCY or tok in _FILLER:
            continue
        after_roman, prev_roman = prev_roman, False
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if after_roman and tok in _ROMAN_HUNDRED:
            tok = "hundred"  # "panch so", "teen sau": a hundred only right after such a number
        if _NUMBER_RE.match(tok):
            value = Fraction(tok)
            plain = int(tok) if value.denominator == 1 else None
            if not add_number(value, plain):
                return None
        elif (known := word_value(tok)) is not None:
            if not add_number(Fraction(known), known):
                return None
        elif (
            tok in _ROMAN and nxt is not None and (nxt in _MULT or nxt in _ROMAN_HUNDRED)
            and (tok, nxt) != ("do", "so")  # "I do so": English, not two hundred
        ):
            # "do lakh", "pachas hajar": a number in Latin letters, sure only before a multiplier.
            if not add_number(Fraction(_ROMAN[tok]), None):
                return None
            prev_roman = True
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
            before = toks[i - 1] if i else ""
            if (
                current is None and pending_mod is None and before.isascii() and before.isalpha()
                and before not in _BEFORE_BARE and before not in _CURRENCY and before not in _FILLER
                and before not in _MULT
            ):
                # "pachattar hajar": an unknown Latin word where the number belongs.
                # Reading it as "one thousand" would print a wrong amount.
                return None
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
