"""Global intents: allowed in any state (tasks B3.4, B3.5).

The orchestrator checks them before it reads an answer, in this order:

    language change -> stop -> correction -> repeat -> help

* Language change: a language name plus a speech word.
  "हिंदी में बोलो", "ગુજરાતીમાં વાત કરો", "speak in English".
* Stop: "બંધ કરો", "रुको", "stop".
* Correction: a "wrong / change" word plus the label of a field.
  "ના, મોબાઇલ નંબર ખોટો છે" -> the mobile field. "ના" alone is a plain "no",
  not a correction. If two fields match equally, ``field_id`` is None and the
  agent asks which one.
* Repeat: "ફરી બોલો", "फिर से", "repeat".
* Help: "મદદ", "समझ नहीं आया", "help".
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.forms.models import FieldDef, Language
from app.language.normalize import phrase_in, tokens


class IntentKind(StrEnum):
    NONE = "none"
    LANGUAGE_CHANGE = "language_change"
    STOP = "stop"
    CORRECTION = "correction"
    REPEAT = "repeat"
    HELP = "help"


@dataclass(frozen=True)
class Intent:
    kind: IntentKind
    field_id: str | None = None
    language: Language | None = None


NONE = Intent(IntentKind.NONE)


def _phrases(words: Sequence[str]) -> list[list[str]]:
    return [tokens(w) for w in words]


# Language names. A token that starts with the name also counts: "હિન્દીમાં", "ગુજરાતીમાં".
_LANGUAGE_NAMES: dict[Language, list[str]] = {
    Language.HI: ["હિન્દી", "હિંદી", "हिंदी", "हिन्दी", "hindi"],
    Language.GU: ["ગુજરાતી", "गुजराती", "gujarati"],
    Language.EN: ["અંગ્રેજી", "ઇંગ્લિશ", "ઈંગ્લીશ", "अंग्रेजी", "इंग्लिश", "english"],
}
_LANGUAGE_NAMES_FOLDED = {
    lang: [tokens(n)[0] for n in names] for lang, names in _LANGUAGE_NAMES.items()
}
_SPEECH_WORDS = {
    t[0]
    for t in _phrases([
        "બોલો", "બોલ", "બોલજો", "વાત", "કરો", "માં", "ભાષા", "બદલો",
        "बोलो", "बोलिए", "बात", "करो", "में", "भाषा", "बदलो",
        "speak", "talk", "in", "language", "switch", "change", "please",
        # Hinglish and Gujlish typed in Latin letters
        "bolo", "boliye", "bolie", "mein", "me", "ma", "maa", "baat", "vaat", "karo", "bhasha",
    ])
}

_STOP = _phrases(["બંધ કરો", "બંધ", "અટકો", "થોભો", "रुको", "बंद करो", "बंद", "ठहरो", "stop", "pause", "wait"])
_REPEAT = _phrases([
    "ફરી બોલો", "ફરીથી", "ફરી", "શું કહ્યું", "फिर से", "दोबारा", "फिर बोलो", "क्या कहा",
    "repeat", "again", "say again", "pardon",
])
_HELP = _phrases([
    "મદદ", "સમજાયું નહીં", "સમજ ન પડી", "ખબર નથી", "मदद", "समझ नहीं", "समझा नहीं", "पता नहीं",
    "help", "dont understand", "don't understand", "samajh nahi",
])
_CHANGE = {
    t[0]
    for t in _phrases([
        "ના", "ખોટો", "ખોટું", "ખોટુ", "ખોટી", "બદલો", "બદલવો", "બદલવું", "સુધારો",
        "नहीं", "गलत", "बदलो", "बदलना", "सुधारो",
        "no", "wrong", "change", "fix", "edit", "incorrect",
    ])
}
# Label words that say nothing about which field is meant.
_GENERIC_LABEL_WORDS = {
    t[0] for t in _phrases(["નંબર", "नंबर", "number", "no", "of", "the", "(inr)", "inr", "₹", "કા", "का"])
}


def _language_target(toks: list[str]) -> Language | None:
    for lang, names in _LANGUAGE_NAMES_FOLDED.items():
        if any(tok.startswith(name) for tok in toks for name in names):
            return lang
    return None


def _any_phrase(phrases: list[list[str]], toks: list[str]) -> bool:
    return any(phrase_in(p, toks) for p in phrases)


def match_field_by_label(toks: list[str], fields: Sequence[FieldDef]) -> tuple[str | None, int]:
    """The field whose label the text names, and the score. Ties give None."""
    scores: dict[str, int] = {}
    for f in fields:
        best = 0
        for label in (f.label.en, f.label.gu, f.label.hi, f.id.replace("_", " ")):
            if not label:
                continue
            lt = tokens(label)
            if phrase_in(lt, toks):
                best = max(best, 10 + len(lt))
                continue
            meaningful = [t for t in lt if t not in _GENERIC_LABEL_WORDS and len(t) > 1]
            hits = sum(1 for t in meaningful if any(x.startswith(t) for x in toks))
            best = max(best, hits)
        if best:
            scores[f.id] = best
    if not scores:
        return None, 0
    top = max(scores.values())
    winners = [fid for fid, s in scores.items() if s == top]
    return (winners[0] if len(winners) == 1 else None), top


def detect_intent(text: str, fields: Sequence[FieldDef] = ()) -> Intent:
    toks = tokens(text)
    if not toks:
        return NONE

    target = _language_target(toks)
    if target is not None:
        names = _LANGUAGE_NAMES_FOLDED[target]
        attached = any(tok.startswith(n) and tok != n for tok in toks for n in names)
        if attached or (_SPEECH_WORDS & set(toks)):
            return Intent(IntentKind.LANGUAGE_CHANGE, language=target)

    if _any_phrase(_STOP, toks) and len(toks) <= 3:
        return Intent(IntentKind.STOP)

    if _CHANGE & set(toks) and fields:
        field_id, score = match_field_by_label(toks, fields)
        if score:
            return Intent(IntentKind.CORRECTION, field_id=field_id)

    if _any_phrase(_REPEAT, toks) and len(toks) <= 4:
        return Intent(IntentKind.REPEAT)
    if _any_phrase(_HELP, toks):
        return Intent(IntentKind.HELP)
    return NONE
