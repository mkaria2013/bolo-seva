"""Yes or no, in Gujarati, Hindi and English (task B3.3).

"હા", "हाँ", "yes" -> YES. "ના", "नहीं", "no" -> NO. Both, or neither -> UNCLEAR.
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
]
_NO = [
    "ના", "નહીં", "નહિ", "નથી", "ખોટું", "ખોટુ", "ખોટો", "ખોટી",
    "नहीं", "नही", "ना", "गलत", "मत",
    "no", "nope", "wrong", "incorrect", "nahi", "nahin", "na",
]
YES_PHRASES = [tokens(w) for w in _YES]
NO_PHRASES = [tokens(w) for w in _NO]


# "not correct", "don't know": a negation turns a yes word into no, and a no word unclear.
_NEGATORS = {"not", "dont", "don't", "never", "isnt", "isn't"}
# "ખોટું નથી" (not wrong), "गलत नहीं": a double negative. Ask again; never guess.
_TRAILING_NOT = {"નથી", "નહીં", "नहीं", "नही"}
_KNOW = {"ખબર", "पता", "know", "sure", "malum", "khabar"}


def read_yes_no(text: str) -> YesNo:
    toks = tokens(text)
    yes = any(phrase_in(p, toks) for p in YES_PHRASES)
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
    return [t] in YES_PHRASES or [t] in NO_PHRASES
