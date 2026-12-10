"""Yes or no, in Gujarati, Hindi, Marathi and English.

"હા", "हाँ", "हो", "yes" -> YES. "ના", "नहीं", "नाही", "no" -> NO. Both, or neither -> UNCLEAR.
"ઠીક નથી" and "ठीक नहीं" contain a yes word and a no word, so they are UNCLEAR:
the agent asks again rather than guess.
"""

from __future__ import annotations

from enum import StrEnum

from app.language.normalize import fold, phrase_in, tokens


class YesNo(StrEnum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


_YES = [
    "હા", "હાં", "હાજી", "હા જી", "બરાબર", "સાચું", "સાચુ", "સાચી", "ઠીક", "ચાલશે", "જી",
    "हां", "हा", "जी", "जी हां", "सही", "ठीक", "ठीक है", "बिल्कुल", "बराबर",
    "yes", "yeah", "yep", "ok", "okay", "correct", "right", "sure", "haan", "han", "ha", "ji",
    "ઓકે", "ઓક", "સારું", "સારુ", "બિલકુલ", "ओके", "बिलकुल", "सही है", "ya", "yup", "sahi",
    # Marathi. "हो" is not here: it is also a Hindi verb form, see ``_leading_ho``.
    "होय", "बरोबर", "बरोबर आहे", "ठीक आहे", "चालेल", "नक्की",
    # "Go ahead". The agent's own consent question is "આગળ વધીએ?", and a caller answers
    # in its words: on a voice test "આગળ વધો" was asked again twenty times.
    "આગળ વધો", "આગળ વધીએ", "આગળ ચાલો", "ચાલો", "आगे बढ़ो", "आगे बढ़िए", "आगे बढ़ें", "आगे चलो", "चलो",
    "पुढे चला", "पुढे जा", "पुढे जाऊ", "चला", "go ahead", "proceed", "carry on",
]
_NO = [
    "ના", "નહીં", "નહિ", "નથી", "ખોટું", "ખોટુ", "ખોટો", "ખોટી",
    "नहीं", "नही", "ना", "गलत", "मत",
    "no", "nope", "wrong", "incorrect", "nahi", "nahin", "na",
    # Marathi
    "नाही", "नको", "चूक", "चुक", "चुकीचे", "चुकीचं", "चुकीचा", "चुकीची", "चुकले", "चुकलं",
]
YES_PHRASES = [tokens(w) for w in _YES]
NO_PHRASES = [tokens(w) for w in _NO]


# "not correct", "don't know": a negation turns a yes word into no, and a no word unclear.
_NEGATORS = {"not", "dont", "don't", "never", "isnt", "isn't"}
# "ખોટું નથી" (not wrong), "गलत नहीं", "चूक नाही": a double negative. Ask again; never guess.
_TRAILING_NOT = {"નથી", "નહીં", "नहीं", "नही", "नाही"}
_KNOW = {"ખબર", "पता", "know", "sure", "malum", "khabar", "माहीत", "माहित", "ठाऊक"}

# The Marathi yes. In Hindi "हो" is a verb form ("ठीक हो गया", "गलत हो तो"), so
# it is a yes only as the first word of the answer ("हो", "हो, बरोबर आहे"), and
# never in front of a Hindi verb ("हो गया", "हो सकता है").
_HO = "हो"
_HO_GOES_ON = {
    tokens(w)[0]
    for w in [
        "गया", "गई", "गयी", "गए", "गये", "सकता", "सकती", "सकते", "रहा", "रही", "रहे", "जाएगा", "जाएगी",
        "जाए", "जाता", "जाती", "चुका", "चुकी", "तो", "पाया", "पाएगा", "कर", "करके",
    ]
}


def _leading_ho(toks: list[str]) -> bool:
    """True when the answer opens with the Marathi "हो" (yes), not a Hindi verb."""
    if not toks or toks[0] != _HO:
        return False
    return len(toks) == 1 or toks[1] not in _HO_GOES_ON


# "No problem": a yes that is said with a word for no. Heard on a live call at a
# read-back ("હા, વાંધો નહીં"), where it was taken for a new address and printed.
_NO_PROBLEM = [
    tokens(w)
    for w in (
        "વાંધો નહીં", "વાંધો નથી", "વાંધો નહિ", "કોઈ વાંધો નહીં", "કોઈ વાંધો નથી",
        "कोई बात नहीं", "कोई दिक्कत नहीं", "हरकत नाही", "काही हरकत नाही", "no problem", "no issue",
    )
]


def read_yes_no(text: str) -> YesNo:
    toks = tokens(text)
    for phrase in _NO_PROBLEM:
        if phrase_in(phrase, toks):
            rest = [tok for tok in toks if tok not in phrase]
            other_no = any(phrase_in(p, rest) for p in NO_PHRASES)
            return YesNo.UNCLEAR if other_no else YesNo.YES
    yes = any(phrase_in(p, toks) for p in YES_PHRASES) or _leading_ho(toks)
    no = any(phrase_in(p, toks) for p in NO_PHRASES)
    negated = any(tok in _NEGATORS for tok in toks)
    if (negated or any(tok in _TRAILING_NOT for tok in toks)) and _KNOW & set(toks):
        return YesNo.UNCLEAR  # "not sure", "નથી ખબર": not an answer
    if negated:
        return YesNo.NO if (yes and not no) or not (yes or no) else YesNo.UNCLEAR
    no_words = [i for i, tok in enumerate(toks) if [tok] in NO_PHRASES and tok not in _TRAILING_NOT]
    if any(i + 1 < len(toks) and toks[i + 1] in _TRAILING_NOT for i in no_words):
        return YesNo.UNCLEAR
    if yes and not no:
        return YesNo.YES
    if no and not yes:
        return YesNo.NO
    return YesNo.UNCLEAR


def is_yes_or_no_word(token: str) -> bool:
    t = fold(token)
    return [t] in YES_PHRASES or [t] in NO_PHRASES or t == _HO
