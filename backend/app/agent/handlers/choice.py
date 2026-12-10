"""Which bank, and which service of that bank.

The first two questions after consent. How a bank is named in speech ("બરોડા",
"BOB") and the rule that two banks named in one answer is no answer are kept
here, with the lists of banks and services the questions offer. The phone
channel reads the same lists, so the keypad menu and the spoken question can
never disagree.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from app.agent.handlers.common import _Turn
from app.agent.planner import Plan
from app.agent.state_machine import Step
from app.agent.strings import loc, t
from app.db.models import SessionState
from app.forms.models import InputSource, LocalizedText
from app.forms.pack import FormPack
from app.language.enum_match import match_enum
from app.language.normalize import phrase_in, tokens

# How people name a bank besides the name on its forms.
BANK_SYNONYMS: dict[str, list[str]] = {
    "BARB": ["BOB", "B O B", "bank of baroda", "baroda", "baroda bank", "બરોડા", "બડૌદા", "બરોડા બેંક", "बड़ौदा", "बड़ोदा", "बैंक ऑफ बड़ौदा", "बडोदा", "बँक ऑफ बडोदा", "बडोदा बँक"],
}
# The app's own name is in the demo bank's name ("બોલો સેવા ડેમો બેંક"): its words name no bank.
_BANK_STOP_WORDS = {w for p in ["બોલો", "સેવા", "bolo", "seva", "बोलो", "सेवा"] for w in tokens(p)}


def _bank_hits(text: str, names: Mapping[str, LocalizedText]) -> set[str]:
    """Every bank named in the answer: by a word only its name has, or by a synonym.

    ``names`` maps each bank code to its name. A word counts only if it is in
    one bank's name and in no other bank's name, so "બેંક" (in every name) names
    nothing. Words in brackets, such as "(કાલ્પનિક)", words of 2 letters or less,
    and the app's own name are skipped.
    """
    words_of: dict[str, set[str]] = {}
    for code, name in names.items():
        words: set[str] = set()
        for label in (name.en, name.gu, name.hi, name.mr):
            if label:
                words.update(w for w in tokens(re.sub(r"\([^)]*\)", " ", label)) if len(w) > 2)
        words_of[code] = words - _BANK_STOP_WORDS
    answer = tokens(text)
    hits = set()
    for code, words in words_of.items():
        others: set[str] = set()
        for other, w in words_of.items():
            if other != code:
                others |= w
        if set(answer) & (words - others):
            hits.add(code)
        elif any(phrase_in(tokens(syn), answer) for syn in BANK_SYNONYMS.get(code, []) if tokens(syn)):
            hits.add(code)
    return hits


def _match_bank_words(text: str, names: Mapping[str, LocalizedText]) -> str | None:
    """The one bank the answer names ("મારે બરોડા બેંકમાં ખાતું ખોલવું છે"), or None.

    If the answer names two banks, the result is None and the agent asks again.
    It never guesses.
    """
    hits = _bank_hits(text, names)
    return next(iter(hits)) if len(hits) == 1 else None


class ChoiceMixin:
    """The BANK_PICK and SERVICE_PICK states. Needs ``self.packs``."""

    def _hear_bank_pick(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The BANK_PICK state's answer: one bank, or the question again."""
        lang = s.language
        banks = self._banks()
        names = {code: pks[0].source.bank.name for code, pks in banks.items()}
        synonyms = {code: [code, name.en, *BANK_SYNONYMS.get(code, [])] for code, name in names.items()}
        chosen = match_enum(text, names, synonyms) or _match_bank_words(text, names)
        if chosen and (_bank_hits(text, names) - {chosen}):
            chosen = None  # "ડેમો કે બરોડા": two banks named. Ask again; never guess.
        if chosen:
            if len(banks[chosen]) == 1:
                s.form_id = banks[chosen][0].form_id
            else:
                s.bank_code = chosen  # the service answer picks the form
        else:
            turn.say(t("not_understood", lang))

    def _hear_service_pick(
        self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step, text: str, src: InputSource, turn: _Turn
    ) -> None:
        """The SERVICE_PICK state's answer: one service, or the question again."""
        lang = s.language
        choices = self._service_choices(s)
        labels = {key: label for key, (_, _, label) in choices.items()}
        # The whole label, or one word only this service has: "NEFT", "CKYC", "સગીર".
        picked = match_enum(text, labels) or _match_bank_words(text, labels)
        if picked:
            s.form_id, s.service_id = choices[picked][0], choices[picked][1]
        else:
            turn.say(t("not_understood", lang))

    def _ask_bank_pick(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The BANK_PICK state's question: the banks that have a form here."""
        lang = s.language
        if not self.packs.packs:
            return t("no_forms", lang)
        names = ", ".join(loc(pks[0].source.bank.name, lang) for pks in self._banks().values())
        return t("bank_pick_ask", lang, options=names)

    def _ask_service_pick(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str | None:
        """The SERVICE_PICK state's question, or None when there is no service to offer."""
        lang = s.language
        if choices := self._service_choices(s):
            names = ", ".join(loc(label, lang) for _, _, label in choices.values())
            return t("service_pick_ask", lang, options=names)
        return None

    def _banks(self) -> dict[str, list[FormPack]]:
        """Each bank code with its form packs, in pack order. An unlisted pack is not offered."""
        banks: dict[str, list[FormPack]] = {}
        for pk in self.packs.packs.values():
            if not pk.source.listed:
                continue
            banks.setdefault(pk.source.bank.code, []).append(pk)
        return banks

    def _service_choices(self, s: SessionState) -> dict[str, tuple[str, str, LocalizedText]]:
        """The services to offer: the chosen form's, or every form's of the chosen bank.

        Keys are plain ("s0", "s1"...), so the matcher compares the labels only.
        """
        if s.form_id is not None:
            pack = self.packs.get(s.form_id)
            packs = [pack] if pack is not None else []
        elif s.bank_code is not None:
            packs = self._banks().get(s.bank_code, [])
        else:
            packs = []
        items = [(pk.form_id, sid, sv.label) for pk in packs for sid, sv in pk.services.items()]
        return {f"s{i}": item for i, item in enumerate(items)}

    def _only_pack(self) -> FormPack | None:
        return next(iter(self.packs.packs.values())) if len(self.packs.packs) == 1 else None
