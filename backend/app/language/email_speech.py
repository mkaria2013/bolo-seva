"""An email address that was spoken or typed, turned into the address itself.

People say an address the way they read it out: "ramesh dot patel at the rate
gmail dot com", "રમેશ ડોટ પટેલ એટ ધ રેટ જીમેલ ડોટ કોમ". This module turns the
words for the signs into the signs and joins the rest.

What reaches it is not what was said but what a speech-to-text service wrote,
and the services write the signs themselves, in the middle of Gujarati words
and with a sentence around them. All of these were heard for one spoken
address on 9 December 2026 (Sarvam and Gnani, Gujarati and Hindi), and none
was understood before:

    રમેશ.પટેલ@જીમેલ.કોમ.                      signs joined to Gujarati words, a full stop after
    રમેશ dot પટેલ @ gmail.com.                 a sign, a word for a sign and Latin, mixed
    મહેશ_પટેલ @ the rate outlook.com.          "@" written, "the rate" left behind
    મારું ઈમેલ રમેશ પટેલ 123@gmail.com છે.     the address inside a sentence
    रमेश.पटेल@gmail.com।                       a danda at the end

So the text is cut at the signs, not at the spaces; a name in Gujarati or
Devanagari letters is written in Latin letters the way the form writes names;
the words around the address are dropped; and the full stop that ends the
sentence is not taken for part of it.

It only helps with what was heard. The result must still pass
``validators.email.validate_email`` and be read back letter by letter for a
yes: a wrong address sends someone's form to a stranger, and a name written
in Latin letters from Gujarati ones is a guess at the spelling. When the words
do not give a usable address the answer is None, and the agent asks for it to
be typed.
"""

from __future__ import annotations

import re
import unicodedata

from app.language.digits import to_ascii_digits
from app.language.translit import to_latin_caps
from app.validators.email import validate_email

# Words for "@". Longest first, so "at the rate of" is not cut short.
_AT = [
    "at the rate of", "at the rate", "at sign", "at symbol", "at",
    "એટ ધ રેટ ઓફ", "એટ ધ રેટ", "ઍટ ધ રેટ", "એટ ધી રેટ", "એટ દ રેટ", "એટ ધ રેઇટ", "એટધરેટ", "એટરેટ", "એટ", "ઍટ",
    "एट द रेट ऑफ़", "एट द रेट ऑफ", "एट द रेट", "ऐट द रेट", "एट दी रेट", "एट", "ऐट",
    # Marathi writes the English "at" as "ॲट" (one letter) or "अॅट" (two).
    "ॲट द रेट ऑफ", "ॲट द रेट", "अॅट द रेट ऑफ", "अॅट द रेट", "ॲट", "अॅट",
]
_DOT = ["dot", "point", "full stop", "ડોટ", "ડૉટ", "પોઇન્ટ", "डॉट", "डाट", "पॉइंट"]
_UNDERSCORE = ["underscore", "under score", "અન્ડરસ્કોર", "અંડરસ્કોર", "अंडरस्कोर", "अंडरस्कोअर"]
_DASH = ["dash", "hyphen", "minus", "ડેશ", "હાઇફન", "डैश", "हाइफ़न", "हाइफन", "डॅश", "हायफन"]

# "@ the rate": the service wrote the sign and left the rest of "at the rate (of)" behind.
_AFTER_AT = ["the rate of", "the rate", "ધ રેટ ઓફ", "ધ રેટ", "ધી રેટ", "દ રેટ", "રેટ", "द रेट ऑफ", "द रेट", "रेट", "the", "ધ", "द"]

# Mail services and endings people name in their own script.
_DOMAINS = {
    "જીમેલ": "gmail", "જીમેઇલ": "gmail", "જીમેઈલ": "gmail", "जीमेल": "gmail", "जीमेईल": "gmail",
    "યાહૂ": "yahoo", "યાહુ": "yahoo", "याहू": "yahoo", "याहु": "yahoo",
    "આઉટલુક": "outlook", "आउटलुक": "outlook",
    "હોટમેલ": "hotmail", "हॉटमेल": "hotmail",
    "રેડિફમેલ": "rediffmail", "रेडिफमेल": "rediffmail",
    "કોમ": "com", "कॉम": "com", "डॉटकॉम": "com",
    "ઇન": "in", "ઈન": "in", "इन": "in",
    "કો": "co", "को": "co",
    "નેટ": "net", "नेट": "net",
    "ઓઆરજી": "org", "ओआरजी": "org",
}

# Words said around an address, not in it: "my email is ...", "મારું ઇમેઇલ ... છે".
_AROUND = {
    "my", "email", "e", "mail", "id", "address", "is", "the",
    "મારું", "મારો", "મારી", "ઇમેઇલ", "ઈમેઈલ", "ઇમેલ", "ઈમેલ", "મેઇલ", "મેલ", "આઈડી", "આઇડી", "એડ્રેસ", "છે",
    "मेरा", "मेरी", "मेरे", "ईमेल", "इमेल", "मेल", "आईडी", "एड्रेस", "पता", "है", "माझा", "माझे", "आहे",
}

_SIGNS = "@._-"
_PIECE = re.compile(r"[@._\-]|[^\s@._\-]+")


def _norm(text: str) -> str:
    return to_ascii_digits(unicodedata.normalize("NFC", text)).casefold()


def _replace_words(text: str, words: list[str], sign: str) -> str:
    for word in sorted((_norm(w) for w in words), key=len, reverse=True):
        text = re.sub(rf"(?<![^\s@._\-]){re.escape(word)}(?![^\s@._\-])", f" {sign} ", text)
    return text


def _latin(word: str) -> str:
    """One word of an address in the letters an address is written in."""
    known = _DOMAINS.get(word)
    if known:
        return known
    if not word.isascii():
        word = to_latin_caps(word).lower()  # a name in Gujarati letters, as the form would print it
    return re.sub(r"[^a-z0-9%+]", "", word)


def parse_spoken_email(text: str) -> str | None:
    """The address in these words, or None when they do not give one."""
    raw = text.strip()
    if not raw:
        return None
    # Typed as an address already: only tidy it.
    if "@" in raw and " " not in raw:
        checked = validate_email(raw)
        if checked.ok:
            return str(checked.value)

    said = _norm(raw).replace("।", " ").replace(",", " ")
    said = _replace_words(said, _AT, "@")
    said = _replace_words(said, _DOT, ".")
    said = _replace_words(said, _UNDERSCORE, "_")
    said = _replace_words(said, _DASH, "-")
    # "@ the rate", "@ધ@": one sign was meant.
    leftovers = "|".join(re.escape(_norm(w)) for w in sorted(_AFTER_AT, key=len, reverse=True))
    said = re.sub(rf"@(?:\s*(?:{leftovers})(?![^\s@._\-]))+(?:\s*@)?", " @ ", said)

    pieces = _PIECE.findall(said)
    # The words around the address, and the full stop that ends the sentence.
    while pieces and (pieces[0] in _AROUND or pieces[0] in _SIGNS):
        pieces.pop(0)
    while pieces and (pieces[-1] in _AROUND or pieces[-1] in _SIGNS):
        pieces.pop()

    candidate = "".join(piece if piece in _SIGNS else _latin(piece) for piece in pieces)
    candidate = re.sub(r"\.{2,}", ".", candidate)
    if candidate.count("@") != 1:
        return None
    checked = validate_email(candidate)
    return str(checked.value) if checked.ok else None
