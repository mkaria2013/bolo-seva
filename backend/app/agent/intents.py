"""Global intents: allowed in any state (tasks B3.4, B3.5).

The orchestrator checks them before it reads an answer, in this order:

    language change -> scam signal -> stop -> correction -> repeat -> help

* Language change: a language name plus a speech word.
  "हिंदी में बोलो", "ગુજરાતીમાં વાત કરો", "मराठीत बोला", "speak in English".
* Stop: "બંધ કરો", "रुको", "थांबा", "stop".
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

from app.agent.yesno import NO_PHRASES, YES_PHRASES
from app.forms.models import FieldDef, Language
from app.language.normalize import phrase_in, tokens


class IntentKind(StrEnum):
    NONE = "none"
    LANGUAGE_CHANGE = "language_change"
    STOP = "stop"
    CORRECTION = "correction"
    CHANGE_FORM = "change_form"
    REPEAT = "repeat"
    # "Go back", "what was the question before": the box answered last, with no box named.
    GO_BACK = "go_back"
    HELP = "help"
    # The customer mentions an OTP, a card PIN, a password or a scam call.
    SCAM_SIGNAL = "scam_signal"
    # "I don't have it" / "ask me later", said instead of the value of a box.
    DONT_HAVE = "dont_have"
    LATER = "later"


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
    Language.EN: ["અંગ્રેજી", "ઇંગ્લિશ", "ઈંગ્લીશ", "अंग्रेजी", "इंग्लिश", "इंग्रजी", "english"],
    Language.MR: ["मराठी", "મરાઠી", "marathi"],
}
# Marathi is not in the language switch on the screen by default, so its name
# said alone ("मराठी") is a request too. The other languages keep their rule:
# the name needs a speech word or an ending ("हिंदी में", "ગુજરાતીમાં").
_BARE_NAME_SWITCHES = {Language.MR}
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
        # Marathi: "मराठीत बोला", "हिंदी मध्ये बोला", "भाषा बदला"
        "बोला", "बोलू", "बोलूया", "मध्ये", "करा", "बदला",
    ])
}

# While the customer answers a box, "in", "me", "માં" and "please" are ordinary
# words of an address ("Near English school in Navrangpura"). Only a real
# request to speak another language counts then.
_SPEECH_VERBS = {
    t[0]
    for t in _phrases([
        "બોલો", "બોલ", "બોલજો", "વાત", "ભાષા", "बोलो", "बोलिए", "बात", "भाषा",
        "speak", "talk", "language", "switch", "bolo", "boliye", "bolie", "baat", "vaat", "bhasha",
        "बोला", "बोलू", "बोलूया",
    ])
}
# "ના" is also the Gujarati genitive ("શાળા ના સામે") and "no" is in "House no 12":
# while answering, these alone never make a correction.
_WEAK_CHANGE = {t[0] for t in _phrases(["ના", "नहीं", "no", "na", "नाही"])}
# While answering, a command is a short sentence; an address is not a command.
_ANSWER_COMMAND_MAX = 5

# "બેંક બદલો", "બીજું ફોર્મ", "change form": back to the bank question.
_FORM_WORDS = {
    t[0]
    for t in _phrases([
        "બેંક", "બેન્ક", "ફોર્મ", "સેવા", "बैंक", "फॉर्म", "फ़ॉर्म", "सेवा", "bank", "form", "service",
        "बँक", "बॅंक", "अर्ज",  # Marathi
    ])
}
_OTHER_WORDS = {
    t[0]
    for t in _phrases([
        "બીજી", "બીજું", "બીજો", "દૂસરા", "दूसरा", "दूसरी", "another", "other", "different",
        "दुसरा", "दुसरी", "दुसरे", "दुसरं", "वेगळा", "वेगळे",  # Marathi
    ])
}

_STOP = _phrases([
    "બંધ કરો", "બંધ", "અટકો", "થોભો", "रुको", "बंद करो", "बंद", "ठहरो", "stop", "pause", "wait",
    "थांबा", "थांब", "बंद करा",  # Marathi
])
_REPEAT = _phrases([
    "ફરી બોલો", "ફરીથી", "ફરીથીને", "ફરી", "શું કહ્યું", "પાછું બોલો", "પાછું કહો", "રિપીટ", "રીપીટ", "રિપિટ",
    "સંભળાયું નહીં", "फिर से", "दोबारा", "फिर बोलो", "क्या कहा", "रिपीट",
    "repeat", "again", "say again", "pardon",
    "पुन्हा सांगा", "पुन्हा बोला", "पुन्हा", "परत सांगा", "परत एकदा", "काय म्हणालात", "काय म्हणाला",  # Marathi
])
_WHAT = {w for p in _phrases(["શું", "હેં", "હે", "क्या", "काय", "what", "huh", "sorry"]) for w in p}
# Said to the agent, not as an answer. On a live call "હલો" was printed as the address and
# "હા હા, શું શું પૂછ્યું તમે?" as the country.
_GREETINGS = {w for p in _phrases(["હેલો", "હલો", "હેલ્લો", "hello", "hallo", "हेलो", "हैलो", "हॅलो"]) for w in p}
_ASKED_WHAT = _phrases([
    "શું પૂછ્યું", "શું પૂછો", "શું પૂછ્યું તમે", "શું કહ્યું", "શું બોલ્યા", "શું કહો છો",
    "क्या पूछा", "क्या कहा", "क्या बोला", "काय विचारले", "काय म्हणालात", "what did you ask", "what did you say",
])
_ASK_LONG = 10


def _asks_the_agent(text: str, toks: list[str]) -> bool:
    """A greeting alone, or "what did you ask?": the question is wanted again."""
    if not toks or len(toks) > _ASK_LONG:
        return False
    fillers = _GREETINGS | {w for p in YES_PHRASES + NO_PHRASES for w in p if len(p) == 1}
    if any(tok in _GREETINGS for tok in toks) and all(tok in fillers for tok in toks):
        return True
    return _any_phrase(_ASKED_WHAT, toks)


_HELP = _phrases([
    "મદદ", "સમજાયું નહીં", "સમજ ન પડી", "ખબર નથી", "मदद", "समझ नहीं", "समझा नहीं", "पता नहीं",
    "help", "dont understand", "don't understand", "samajh nahi",
    "मदत", "समजले नाही", "समजलं नाही", "कळले नाही", "कळलं नाही", "माहीत नाही", "माहित नाही",  # Marathi
])
_CHANGE = {
    t[0]
    for t in _phrases([
        "ના", "ખોટો", "ખોટું", "ખોટુ", "ખોટી", "બદલો", "બદલવો", "બદલવું", "સુધારો",
        "नहीं", "गलत", "बदलो", "बदलना", "सुधारो",
        "no", "wrong", "change", "fix", "edit", "incorrect",
        # Marathi: "चुकीचे" (wrong), "बदला" (change), "दुरुस्त करा" (correct it)
        "नाही", "चूक", "चुक", "चुकीचे", "चुकीचं", "चुकीचा", "चुकीची", "चुकला", "चुकले", "चुकली",
        "बदला", "बदलायचे", "बदलायचं", "बदलायचा", "बदलायची", "दुरुस्त", "सुधारा",
    ])
}
# Label words that say nothing about which field is meant.
_GENERIC_LABEL_WORDS = {
    t[0]
    for t in _phrases([
        "નંબર", "नंबर", "number", "no", "of", "the", "(inr)", "inr", "₹", "કા", "का",
        "क्रमांक", "चा", "ची", "चे",  # Marathi
    ])
}


# --- Scam guard ---------------------------------------------------------------
# Words nobody needs to fill a paper form. Hearing one means the customer may
# be in the middle of a fraud ("someone called and asked for my OTP"), so the
# agent stops and warns, whatever it was asking.
_SCAM_STRONG = _phrases([
    "otp", "o t p", "ઓટીપી", "ઓ ટી પી", "ओटीपी", "ओ टी पी", "one time password",
    "cvv", "સીવીવી", "सीवीवी", "mpin", "m pin", "upi pin", "atm pin", "card pin",
    "એટીએમ પિન", "યુપીઆઈ પિન", "एटीएम पिन", "यूपीआई पिन",
    "password", "પાસવર્ડ", "पासवर्ड",
    # Marathi spellings. "ओटीपी" and "पासवर्ड" are the Hindi entries above. Never "पिन"
    # alone: that is the PIN code of an address.
    "सीव्हीव्ही", "यूपीआय पिन", "युपीआय पिन", "एटीएमचा पिन", "कार्डचा पिन", "एमपिन",
])
# Weaker signs. They are ordinary words in an address or a name, so they
# count only when the customer is not giving the value of a box.
_SCAM_WEAK = _phrases([
    "lottery", "લોટરી", "लॉटरी", "लाटरी",
    "kyc call", "kyc update call", "account block", "account blocked", "account will be blocked",
    "ખાતું બ્લોક", "ખાતું બંધ થઈ જશે", "खाता ब्लॉक", "खाता बंद हो जाएगा",
    "કોઈએ ફોન કર્યો", "કોઈનો ફોન આવ્યો", "किसी ने फोन किया", "किसी का फोन आया", "someone called me",
    "પૈસા માગે છે", "પૈસા માંગે છે", "पैसे मांग रहा", "पैसे माँग रहा", "asking for money", "asked for money",
    # Marathi
    "खाते ब्लॉक", "खाते बंद होईल", "खाते बंद होणार", "कोणीतरी फोन केला", "कुणीतरी फोन केला",
    "कोणाचा तरी फोन आला", "पैसे मागत", "पैसे मागतो", "पैसे मागते", "पैसे मागितले",
])


def is_scam_signal(text: str, *, answering: bool = False) -> bool:
    """True when the words point at an OTP, a card PIN, a password or a scam call."""
    toks = tokens(text)
    if _any_phrase(_SCAM_STRONG, toks):
        return True
    return not answering and _any_phrase(_SCAM_WEAK, toks)


def looks_like_otp(text: str) -> bool:
    """True for a bare run of six digits: what an OTP looks like when it is read out."""
    toks = tokens(text)
    return bool(toks) and all(tok.isdigit() for tok in toks) and len("".join(toks)) == 6


# Said instead of an answer. A customer who does not have a PAN card, or does
# not remember a PIN code, must not be stuck on that box for ever.
_DONT_HAVE = _phrases([
    "નથી", "મારી પાસે નથી", "પાસે નથી", "યાદ નથી", "નથી યાદ", "નથી ખબર",
    "नहीं है", "मेरे पास नहीं", "पास नहीं है", "याद नहीं", "नहीं पता",
    "dont have", "don't have", "do not have", "i dont have it", "not with me", "dont remember", "don't remember",
    # Marathi. Never "नाही" alone: that is a plain no.
    "नाही आहे", "नाहीये", "माझ्याकडे नाही", "जवळ नाही", "आठवत नाही", "लक्षात नाही", "नाही माहीत", "नाही माहित",
])
_LATER = _phrases([
    "પછી", "પછીથી", "પછી પૂછો", "પછી કહીશ", "બાદમાં", "આગળ વધો",
    "बाद में", "बाद में पूछो", "बाद में बताऊँगा", "आगे बढ़ो",
    "later", "ask later", "ask me later", "skip", "skip this", "next", "not now",
    # Marathi
    "नंतर", "नंतर विचारा", "नंतर सांगतो", "नंतर सांगते", "नंतर सांगेन", "पुढे चला", "पुढे जा",
])
# A real answer of this length is not "I don't have it".
_SKIP_MAX_WORDS = 5


def skip_intent(text: str) -> IntentKind | None:
    """DONT_HAVE or LATER when these words are that and nothing else; else None."""
    toks = tokens(text)
    if not toks or len(toks) > _SKIP_MAX_WORDS:
        return None
    for phrases, kind in ((_LATER, IntentKind.LATER), (_DONT_HAVE, IntentKind.DONT_HAVE)):
        for phrase in sorted(phrases, key=len, reverse=True):
            if not phrase_in(phrase, toks):
                continue
            # The rest may only be filler ("મારી", "અત્યારે", "i", "it"): never part of a value.
            rest = [tok for tok in toks if tok not in phrase and tok not in _SKIP_FILLER]
            if not rest:
                return kind
    return None


_SKIP_FILLER = {
    t[0]
    for t in _phrases([
        "i", "it", "this", "that", "one", "now", "please", "me", "sorry", "ok",
        "મારી", "મારે", "એ", "આ", "અત્યારે", "હમણાં", "તે", "મને",
        "मेरे", "मुझे", "यह", "वह", "अभी", "तो", "जी",
        "माझ्याकडे", "मला", "आत्ता", "आता", "सध्या", "ते", "हे", "आहे",  # Marathi
    ])
}


def is_change_word(token: str) -> bool:
    """True for a folded word that says "wrong" or "change": "ખોટું", "गलत", "wrong"."""
    return token in _CHANGE


def _language_target(toks: list[str]) -> Language | None:
    for lang, names in _LANGUAGE_NAMES_FOLDED.items():
        if any(tok.startswith(name) for tok in toks for name in names):
            return lang
    return None


# "Go back". A person does not know the form's names for its boxes; they know they want the
# one before. Said in the customer's own words on a live call: "પાછળનો સવાલ પાછો પૂછો",
# "આની પહેલા શું પૂછ્યું તું", "આની પહેલાનો પ્રશ્ન શું હતો".
_BACK = _phrases([
    "પાછા", "પાછો", "પાછી", "પાછું", "પાછલો", "પાછલા", "પાછલું", "પાછળનો", "પાછળનું", "પહેલાનો", "પહેલાંનો",
    "પહેલાનું", "પહેલાંનું", "આની પહેલા", "આની પહેલાં", "એની પહેલા", "એની પહેલાં", "આગળનો", "આગળનું",
    "पीछे", "वापस", "पिछला", "पिछले", "इससे पहले", "पहले वाला", "मागे", "मागचा", "मागील",
    "go back", "back", "previous", "before this",
])
# In a longer sentence it must also speak of a question or an answer: "મંદિર પાછળ, સ્ટેશન
# રોડ" and "પાછા ફરતા રસ્તે" are addresses.
_BACK_ABOUT = ("સવાલ", "પ્રશ્ન", "જવાબ", "પૂછ", "શું હતું", "બદલ", "સુધાર", "सवाल", "प्रश्न", "जवाब", "पूछ", "क्या था",
               "बदल", "question", "answer", "ask", "asked", "change")
_BACK_SHORT = 3
_BACK_LONG = 8


def is_go_back(toks: list[str]) -> bool:
    if not toks or len(toks) > _BACK_LONG:
        return False
    said = " ".join(toks)
    if not (_any_phrase(_BACK, toks) or ("પહેલો" in toks and "સવાલ" in toks)):
        return False
    if _any_phrase(_phrases(["પાછું બોલો", "પાછું કહો"]), toks):
        return False  # "say it back": the same question again
    return len(toks) <= _BACK_SHORT or any(word in said for word in _BACK_ABOUT)


def _any_phrase(phrases: list[list[str]], toks: list[str]) -> bool:
    return any(phrase_in(p, toks) for p in phrases)


# Short and long i and u, which speech-to-text swaps freely: "મોબાઈલ" for the label's
# "મોબાઇલ" named no box at all (website voice test, 10 December 2026). Used only to
# match a box's name.
_VOWEL_LENGTH = str.maketrans({"ઈ": "ઇ", "ી": "િ", "ઊ": "ઉ", "ૂ": "ુ", "ई": "इ", "ी": "ि", "ऊ": "उ", "ू": "ु"})


def _same_length(toks: list[str]) -> list[str]:
    return [t.translate(_VOWEL_LENGTH) for t in toks]


def match_field_by_label(
    toks: list[str], fields: Sequence[FieldDef], *, whole: bool = False, loose: bool = False
) -> tuple[str | None, int]:
    """The field whose label the text names, and the score. Ties give None.

    ``whole``: a label counts only if all its meaningful words are said, so
    "ગાર્ડિયન નામ" does not name "પૂરું નામ" just because both have "નામ".
    """
    scores: dict[str, int] = {}
    toks = _same_length(toks)
    for f in fields:
        best = 0
        for label in (f.label.en, f.label.gu, f.label.hi, f.label.mr, f.id.replace("_", " ")):
            if not label:
                continue
            lt = _same_length(tokens(label))
            if phrase_in(lt, toks):
                best = max(best, 10 + len(lt))
                continue
            meaningful = [t for t in lt if t not in _GENERIC_LABEL_WORDS and len(t) > 1]
            # ``loose``: the answer to "which box?". "પત્રવ્યવહાર" names "પત્રવ્યવહારનું સરનામું".
            hits = sum(
                1 for t in meaningful
                if any(x.startswith(t) or (loose and len(x) >= 4 and t.startswith(x)) for x in toks)
            )
            if whole and hits < len(meaningful):
                continue
            best = max(best, hits)
        if best:
            scores[f.id] = best
    if not scores:
        return None, 0
    top = max(scores.values())
    winners = [fid for fid, s in scores.items() if s == top]
    if loose and winners:
        return winners[0], top  # "સરનામું" names three boxes: the first of them, not "which box?" again
    return (winners[0] if len(winners) == 1 else None), top


def detect_intent(text: str, fields: Sequence[FieldDef] = (), *, answering: bool = False) -> Intent:
    """``answering``: the customer is giving the value of a box (no read-back open).

    An answer can contain any word ("House no 12, opposite mobile tower",
    "Help line building", "Near English school in Navrangpura"), so then a
    command must be short and explicit, and never a lone "ના"/"no".
    """
    toks = tokens(text)
    if not toks:
        return NONE
    short = len(toks) <= _ANSWER_COMMAND_MAX

    target = _language_target(toks)
    if target is not None:
        names = _LANGUAGE_NAMES_FOLDED[target]
        attached = any(tok.startswith(n) and tok != n for tok in toks for n in names)
        asked = (_SPEECH_VERBS & set(toks)) if answering else (_SPEECH_WORDS & set(toks))
        bare = target in _BARE_NAME_SWITCHES and not answering and len(toks) == 1
        if (attached and (short or not answering)) or asked or bare:
            return Intent(IntentKind.LANGUAGE_CHANGE, language=target)

    # Before everything but the language: a warning about fraud cannot wait.
    if is_scam_signal(text, answering=answering):
        return Intent(IntentKind.SCAM_SIGNAL)

    if _any_phrase(_STOP, toks) and len(toks) <= 3:
        return Intent(IntentKind.STOP)

    # A short request naming the bank or the form with a change word: "બેંક બદલો".
    strong_change = _CHANGE - _WEAK_CHANGE
    if len(toks) <= 4 and (_FORM_WORDS & set(toks)) and ((strong_change | _OTHER_WORDS) & set(toks)):
        return Intent(IntentKind.CHANGE_FORM)

    change = _CHANGE & set(toks)
    if answering:
        change -= _WEAK_CHANGE
    if change and fields:
        field_id, score = match_field_by_label(toks, fields, whole=True)
        # While answering, a long sentence is a correction only if it names a box in full.
        if score and (not answering or short or score >= 10):
            return Intent(IntentKind.CORRECTION, field_id=field_id)

    if is_go_back(toks):
        return Intent(IntentKind.GO_BACK)
    if _asks_the_agent(text, toks):
        return Intent(IntentKind.REPEAT)
    if len(toks) == 1 and toks[0] in _WHAT:
        return Intent(IntentKind.REPEAT)  # "શું?": not heard. On a live call it was written as the country.
    if _any_phrase(_REPEAT, toks) and len(toks) <= 4:
        return Intent(IntentKind.REPEAT)
    # "help" or "મદદ" is a short plea; "Help line building, Ring road" is an address.
    if _any_phrase(_HELP, toks) and (len(toks) <= 3 or not answering):
        return Intent(IntentKind.HELP)
    return NONE
