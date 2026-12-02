"""An email address that was spoken or typed, turned into the address itself.

People say an address the way they read it out: "ramesh dot patel at the rate
gmail dot com", "રમેશ ડોટ પટેલ એટ ધ રેટ જીમેલ ડોટ કોમ". This module turns the
words for the signs into the signs and joins the rest.

It only helps with what was heard. The result must still pass
``validators.email.validate_email`` and be read back letter by letter for a
yes: a wrong address sends someone's form to a stranger. When the words do
not give a usable address the answer is None, and the agent asks for it to
be typed.
"""

from __future__ import annotations

import re

from app.language.normalize import fold
from app.language.translit import plain_latin
from app.validators.email import validate_email

# Words for "@". Longest first, so "at the rate of" is not cut short.
_AT = [
    "at the rate of", "at the rate", "at sign", "at symbol", "at",
    "એટ ધ રેટ ઓફ", "એટ ધ રેટ", "ઍટ ધ રેટ", "એટધરેટ", "એટ",
    "एट द रेट ऑफ़", "एट द रेट ऑफ", "एट द रेट", "ऐट द रेट", "एट",
    # Marathi writes the English "at" as "ॲट" (one letter) or "अॅट" (two).
    "ॲट द रेट ऑफ", "ॲट द रेट", "अॅट द रेट ऑफ", "अॅट द रेट", "ॲट", "अॅट",
]
_DOT = ["dot", "point", "full stop", "ડોટ", "ડૉટ", "પોઇન્ટ", "डॉट", "डाट", "पॉइंट"]
_UNDERSCORE = ["underscore", "under score", "અન્ડરસ્કોર", "અંડરસ્કોર", "अंडरस्कोर", "अंडरस्कोअर"]
_DASH = ["dash", "hyphen", "minus", "ડેશ", "હાઇફન", "डैश", "हाइफ़न", "हाइफन", "डॅश", "हायफन"]

# Mail services people name in their own script.
_DOMAINS = {
    "જીમેલ": "gmail", "જીમેઇલ": "gmail", "जीमेल": "gmail",
    "યાહૂ": "yahoo", "याहू": "yahoo",
    "આઉટલુક": "outlook", "आउटलुक": "outlook",
    "હોટમેલ": "hotmail", "हॉटमेल": "hotmail",
    "રેડિફમેલ": "rediffmail", "रेडिफमेल": "rediffmail",
    "કોમ": "com", "कॉम": "com", "डॉटकॉम": "com",
    "याहु": "yahoo", "जीमेईल": "gmail",  # spellings seen in Marathi text
    "ઇન": "in", "इन": "in",
}


def _replace_words(text: str, words: list[str], sign: str) -> str:
    for word in sorted((fold(w) for w in words), key=len, reverse=True):
        text = re.sub(rf"(?<![^\s]){re.escape(word)}(?![^\s])", f" {sign} ", text)
    return text


def parse_spoken_email(text: str) -> str | None:
    """The address in these words, or None when they do not give one."""
    raw = text.strip()
    if not raw:
        return None
    # Typed as an address already: only tidy it.
    if "@" in raw and " " not in raw:
        checked = validate_email(raw)
        return str(checked.value) if checked.ok else None

    folded = fold(raw)
    folded = _replace_words(folded, _AT, "@")
    folded = _replace_words(folded, _DOT, ".")
    folded = _replace_words(folded, _UNDERSCORE, "_")
    folded = _replace_words(folded, _DASH, "-")

    parts: list[str] = []
    for token in folded.split():
        if token in "@._-":
            parts.append(token)
            continue
        known = _DOMAINS.get(token)
        if known:
            parts.append(known)
            continue
        latin = token if token.isascii() else (plain_latin(token) or "")
        parts.append(re.sub(r"[^a-z0-9@._%+\-]", "", latin.lower()))
    candidate = "".join(parts)
    if candidate.count("@") != 1:
        return None
    checked = validate_email(candidate)
    return str(checked.value) if checked.ok else None
