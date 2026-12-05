"""Which language the agent speaks, turn by turn (tasks B2.3, B2.4).

PROPOSED POLICY. docs/design-rules.md points to "section 6A of the original master prompt",
which is not in the repository. Review this with the team.

1. An explicit request ("हिंदी में बोलो") switches at once and locks the
   language. ``agent/intents.py`` detects it; this module does not.
2. An implicit switch needs a full sentence in another script: at least 3
   words (4 for English, with at least one common English word), and a
   detection confidence of at least 0.8.
3. A locked session does not switch implicitly. Only a new explicit request
   changes it.
4. Short-answer guard. These are never a language signal:
   - an answer to a name field (people say names in any script)
   - an answer to a yes/no question
   - 2 words or fewer, digits, "ok", "haan", "ji"
5. The switch applies to the reply of the same turn: the user speaks Hindi,
   the agent answers in Hindi.
6. Hindi and Marathi are written in the same script, so rule 2 cannot tell
   them apart. ``detect`` reads marker words ("आहे", "नाही", "माझे" against
   "है", "नहीं", "मेरा"). From Gujarati or English, Devanagari text goes to
   the one with more marker words (Hindi when there is none, as before).
   Between Hindi and Marathi a switch needs two marker words of the other
   language and none of the current one. Devanagari text with no marker word
   (a place, an amount) never moves a Marathi session to Hindi.
"""

from __future__ import annotations

from app.forms.models import FieldType, Language
from app.language.detect import detect, marker_counts
from app.language.normalize import fold, tokens

MIN_WORDS = 3
MIN_WORDS_EN = 4
MIN_CONFIDENCE = 0.8
# Hindi <-> Marathi: how many words of the other language a sentence needs.
MIN_MARKERS = 2
_SAME_SCRIPT = {Language.HI, Language.MR}

_ACKS = {fold(w) for w in ("ok", "okay", "haan", "han", "ha", "ji", "yes", "no", "hmm", "theek")}
_EN_COMMON = {
    "i", "my", "me", "is", "the", "a", "to", "want", "please", "can", "you", "in",
    "of", "and", "for", "open", "account", "name", "speak", "this", "it", "what",
}


def is_short_answer(text: str) -> bool:
    toks = tokens(text)
    if len(toks) <= 2:
        return True
    if all(t.isdigit() or t in _ACKS for t in toks):
        return True
    return False


def decide_language(
    current: Language,
    text: str,
    *,
    locked: bool = False,
    field_type: FieldType | None = None,
    expecting_yes_no: bool = False,
) -> Language:
    """The session language after this utterance. Implicit switches only."""
    # A name or a free-text answer (an address, a city) is data, not a choice of
    # language: "12 Gandhi Road, behind the old tank" must not switch to English.
    if locked or expecting_yes_no or field_type in (FieldType.NAME, FieldType.TEXT):
        return current
    if is_short_answer(text):
        return current
    det = detect(text)
    if det.language is None or det.language == current or det.confidence < MIN_CONFIDENCE:
        return current
    toks = tokens(text)
    if det.language is Language.EN:
        if len(toks) < MIN_WORDS_EN or not (_EN_COMMON & set(toks)):
            return current
    elif len(toks) < MIN_WORDS:
        return current
    if {current, det.language} == _SAME_SCRIPT:
        # Hindi and Marathi share the script and many words ("बैंक", "खाता",
        # "नंबर", every number in digits), so the letters prove nothing. Move
        # only on two words that the other language alone has, and on none of
        # the current one: one borrowed word must not flip the conversation.
        marathi, hindi = marker_counts(text)
        theirs, ours = (marathi, hindi) if det.language is Language.MR else (hindi, marathi)
        if theirs < MIN_MARKERS or ours > 0:
            return current
    return det.language
