"""Gujarati and Devanagari digits.

Every parser calls ``to_ascii_digits`` first. ``localize_digits`` does the
opposite, for text that the agent speaks or shows.
"""

from __future__ import annotations

GUJARATI_DIGITS = "૦૧૨૩૪૫૬૭૮૯"
DEVANAGARI_DIGITS = "०१२३४५६७८९"

_TO_ASCII = str.maketrans(
    {
        **{c: str(i) for i, c in enumerate(GUJARATI_DIGITS)},
        **{c: str(i) for i, c in enumerate(DEVANAGARI_DIGITS)},
    }
)
_TO_GU = str.maketrans({str(i): c for i, c in enumerate(GUJARATI_DIGITS)})
_TO_HI = str.maketrans({str(i): c for i, c in enumerate(DEVANAGARI_DIGITS)})


def to_ascii_digits(text: str) -> str:
    """``"૧૫૦૦૦૦"`` -> ``"150000"``. Other characters do not change."""
    return text.translate(_TO_ASCII)


def localize_digits(text: str, lang: str) -> str:
    """ASCII digits -> the script of ``lang`` ("gu-IN", "hi-IN" or "mr-IN"). English keeps ASCII.

    Marathi is written in Devanagari, so it shares the Hindi digits.
    """
    if lang.startswith("gu"):
        return text.translate(_TO_GU)
    if lang.startswith(("hi", "mr")):
        return text.translate(_TO_HI)
    return text
