"""The boxes the customer may add: "ઈમેલ ઉમેરો", "PAN પણ લખો".

A form has boxes nobody must fill. They are offered once ("anything else?")
and can be asked for at any time with an add word. The words that name such a
box, and the rule that adding one opens the read-back and the final yes again,
are kept together here.
"""

from __future__ import annotations

from app.agent.handlers.common import _Turn
from app.agent.intents import match_field_by_label
from app.agent.planner import Plan
from app.agent.state_machine import Step
from app.agent.strings import loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.db.models import SessionState
from app.forms.models import InputSource, Language
from app.forms.pack import FormPack
from app.language.normalize import phrase_in, tokens

# ---- optional boxes: "ઈમેલ ઉમેરો", "PAN પણ લખો" --------------------------------
_ADD_WORDS = {w for p in ["ઉમેરો", "ઉમેરવું", "ઉમેરવો", "ઉમેરવી", "પણ લખો", "add", "also", "जोड़ो", "जोड़ें", "भी लिखो", "जोडा", "पण लिहा", "टाका"] for w in tokens(p)}
_DONE_WORDS = {w for p in ["બસ", "કંઈ નહીં", "કશું નહીં", "nothing", "done", "बस", "कुछ नहीं", "काही नाही", "काही नको"] for w in tokens(p)}
_OPTIONAL_SYNONYMS = {
    "email": ["ઈમેલ", "ઇમેલ", "મેઇલ", "email", "e-mail", "mail", "ईमेल"],
    "pan_no": ["પાન", "pan", "पैन", "पॅन"],
    "landline": ["લેન્ડલાઇન", "ફોન", "landline", "phone", "telephone", "लैंडलाइन", "फ़ोन", "लँडलाइन", "फोन"],
    "passport_no": ["પાસપોર્ટ", "passport", "पासपोर्ट"],
    "title": ["સંબોધન", "શ્રી", "શ્રીમતી", "title", "mr", "mrs", "संबोधन"],
    "qualification": ["અભ્યાસ", "ભણતર", "education", "qualification", "पढ़ाई", "शिक्षा", "शिक्षण"],
    "internet_banking": ["ઇન્ટરનેટ", "નેટ બેંકિંગ", "internet", "net banking", "इंटरनेट", "नेट बँकिंग"],
    "sms_alert": ["એસએમએસ", "sms", "એલર્ટ", "alert", "एसएमएस"],
    "nationality": ["રાષ્ટ્રીયતા", "nationality", "राष्ट्रीयता", "राष्ट्रीयत्व"],
    "applicant_middle_name": ["વચલું નામ", "middle name", "बीच का नाम", "मधले नाव"],
    "mother_first_name": ["માતા", "માતાનું નામ", "મમ્મી", "mother", "माँ", "माता", "आई", "आईचे नाव"],
}


def _optional_named(text: str, pack: FormPack, p: Plan, *, require_add_word: bool) -> str | None:
    """The optional box the words name, or None. Anytime, an add word is needed
    ("ઈમેલ ઉમેરો"); after "anything else?", the box's name alone is enough."""
    if not p.optional:
        return None
    toks = tokens(text)
    if require_add_word and not (_ADD_WORDS & set(toks)):
        return None
    fields = [f for f in pack.fieldmap.fields if f.id in p.optional]
    hits = [fid for fid in p.optional if any(phrase_in(tokens(syn), toks) for syn in _OPTIONAL_SYNONYMS.get(fid, []) if tokens(syn))]
    if len(hits) == 1:
        return hits[0]
    field_id, score = match_field_by_label(toks, fields, whole=True)
    return field_id if score else None


def _optional_examples(pack: FormPack, p: Plan, lang: Language, count: int = 5) -> str:
    labels = [loc(f.label, lang) for fid in p.optional[:count] if (f := pack.fieldmap.get(fid)) is not None]
    return ", ".join(labels)


class OptionalMixin:
    """The OPTIONAL_PICK state, and "add this box" said at any time."""

    def _hear_optional(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The OPTIONAL_PICK state's answer. Without a form and a plan there is no box to add."""
        if pack is not None and p is not None:
            self._optional_answer(s, pack, p, text, turn)

    def _ask_optional(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The OPTIONAL_PICK state's question, or None when there is no form to add a box to."""
        if pack is not None and p is not None:
            key = "optional_more" if s.extra_fields else "optional_ask"
            return t(key, s.language, options=_optional_examples(pack, p, s.language))
        return None

    def _add_optional(self, s: SessionState, pack: FormPack, field_id: str, turn: _Turn) -> None:
        if field_id not in s.extra_fields:
            s.extra_fields.append(field_id)
        s.read_back_ok = s.confirmed = False  # a new box: the read-back and the final yes again
        s.delivery_stage = s.delivery_channel = s.delivery_to = None
        f = pack.fieldmap.get(field_id)
        turn.say(t("optional_added", s.language, label=loc(f.label if f else None, s.language)))
        self._audit(s, "optional_added", detail={"field_id": field_id})

    def _optional_answer(self, s: SessionState, pack: FormPack, p: Plan, text: str, turn: _Turn) -> None:
        lang = s.language
        chosen = _optional_named(text, pack, p, require_add_word=False)
        if chosen is not None:
            self._add_optional(s, pack, chosen, turn)
            return
        yn = read_yes_no(text)
        if yn is YesNo.NO or _DONE_WORDS & set(tokens(text)):
            s.optional_done = True
            return
        # "હા" without a box, or a word that names no box: ask which.
        turn.say(t("optional_which", lang, options=_optional_examples(pack, p, lang)))
        turn.ask = False
