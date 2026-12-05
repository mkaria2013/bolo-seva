"""A spoken address: the house number as digits, the block letter as a letter.

    normalize_address("બાર શાંતિનગર સોસાયટી")       -> "12 શાંતિનગર સોસાયટી"
    normalize_address("ફ્લેટ નંબર ત્રણસો બે")         -> "ફ્લેટ નંબર 302"
    normalize_address("બી એકસો એક, ગોકુલધામ")        -> "B 101, ગોકુલધામ"
    normalize_address("flat three zero two, Shivam") -> "flat 302, Shivam"
    normalize_address("મારું સરનામું ... છે")         -> "..."

The text stays in the customer's script; the caller transliterates it. Only
the number words and letter names change.

A number word is also an ordinary word or a part of a place name ("બાર",
"ચાર રસ્તા", "Seven Hills"), so it becomes digits only where a house, flat or
plot number stands:

* at the very start of the address;
* right after a word that introduces a number ("નંબર", "flat", "મકાન", "plot");
* right after a block letter ("બી એકસો એક").

and never in front of a landmark word ("ચાર રસ્તા", "ત્રણ દરવાજા", "પાંચ બત્તી").
A letter name is a letter only right before a number ("એ ચાર" -> A 4), right
after "block"/"wing", or, for B, C, D, F and H, right after a number ("12 બી").
"""

from __future__ import annotations

from app.language.digits import to_ascii_digits
from app.language.normalize import fold
from app.language.numbers import hundreds_compound, is_multiplier, parse_amount, word_value
from app.language.spelling import LETTERS

_PUNCT = ",.;:"


def _folded(words: list[str]) -> set[str]:
    return {fold(w) for w in words}


# The words that say "a number follows" without doubt.
_NUMBER_WORDS = _folded(["નંબર", "નં", "नंबर", "नम्बर", "नं", "number", "no", "num", "क्रमांक", "क्र"])
# Words a house, flat or plot number follows. After these a landmark word still
# blocks the reading ("ઘર ચાર રસ્તા પાસે").
_INTRODUCERS = _NUMBER_WORDS | _folded([
    "ફ્લેટ", "फ्लैट", "flat", "પ્લોટ", "प्लॉट", "प्लाट", "plot", "બ્લોક", "ब्लॉक", "ब्लाक", "block",
    "ઘર", "घर", "મકાન", "मकान", "house", "રૂમ", "रूम", "room", "દુકાન", "दुकान", "shop",
    "સેક્ટર", "सेक्टर", "sector", "વોર્ડ", "वार्ड", "ward", "ગલી", "गली", "gali", "lane",
    "ટાવર", "टावर", "tower", "વિંગ", "विंग", "wing", "ફેઝ", "फेज", "phase",
    "બંગલો", "बंगला", "bungalow", "ક્વાર્ટર", "क्वार्टर", "quarter", "સર્વે", "survey",
    # Marathi spellings and words: "फ्लॅट नंबर", "खोली", "गल्ली", "सर्व्हे नंबर", "गट नंबर".
    "फ्लॅट", "खोली", "गल्ली", "वॉर्ड", "बंगलो", "सर्व्हे", "गट", "टॉवर",
])
# After these a lone letter name is a block letter even with no number behind it.
_LETTER_INTRODUCERS = _folded([
    "બ્લોક", "ब्लॉक", "ब्लाक", "block", "વિંગ", "विंग", "wing", "ટાવર", "टावर", "tower",
    "ફેઝ", "फेज", "phase", "સેક્ટર", "सेक्टर", "sector",
])
# A number word before one of these is a place name, not a house number.
_LANDMARKS = _folded([
    "રસ્તા", "રસ્તે", "રસ્તો", "दरवाजा", "દરવાજા", "દરવાજે", "બત્તી", "बत्ती", "બંગલા", "बंगला",
    "હાટડી", "કુવા", "કૂવા", "પીપળા", "ધામ", "धाम", "रास्ता", "रास्ते", "खंभा", "मूर्ति",
    "એસોસિએશન", "કાઉન્સિલ", "association", "council",  # "બાર એસોસિએશન": the Bar, not 12
    # Marathi place names that start with a number: "सात रस्ता", "तीन हात नाका",
    # "पाच पाखाडी", "पाच कंदील", "तीन बत्ती" ("बत्ती" is above).
    "रस्ता", "रस्ते", "हात", "नाका", "पाखाडी", "कंदील", "बंगले",
    "rasta", "darwaja", "batti", "bungalows", "hills", "seas", "star", "stars", "square",
    "wells", "ways", "roads", "islands", "sisters", "wonders", "leaves", "elms", "oaks", "world",
])
# "oh" and "a" are number words to the amount parser; in an address they are words.
_NOT_NUMBERS = {"oh", "a"}
# "નવ" is nine, and also "new" in a place name ("નવ જીવન સોસાયટી"): at the start
# of an address it is a number only with a comma after it.
_NEEDS_COMMA = _folded(["નવ"])
# Letter names said in Gujarati or Hindi: "એ", "બી", "सी". A Latin letter is already a letter.
_LETTER_NAMES = {name: letter for name, letter in LETTERS.items() if not name.isascii()}
# After a number only these are read as a letter: "એ", "કે", "જે", "ઓ", "ઈ" are
# also everyday words ("12 એ" may be "12, that ...").
_SAFE_AFTER_NUMBER = set("BCDFH")
# Hindi "के" ("of") is K only at the start or after an introducer.
_HINDI_KE = fold("के")

