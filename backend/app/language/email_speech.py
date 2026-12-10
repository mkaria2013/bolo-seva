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
from app.language.mobile import collect_digits
from app.language.translit import to_latin_caps
from app.validators.email import validate_email

# Words for "@". Longest first, so "at the rate of" is not cut short.
_AT = [
    "at the rate of", "at the rate", "at sign", "at symbol", "at",
    "at the red", "એટ ધ રેડ", "एट द रेड",
    "એટ ધ રેટ ઓફ", "એટ ધ રેટ", "ઍટ ધ રેટ", "એટ ધી રેટ", "એટ દ રેટ", "એટ ધ રેઇટ", "એટધરેટ", "એટરેટ", "એટ", "ઍટ",
    "एट द रेट ऑफ़", "एट द रेट ऑफ", "एट द रेट", "ऐट द रेट", "एट दी रेट", "एट", "ऐट",
    # Marathi writes the English "at" as "ॲट" (one letter) or "अॅट" (two).
    "ॲट द रेट ऑफ", "ॲट द रेट", "अॅट द रेट ऑफ", "अॅट द रेट", "ॲट", "अॅट",
]
_DOT = ["dot", "point", "full stop", "ડોટ", "ડૉટ", "પોઇન્ટ", "डॉट", "डाट", "पॉइंट"]
_UNDERSCORE = ["underscore", "under score", "અન્ડરસ્કોર", "અંડરસ્કોર", "अंडरस्कोर", "अंडरस्कोअर"]
_DASH = ["dash", "hyphen", "minus", "ડેશ", "હાઇફન", "डैश", "हाइफ़न", "हाइफन", "डॅश", "हायफन"]

# "@ the rate": the service wrote the sign and left the rest of "at the rate (of)" behind.
_AFTER_AT = ["the rate of", "the rate", "the red", "ધ રેડ", "द रेड", "ધ રેટ ઓફ", "ધ રેટ", "ધી રેટ", "દ રેટ", "રેટ", "द रेट ऑफ", "द रेट", "रेट", "the", "ધ", "द"]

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
_ENDINGS = {"com", "in", "net", "org", "co", "કોમ", "कॉम"}
_PIECE = re.compile(r"[@._\-]|[^\s@._\-]+")


def _norm(text: str) -> str:
    return to_ascii_digits(unicodedata.normalize("NFC", text)).casefold()


def _replace_words(text: str, words: list[str], sign: str) -> str:
    for word in sorted((_norm(w) for w in words), key=len, reverse=True):
        text = re.sub(rf"(?<![^\s@._\-]){re.escape(word)}(?![^\s@._\-])", f" {sign} ", text)
    return text


_ENGLISH_DIGITS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
                   "six": "6", "seven": "7", "eight": "8", "nine": "9"}


def _latin(word: str) -> str:
    """One word of an address in the letters an address is written in."""
    known = _DOMAINS.get(word) or _ENGLISH_DIGITS.get(word)  # "one two": 12, as in Gujarati
    if known:
        return known
    if not word.isascii():
        digits = collect_digits(word)
        if digits:
            return digits  # "એક", "दो": a digit said as a word
        word = to_latin_caps(word).lower()  # a name in Gujarati letters, as the form would print it
    return re.sub(r"[^a-z0-9%+]", "", word)


SPELLED_FROM = 3  # this many letter names in a row are a spelling, not words


def _written(pieces: list[str]) -> list[str]:
    """Each piece as it is written in an address.

    A caller whose name was misheard spells it: "પી આર એ જી એન ઈ એસ એચ એટ ધ
    રેટ જીમેલ ડોટ કોમ". Each of those is a word too ("એ", "કે", "જી"), so
    only a run of three or more letter names is read as letters.
    """
    from app.language.normalize import tokens
    from app.language.spelling import LETTERS

    def letter(piece: str) -> str | None:
        if piece in _SIGNS or piece.isdigit():
            return None
        folded = tokens(piece)
        return LETTERS.get(folded[0]) if len(folded) == 1 else None

    out: list[str] = []
    i = 0
    while i < len(pieces):
        run = []
        while i + len(run) < len(pieces) and (found := letter(pieces[i + len(run)])) is not None:
            run.append(found.lower())
        if len(run) >= SPELLED_FROM:
            out.extend(run)
            i += len(run)
            continue
        piece = pieces[i]
        out.append(piece if piece in _SIGNS else _latin(piece))
        i += 1
    return out


def _eight_the_rate(said: str) -> str:
    """ "at the rate" heard as "8 the rate": the service wrote the first word as the digit it sounds like.

    Heard from Gnani on 9 December 2026: "રમેશ પટેલ 1238 the rate gmail.com" for
    "... one two three at the rate gmail dot com". An "8" standing directly
    before "the rate" is that word, when the text has no "@" of its own.
    """
    if "@" in said:
        return said
    # "rate" is heard as "red" too ("128 ધ રેડ જીમેલ ડોટ કોમ", Gnani, 10 December 2026).
    rate = "|".join(re.escape(_norm(w)) for w in ("the rate of", "the rate", "the red", "ધ રેટ ઓફ", "ધ રેટ", "ધી રેટ", "ધ રેડ", "द रेट ऑफ", "द रेट", "द रेड"))
    return re.sub(rf"8\s*(?:{rate})(?![^\s@._\-])", " @ ", said, count=1)


