"""Text made ready for a voice that reads only the letters of its own language.

A cloud voice reads "₹5,000", "SBIN0005678" and "WhatsApp" by itself. The
local voices (``app.providers.tts.local``) are small models, one per language,
that know the letters of that language and nothing else: a digit, a Latin
letter in a Gujarati sentence or a rupee sign is silently skipped. On a bank
form those are exactly the parts that matter, so they are written out first.

``speakable`` cuts a sentence into pieces, each with the voice that can say it:

* a number with commas, or of up to four digits, is said as a number in the
  Indian system ("₹1,50,000" -> one lakh fifty thousand rupees);
* a longer run of digits, or one that starts with 0, is said digit by digit
  (an account number, a PIN code);
* a code of letters and digits, and a short all-capitals word, is spelled with
  the letter names of the language ("IFSC" -> આઈ એફ એસ સી);
* any other word in Latin letters goes to the English voice ("WhatsApp");
* punctuation becomes a pause.

Nothing here talks to a model or logs a word.
"""

from __future__ import annotations

import re

from app.language.digits import to_ascii_digits
from app.language.number_words import EN_NUMBERS, GU_NUMBERS, HI_NUMBERS, MR_NUMBERS
from app.language.spelling import _GUJARATI, _HINDI, _MARATHI

# The voice of each conversation language: the three-letter names the voice files use.
VOICE = {"gu-IN": "guj", "hi-IN": "hin", "mr-IN": "mar", "en-IN": "eng"}
ENGLISH = "eng"
PAUSE = "pause"
LONG_PAUSE_MS = 320
SHORT_PAUSE_MS = 160

Piece = tuple[str, str]  # (voice, words) or (PAUSE, milliseconds)