_FRAME_PREFIXES = sorted(
    (fold(p).split() for p in [
        "મારું સરનામું", "મારુ સરનામુ", "મારું સરનામુ", "મારુ સરનામું", "મારું એડ્રેસ", "મારુ એડ્રેસ",
        "સરનામું", "સરનામુ", "એડ્રેસ", "मेरा पता", "मेरा एड्रेस", "पता", "एड्रेस",
        "my address is", "the address is", "address is",
        # Marathi: "माझा पत्ता ... आहे"
        "माझा पत्ता", "माझा ॲड्रेस", "माझा अॅड्रेस", "पत्ता", "ॲड्रेस", "अॅड्रेस",
    ]),
    key=len,
    reverse=True,
)
_FRAME_SUFFIXES = _folded(["છે", "है", "आहे"])
_SENTENCE_PUNCT = _PUNCT + "।!?"


def strip_address_frame(text: str) -> str:
    """ "મારું સરનામું ... છે" -> "...". The sentence around an address is not printed."""
    words = text.split()
    keys = [fold(w.strip(_SENTENCE_PUNCT)) for w in words]
    for prefix in _FRAME_PREFIXES:
        if keys[: len(prefix)] == prefix and len(words) > len(prefix):
            words, keys = words[len(prefix):], keys[len(prefix):]
            break
    if len(words) > 1 and keys[-1] in _FRAME_SUFFIXES:
        words = words[:-1]
    return " ".join(words)


class _Token:
    """One word of the address: its text, its folded key and the punctuation after it."""

    def __init__(self, raw: str) -> None:
        core = raw.rstrip(_PUNCT)
        self.core = core
        self.tail = raw[len(core):]
        self.key = fold(core)

    @property
    def text(self) -> str:
        return self.core + self.tail

    def is_digits(self) -> bool:
        return self.core.isdigit()

    def is_number_word(self) -> bool:
        if self.key in _NOT_NUMBERS or not self.key:
            return False
        return word_value(self.key) is not None or hundreds_compound(self.key) is not None


def _run_end(toks: list[_Token], start: int) -> int:
    """The index after the number words that start at ``start`` ("ત્રણસો બે", "one zero one")."""
    end = start
    while end < len(toks):
        tok = toks[end]
        scale = end > start and is_multiplier(tok.key) and tok.key != "k"
        if not (tok.is_number_word() or scale):
            break
        end += 1
        if tok.tail:  # a comma ends the number
            break
    return end


def _run_value(toks: list[_Token]) -> str | None:
    """The digits of a run of number words, or None when it is not one number."""
    values = [word_value(t.key) for t in toks]
    if len(toks) > 1 and all(v is not None and v <= 9 for v in values):
        return "".join(str(v) for v in values)  # "three zero two" -> 302
    value = parse_amount(" ".join(t.key for t in toks))
    return str(value) if value is not None and 0 < value <= 99999 else None


def normalize_address(text: str) -> str:
    """Number words to digits and letter names to letters, where an address has them."""
    toks = [_Token(w) for w in to_ascii_digits(strip_address_frame(text)).split()]
    out: list[str] = []
    prev_number = False  # the last written token is a number
    i = 0
    while i < len(toks):
        tok = toks[i]
        prev = toks[i - 1] if i else None
        introduced = prev is not None and not prev.tail and prev.key in _INTRODUCERS
        number_follows = False
        if i + 1 < len(toks) and not tok.tail:
            nxt = toks[i + 1]
            end = _run_end(toks, i + 1)
            blocked = end < len(toks) and toks[end].key in _LANDMARKS
            number_follows = nxt.is_digits() or (end > i + 1 and not blocked and _run_value(toks[i + 1 : end]) is not None)

        letter = _LETTER_NAMES.get(tok.key)
        if letter is not None:
            as_letter = (
                (number_follows and (tok.key != _HINDI_KE or prev is None or introduced))
                or (prev is not None and not prev.tail and prev.key in _LETTER_INTRODUCERS)
                or (prev_number and not prev.tail and letter in _SAFE_AFTER_NUMBER and not number_follows)
            )
            if as_letter:
                out.append(letter + tok.tail)
                prev_number = False
                i += 1
                continue

        if tok.is_number_word():
            end = _run_end(toks, i)
            after_letter = prev is not None and not prev.tail and (
                prev.key in _LETTER_NAMES or (len(prev.key) == 1 and prev.key.isascii() and prev.key.isalpha())
            ) and bool(out) and len(out[-1]) == 1
            sure = prev is not None and not prev.tail and prev.key in _NUMBER_WORDS
            blocked = end < len(toks) and toks[end].key in _LANDMARKS and not toks[end - 1].tail
            if i == 0 and end == 1 and tok.key in _NEEDS_COMMA and not tok.tail and len(toks) > 1:
                blocked = True
            if (sure or ((i == 0 or introduced or after_letter) and not blocked)) and (
                value := _run_value(toks[i:end])
            ) is not None:
                out.append(value + toks[end - 1].tail)
                prev_number = True
                i = end
                continue

        out.append(tok.text)
        prev_number = tok.is_digits()
        i += 1
    return " ".join(out)