# The mail services people in India name by one word, and the address each one means.
HOSTS = {
    "gmail": "gmail.com",
    "yahoo": "yahoo.com",
    "outlook": "outlook.com",
    "hotmail": "hotmail.com",
    "rediffmail": "rediffmail.com",
    "rediff": "rediffmail.com",
    "icloud": "icloud.com",
}
_LOCAL = re.compile(r"^[a-z0-9](?:[a-z0-9._%+\-]*[a-z0-9])?$")
_HOST = re.compile(r"^[a-z0-9\-]+(?:\.[a-z0-9\-]+)*\.[a-z]{2,}$")


def _signs_for_words(text: str) -> str:
    said = _norm(text).replace("।", " ").replace(",", " ")
    said = _eight_the_rate(said)
    said = _replace_words(said, _AT, "@")
    said = _replace_words(said, _DOT, ".")
    said = _replace_words(said, _UNDERSCORE, "_")
    return _replace_words(said, _DASH, "-")


def spoken_local_part(text: str) -> str | None:
    """The part before the "@", said on its own: "રમેશ પટેલ એક બે ત્રણ" -> "rameshpatel123".

    For a phone call, where the whole address in one breath is misheard too
    often and is asked for in two halves. If more was said ("... at gmail dot
    com"), what stands before the "@" is taken.
    """
    said = _signs_for_words(text).split("@", 1)[0]
    pieces = _PIECE.findall(said)
    while pieces and (pieces[0] in _AROUND or pieces[0] in _SIGNS):
        pieces.pop(0)
    while pieces and (pieces[-1] in _AROUND or pieces[-1] in _SIGNS):
        pieces.pop()
    local = "".join(_written(pieces))
    local = re.sub(r"\.{2,}", ".", local)
    return local if _LOCAL.match(local) and len(local) <= 64 else None


def spoken_mail_host(text: str) -> str | None:
    """The part after the "@", said on its own: "જીમેલ" -> "gmail.com", "યાહૂ ડોટ કો ડોટ ઇન" -> "yahoo.co.in"."""
    said = _signs_for_words(text).rsplit("@", 1)[-1]
    pieces = [piece for piece in _PIECE.findall(said) if piece not in _AROUND]
    while pieces and pieces[-1] in _SIGNS:
        pieces.pop()
    while pieces and pieces[0] in _SIGNS:
        pieces.pop(0)
    words = [piece if piece in _SIGNS else _latin(piece) for piece in pieces]
    for word in words:
        if word in HOSTS and "." not in words:
            return HOSTS[word]  # the service named by its one word
    host = re.sub(r"\.{2,}", ".", "".join(words))
    return host if _HOST.match(host) and len(host) <= 255 else None


def join_address(local: str, host: str) -> str | None:
    checked = validate_email(f"{local}@{host}")
    return str(checked.value) if checked.ok else None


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
    # "123@therategmail.com" (Gnani, 10 December 2026): the rest of "at the rate" glued to the host.
    said = re.sub(r"@\s*the\s*ra(?:te|d)(?:\s*of)?(?=\s*[a-z])", "@", said)
    said = _eight_the_rate(said)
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

    # The ending heard twice: "PRAGNESH.BORAD12@gmail.com com." gave ...GMAIL.COMCOM.
    while len(pieces) >= 3 and pieces[-1] == pieces[-2] and pieces[-1] in _ENDINGS:
        pieces.pop()
    candidate = "".join(_written(pieces))
    candidate = re.sub(r"\.{2,}", ".", candidate)
    if candidate.count("@") != 1:
        return None
    checked = validate_email(candidate)
    return str(checked.value) if checked.ok else None


# --- an address said aloud, for a phone call ------------------------------------------------

_SAID = {
    "gu": {"@": "એટ ધ રેટ", ".": "ડોટ", "_": "અન્ડરસ્કોર", "-": "ડેશ", "gmail": "જીમેલ", "yahoo": "યાહૂ", "outlook": "આઉટલુક",
           "hotmail": "હોટમેલ", "rediffmail": "રેડિફમેલ", "com": "કોમ", "in": "ઇન", "co": "કો", "net": "નેટ"},
    "hi": {"@": "एट द रेट", ".": "डॉट", "_": "अंडरस्कोर", "-": "डैश", "gmail": "जीमेल", "yahoo": "याहू", "outlook": "आउटलुक",
           "hotmail": "हॉटमेल", "rediffmail": "रेडिफमेल", "com": "कॉम", "in": "इन", "co": "को", "net": "नेट"},
    "en": {"@": "at", ".": "dot", "_": "underscore", "-": "dash"},
}
_SAID["mr"] = _SAID["hi"]


def spoken_email(address: str, language: str) -> str:
    """ "ramesh12@gmail.com" as it is read out: "આર એ એમ ઈ એસ એચ ૧ ૨, એટ ધ રેટ, જીમેલ ડોટ કોમ".

    The part before the "@" letter by letter, because that is where a
    spelling goes wrong; the mail service by its name, because that is how
    people know it.
    """
    from app.language.digits import localize_digits
    from app.language.spelling import spoken_letters

    code = language[:2].lower()
    words = _SAID.get(code, _SAID["en"])
    local, _, host = address.lower().partition("@")

    def letters(run: str) -> list[str]:
        out: list[str] = []
        for ch in run:
            if ch in "._-":
                out.append(words[ch])
            elif ch.isdigit():
                out.append(localize_digits(ch, language))
            elif ch.isalpha():
                out.append(spoken_letters(ch, language) or ch)
        return out

    host_said: list[str] = []
    for i, part in enumerate(host.split(".")):
        if i:
            host_said.append(words["."])
        host_said.extend([words[part]] if part in words else ([part] if code == "en" else letters(part)))
    return f"{' '.join(letters(local))}, {words['@']}, {' '.join(host_said)}"