def _first_words(table: dict[str, int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for word, value in table.items():
        out.setdefault(value, word)  # the first spelling listed is the usual one
    return out


def _english_words() -> dict[int, str]:
    base = _first_words(EN_NUMBERS)
    for tens in range(20, 100, 10):
        for unit in range(1, 10):
            base[tens + unit] = f"{base[tens]} {base[unit]}"
    return base


def _letter_names(*tables: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for table in tables:  # a later table (Marathi over Hindi) wins
        seen: set[str] = set()
        for name, letter in table.items():
            if letter not in seen:
                out[letter] = name
                seen.add(letter)
    return out


_NUMBERS = {
    "guj": _first_words(GU_NUMBERS),
    "hin": _first_words(HI_NUMBERS),
    "mar": _first_words(MR_NUMBERS),
    "eng": _english_words(),
}
# (hundred, thousand, lakh, crore, rupees)
_WORDS = {
    "guj": ("સો", "હજાર", "લાખ", "કરોડ", "રૂપિયા"),
    "hin": ("सौ", "हजार", "लाख", "करोड़", "रुपये"),
    "mar": ("शे", "हजार", "लाख", "कोटी", "रुपये"),
    "eng": ("hundred", "thousand", "lakh", "crore", "rupees"),
}
_LETTERS = {
    "guj": _letter_names(_GUJARATI),
    "hin": _letter_names(_HINDI),
    "mar": _letter_names(_HINDI, _MARATHI),
    # The English voice reads a lone "p" as a sound, not as the letter: write the names out.
    "eng": dict(
        zip(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "ay bee see dee ee eff jee aitch eye jay kay el em en oh pee cue ar ess tee you vee doubleyou ex why zed".split(),
            strict=True,
        )
    ),
}
# Short words in capitals that are said letter by letter, not read as a word.
_ACRONYMS = frozenset(
    "IFSC PAN PDF NEFT RTGS IMPS UPI OTP KYC CKYC ATM PIN SMS ID DOB INR SBI BOB HDFC ICICI PNB "
    "APY PMJJBY PMSBY MICR CIF AOF NRI PIO OCI GST TDS".split()
)
_SILENT = "/-–—'\"‘’“”*_"  # signs with nothing to say; a space is enough
_END = ".?!।\n"  # the end of a sentence
_BREAK = ",;:()[]"  # a smaller break
_TOKEN = re.compile(
    "₹"
    "|[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*"  # a word or a code in Latin letters (it holds a letter)
    "|[0-9][0-9,]*[0-9]|[0-9]"  # a number, with or without commas
    f"|[{re.escape(_END)}]+"
    f"|[{re.escape(_BREAK)}]+"
    f"|[\\s{re.escape(_SILENT)}]+"
    f"|[^\\sA-Za-z0-9₹{re.escape(_END + _BREAK + _SILENT)}]+"  # a word in the language's own letters
)
_VOWEL = re.compile("[AEIOUY]", re.IGNORECASE)


def number_words(n: int, voice: str) -> str:
    """A whole number in words, grouped as India counts: crore, lakh, thousand, hundred."""
    table, (hundred, thousand, lakh, crore, _) = _NUMBERS[voice], _WORDS[voice]
    if n < 100:
        return table.get(n, str(n))
    parts: list[str] = []
    crores, rest = divmod(n, 1_00_00_000)
    lakhs, rest = divmod(rest, 1_00_000)
    thousands, rest = divmod(rest, 1_000)
    hundreds, rest = divmod(rest, 100)
    if crores:
        parts += [number_words(crores, voice), crore]
    if lakhs:
        parts += [table[lakhs], lakh]
    if thousands:
        parts += [table[thousands], thousand]
    if hundreds:
        # Marathi says "शंभर" for one hundred alone and "<n> शे" inside a larger number.
        parts += ["शंभर"] if voice == "mar" and hundreds == 1 else [table[hundreds], hundred]
    if rest:
        parts.append(table[rest])
    return " ".join(parts)


def digit_words(digits: str, voice: str) -> str:
    return " ".join(_NUMBERS[voice][int(d)] for d in digits if d.isdigit())


def _say_number(token: str, voice: str) -> str:
    digits = token.replace(",", "")
    # "04" in a date is four; "0079" is a code, said digit by digit.
    as_number = "," in token or len(digits) <= 2 or (len(digits) <= 4 and digits[0] != "0")
    if as_number and len(digits) <= 11:
        return number_words(int(digits), voice)
    return digit_words(digits, voice)


def _spell(token: str, voice: str) -> str:
    letters = _LETTERS[voice]
    return " ".join(letters.get(ch.upper(), "") if ch.isalpha() else _NUMBERS[voice][int(ch)] for ch in token).strip()


def _spelled(token: str) -> bool:
    """A Latin word that is letters to be named, not a word to be read."""
    if any(ch.isdigit() for ch in token):
        return True  # a code: SBIN0005678, ABCPE1234F
    return token.isupper() and (token in _ACRONYMS or not _VOWEL.search(token))


def speakable(text: str, language: str) -> list[Piece]:
    """``text`` as pieces a single-language voice can say, with the pauses between them."""
    voice = VOICE.get(language, ENGLISH)
    pieces: list[Piece] = []
    words: list[str] = []
    rupees = False

    def flush() -> None:
        said = " ".join(w for w in words if w).strip()
        if said:
            pieces.append((voice, said))
        words.clear()

    def pause(ms: int) -> None:
        flush()
        if pieces and pieces[-1][0] != PAUSE:
            pieces.append((PAUSE, str(ms)))

    for token in _TOKEN.findall(to_ascii_digits(text)):
        first = token[0]
        if token == "₹":
            rupees = True
        elif first.isdigit() and token.replace(",", "").isdigit():
            words.append(_say_number(token, voice))
            if rupees:
                words.append(_WORDS[voice][4])
                rupees = False
        elif first.isascii() and first.isalnum():
            if _spelled(token):
                words.append(_spell(token, voice))
            elif voice == ENGLISH:
                words.append(token.lower())
            else:
                flush()  # an English word in a Gujarati sentence: the English voice says it
                if pieces and pieces[-1][0] == ENGLISH:
                    pieces[-1] = (ENGLISH, f"{pieces[-1][1]} {token.lower()}")
                else:
                    pieces.append((ENGLISH, token.lower()))
        elif first in _END:
            pause(LONG_PAUSE_MS)
        elif first in _BREAK:
            pause(SHORT_PAUSE_MS)
        elif first.isspace() or first in _SILENT:
            continue
        else:
            words.append(token)  # a word in the language's own letters
    flush()
    while pieces and pieces[-1][0] == PAUSE:
        pieces.pop()
    return pieces
