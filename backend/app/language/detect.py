"""Language from the Unicode block of the letters (task B2.2).

Gujarati script -> gu-IN, Devanagari -> hi-IN, Latin -> en-IN. Digits and
punctuation are not a signal. The script with the most letters wins.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from app.forms.models import Language


@dataclass(frozen=True)
class Detection:
    language: Language | None
    confidence: float  # share of letters in the winning script, 0..1
    letters: int


def _script(ch: str) -> Language | None:
    cp = ord(ch)
    if 0x0A80 <= cp <= 0x0AFF:
        return Language.GU
    if 0x0900 <= cp <= 0x097F:
        return Language.HI
    if ch.isascii() and ch.isalpha():
        return Language.EN
    return None


def detect(text: str) -> Detection:
    counts = {Language.GU: 0, Language.HI: 0, Language.EN: 0}
    for ch in text:
        lang = _script(ch)
        # Count letters only: Indic vowel signs are marks, digits are numbers.
        if lang is not None and not unicodedata.category(ch).startswith("N"):
            counts[lang] += 1
    letters = sum(counts.values())
    if letters == 0:
        return Detection(None, 0.0, 0)
    best = max(counts, key=lambda k: counts[k])
    return Detection(best, counts[best] / letters, letters)
