"""Language from the Unicode block of the letters, and from marker words.

Gujarati script -> gu-IN, Devanagari -> hi-IN or mr-IN, Latin -> en-IN. Digits
and punctuation are not a signal. The script with the most letters wins.

Hindi and Marathi share Devanagari, so the script cannot tell them apart. The
words can: "आहे", "नाही", "माझे", "आणि" are Marathi only; "है", "नहीं", "मेरा",
"और" are Hindi only. Devanagari text is Marathi when it has more Marathi-only
words than Hindi-only ones, and Hindi otherwise. With no marker word at all it
stays Hindi, as it was before Marathi was added: a name, a place or a number
says nothing about the language. ``session_language`` asks for more than this
before it moves a Hindi session to Marathi or back.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from app.forms.models import Language
from app.language.normalize import tokens


@dataclass(frozen=True)
class Detection:
    language: Language | None
    confidence: float  # share of letters in the winning script, 0..1
    letters: int


# Words of everyday speech that only one of the two languages has. A word both
# use, or that means something else in the other one, is left out on purpose:
# "हो" (Marathi yes, Hindi verb), "का" (Marathi "why", Hindi "of"), "खाते"
# (Marathi "account", Hindi "they eat"), "आता" (Marathi "now", Hindi "comes"),
# "बोला" (Marathi "speak", Hindi "said"), "हवा" (Marathi "wanted", Hindi "air"),
# "झाला" (Marathi "happened", a Hindi surname), "सही" (Hindi "right", Marathi
# "signature"), "ठीक", "थोडा", "ते", "हे", "की", "पण", "करा". "बोलो" is left out
# too: it is half of the app's own name, which a customer says in any language.
_MARATHI_ONLY = {
    t
    for w in [
        "आहे", "आहेत", "आहात", "आहेस", "नाही", "नाहीत", "नको", "होय", "आणि", "काय", "कसे", "कसा", "कशी",
        "कुठे", "कधी", "किती", "कोण", "कोणते", "माझे", "माझा", "माझी", "माझं", "माझ्या", "मला", "मी",
        "आम्ही", "तुम्ही", "तुमचे", "तुमचा", "तुमची", "आपले", "पाहिजे", "हवे", "हवी", "हवं",
        "मध्ये", "साठी", "नंतर", "पुन्हा", "आत्ता", "इथे", "तिथे", "खूप", "म्हणजे", "म्हणून",
        "झाले", "झाली", "सांगा", "सांगतो", "सांगते", "करायचे", "करायचा", "करायची", "करायचं",
        "उघडायचे", "उघडायचं", "भरायचा", "भरायचे", "भरायचं", "बरोबर", "चालेल", "नाव", "पत्ता",
    ]
    for t in tokens(w)
}
_HINDI_ONLY = {
    t
    for w in [
        "है", "हैं", "हूँ", "नहीं", "नही", "और", "क्या", "कैसे", "कहाँ", "कब", "कितना", "कितने", "कौन",
        "मेरा", "मेरी", "मेरे", "मुझे", "मुझको", "मैं", "हम", "आप", "आपका", "आपकी", "आपके", "चाहिए",
        "में", "से", "लिए", "बाद", "अभी", "यहाँ", "वहाँ", "बहुत", "यह", "वह", "था", "थी", "थे",
        "हुआ", "हुई", "बताइए", "बताओ", "बोलिए", "कीजिए", "करना", "करनी", "खोलना", "भरना",
        "नाम", "पता",
    ]
    for t in tokens(w)
}
# Marathi glues some endings to the word: "बँकेमध्ये" (in the bank),
# "खात्यासाठी" (for the account), "उघडायचे" (want to open).
_MARATHI_ENDINGS = tuple(tokens(e)[0] for e in ["मध्ये", "साठी", "ायचे", "ायचा", "ायची", "ायचं"])


def marker_counts(text: str) -> tuple[int, int]:
    """How many Marathi-only and Hindi-only words the text has: ``(marathi, hindi)``."""
    marathi = hindi = 0
    for tok in tokens(text):
        if tok in _MARATHI_ONLY or (len(tok) > 4 and tok.endswith(_MARATHI_ENDINGS)):
            marathi += 1
        elif tok in _HINDI_ONLY:
            hindi += 1
    return marathi, hindi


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
    confidence = counts[best] / letters
    if best is Language.HI:
        marathi, hindi = marker_counts(text)
        if marathi > hindi:
            best = Language.MR  # the Devanagari letters are counted under Hindi above
    return Detection(best, confidence, letters)
