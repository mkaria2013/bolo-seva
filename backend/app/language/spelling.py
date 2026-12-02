"""A name spelled out letter by letter: "Z A V E R", "ઝેડ એ વી ઈ આર", "ज़ेड ए वी".

When the Gujarati-to-Latin spelling of a name is not the one on the customer's
ID ("દીપ" -> DIP, the Aadhaar says DEEP), saying the name
again gives the same result. Spelling it is the way out by voice.

``spell(text)`` returns the Latin capitals, or None if any word is not a
letter: it never guesses a letter. "space" (સ્પેસ, स्पेस) separates words,
and "double S" gives SS, as people in India spell.
"""

from __future__ import annotations

from app.language.normalize import fold, tokens

_LATIN = {chr(c): chr(c).upper() for c in range(ord("a"), ord("z") + 1)}
_ENGLISH = {
    "zed": "Z", "zee": "Z", "aitch": "H", "haitch": "H", "doubleu": "W", "doubleyou": "W",
}
_GUJARATI = {
    "એ": "A", "બી": "B", "સી": "C", "ડી": "D", "ઈ": "E", "ઇ": "E", "એફ": "F", "જી": "G",
    "એચ": "H", "આઈ": "I", "આઇ": "I", "જે": "J", "કે": "K", "એલ": "L", "એમ": "M", "એન": "N",
    "ઓ": "O", "પી": "P", "ક્યુ": "Q", "ક્યૂ": "Q", "આર": "R", "એસ": "S", "ટી": "T", "યુ": "U",
    "યૂ": "U", "વી": "V", "ડબલ્યુ": "W", "ડબલ્યૂ": "W", "એક્સ": "X", "વાય": "Y", "વાઈ": "Y",
    "ઝેડ": "Z", "ઝેડ્": "Z",
}
_HINDI = {
    "ए": "A", "बी": "B", "सी": "C", "डी": "D", "ई": "E", "एफ": "F", "जी": "G", "एच": "H",
    "आई": "I", "जे": "J", "के": "K", "एल": "L", "एम": "M", "एन": "N", "ओ": "O", "पी": "P",
    "क्यू": "Q", "आर": "R", "एस": "S", "टी": "T", "यू": "U", "वी": "V", "डब्ल्यू": "W",
    "एक्स": "X", "वाई": "Y", "ज़ेड": "Z", "जेड": "Z",
}
# Marathi writes most letter names as Hindi does. These are the ones it spells
# its own way: "आय" (I), "व्ही" (V), "वाय" (Y), "झेड" (Z).
_MARATHI = {
    "आय": "I", "क्यु": "Q", "यु": "U", "व्ही": "V", "व्हि": "V", "डब्ल्यु": "W", "डब्लू": "W",
    "वाय": "Y", "झेड": "Z", "झेड्": "Z", "एच्": "H",
}
LETTERS: dict[str, str] = {}
for table in (_LATIN, _ENGLISH, _GUJARATI, _HINDI, _MARATHI):
    for name, letter in table.items():
        folded = tokens(name)
        if folded:
            LETTERS[folded[0]] = letter

_SPACE = {tokens(w)[0] for w in ["space", "સ્પેસ", "स्पेस"]}
_DOUBLE = {tokens(w)[0] for w in ["double", "ડબલ", "डबल"]}


def spell(text: str) -> str | None:
    """The spelled name in Latin capitals, or None if this is not a spelling."""
    words = tokens(fold(text).replace("-", " ").replace(".", " ").replace(",", " "))
    out: list[str] = []
    letters = 0
    double = False
    for w in words:
        if w in _SPACE:
            if out and out[-1] != " ":
                out.append(" ")
            continue
        if w in _DOUBLE:
            double = True
            continue
        letter = LETTERS.get(w)
        if letter is None:
            return None  # not a letter: never guess
        out.append(letter * 2 if double else letter)
        letters += 2 if double else 1
        double = False
    if letters < 2 or double:
        return None
    return "".join(out).strip()


def letter_by_letter(name: str) -> str:
    """ "ZAVER CHAND" -> "Z-A-V-E-R / C-H-A-N-D", for the read-back."""
    return " / ".join("-".join(word) for word in name.split())
