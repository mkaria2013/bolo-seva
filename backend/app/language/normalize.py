"""Text folding and tokens, shared by all matchers.

``fold`` makes spelling variants compare equal:

* ASCII digits for Gujarati and Devanagari digits
* lower case
* no nukta: "हज़ार" == "हजार", "फ़रवरी" == "फरवरी"
* chandrabindu -> anusvara: "पाँच" == "पांच"
* no zero-width joiners

Do not use ``\\w`` in a regex for Indic text: Python does not count the vowel
signs (matras) as word characters. ``tokens`` splits on spaces and punctuation.
"""

from __future__ import annotations

import re
import unicodedata

from app.language.digits import to_ascii_digits

_FOLD = str.maketrans(
    {
        "़": None,  # Devanagari nukta
        "઼": None,  # Gujarati nukta
        "ँ": "ं",  # Devanagari chandrabindu -> anusvara
        "ઁ": "ં",  # Gujarati chandrabindu -> anusvara
        "‌": None,  # zero-width non-joiner
        "‍": None,  # zero-width joiner
    }
)

_SPLIT = re.compile(r"[\s,;:!?।॥()\[\]{}\"'“”‘’/\\|]+|(?<!\d)\.|\.(?!\d)|(?<!\d)-|-(?!\d)")


def fold(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    # NFC decomposes the precomposed nukta letters (U+0958-U+095F) into base + nukta.
    return to_ascii_digits(text).translate(_FOLD).casefold().strip()


def tokens(text: str) -> list[str]:
    return [t for t in _SPLIT.split(fold(text)) if t]


def phrase_in(phrase_tokens: list[str], text_tokens: list[str]) -> bool:
    """True if ``phrase_tokens`` occur as a contiguous run in ``text_tokens``."""
    n = len(phrase_tokens)
    if n == 0:
        return False
    return any(text_tokens[i : i + n] == phrase_tokens for i in range(len(text_tokens) - n + 1))
