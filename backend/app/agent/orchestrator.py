"""One agent turn. This is the border between the conversation engine and the forms and PDF side.

    run_turn(session_id, text, language_hint, source) -> TurnResult

A turn, in order:

 1. Load the session. Mask the transcript for the audit trail.
 2. Global intents first: language change, stop, correction, repeat, help.
 3. Otherwise read the answer for the current state:
    consent (yes/no), bank pick, service pick, a field value, the read-back,
    the final confirmation.
 4. A field value is extracted by its type, validated in code, and then held
    as "pending" until the user says yes. Mobile, Aadhaar and PAN are read
    back digit by digit.
 5. Plan again (rules can add fields), then ask the state machine what is next.
 6. Build the reply in the session language, save the session, return.

The state machine decides the next field. Nothing in this file asks a model.

Functions for the forms and PDF side:

* ``run_turn``            the WebSocket server calls this (section 5.7)
* ``get_session_values``  full, unmasked values for the PDF renderer
* ``is_confirmed``        True only after the explicit final "yes"
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import re
import threading
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.agent.confirm import (
    confirmation_text,
    display_value,
    mask_text,
    mask_value,
    options_text,
)
from app.agent.intents import IntentKind, detect_intent, match_field_by_label
from app.agent.planner import Plan, plan
from app.agent.state_machine import Step, next_step
from app.agent.strings import has, loc, t
from app.agent.yesno import YesNo, is_yes_or_no_word, read_yes_no
from app.language.spelling import letter_by_letter, spell
from app.language.digits import localize_digits
from app.language.numbers import format_inr
from app.agent.assist import Assist
from app.agent.extract import extract
from app.db.models import AuditEvent, Awaiting, PendingValue, SessionState
from app.db.store import SessionStore
from app.forms import filler
from app.forms.models import (
    AgentState,
    CombPlacement,
    FieldDef,
    FieldType,
    FieldValue,
    FormUpdate,
    InputSource,
    Language,
    LinePlacement,
    LocalizedText,
    Progress,
    SessionView,
    TurnResponse,
    TurnResult,
)
from app.forms.pack import FormPack, PackRegistry
from app.language.enum_match import match_enum
from app.language.normalize import phrase_in, tokens
from app.language.session_language import decide_language

YES_NO_STATES = {AgentState.CONSENT, AgentState.SECTION_READ_BACK, AgentState.FINAL_CONFIRM}
OFFER_TYPING_AFTER = 2  # failed answers for one field (B4.1 polishes this)


# Words that only resume after "બંધ કરો"; anything else said then is an answer too.
_RESUME_WORDS = {w for p in ["ચાલુ", "ચાલુ કરો", "આગળ", "આગળ વધો", "continue", "resume", "go on", "जारी", "चालू", "शुरू", "आगे"] for w in tokens(p)}
# How people name a bank besides the name on its forms.
BANK_SYNONYMS: dict[str, list[str]] = {
    "BARB": ["BOB", "B O B", "bank of baroda", "baroda", "baroda bank", "બરોડા", "બડૌદા", "બરોડા બેંક", "बड़ौदा", "बड़ोदा", "बैंक ऑफ बड़ौदा"],
}
# The app's own name is in the demo bank's name ("બોલો સેવા ડેમો બેંક"): its words name no bank.
_BANK_STOP_WORDS = {w for p in ["બોલો", "સેવા", "bolo", "seva", "बोलो", "सेवा"] for w in tokens(p)}


# After this many "no"s to a heard name, the agent asks for the spelling.
SPELL_AFTER_NOES = 2


def _is_person_name(f: FieldDef) -> bool:
    """A person's name box; a bank or branch name box is a NAME field too, but not spelled."""
    return f.type is FieldType.NAME and not any(k in f.id for k in ("bank", "branch"))


# ---- "same as the current address" ---------------------------------------------
# A box with render.format "same_as:<field>" can be copied from that field. The
# boxes of one block share the id prefix ("perm_", "comm_"); the first of them in
# the form is the one asked, and "same" there copies the whole block.
_SAME_WORDS = [tokens(p) for p in [
    "એ જ", "એજ", "તે જ", "સરખું", "સરખુ", "હાલનું જ", "એ જ સરનામું", "same", "same as above", "same as current",
    "same address", "वही", "वही पता", "समान", "same hai",
]]


def _same_source(f: FieldDef) -> str:
    layout = f.render.format or ""
    return layout.split(":", 1)[1] if layout.startswith("same_as:") else ""


def _same_members(pack: FormPack, f: FieldDef) -> list[FieldDef]:
    prefix = f.id.split("_")[0]
    return [m for m in pack.fieldmap.fields if _same_source(m) and m.id.split("_")[0] == prefix]


def _same_leader(pack: FormPack | None, f: FieldDef | None) -> bool:
    if pack is None or f is None or not _same_source(f):
        return False
    members = _same_members(pack, f)
    return bool(members) and members[0].id == f.id


def _says_same(text: str) -> bool:
    """ "એ જ", "same as above", or a plain yes to "same as the current address?"."""
    toks = tokens(text)
    if not toks or len(toks) > 6:
        return False
    return any(phrase_in(p, toks) for p in _SAME_WORDS) or read_yes_no(text) is YesNo.YES


# ---- where the branch is: the bank's minimum balance depends on it ---------------
AREAS = ("metro_urban", "semi_urban", "rural")
AREA_LABELS = {
    "metro_urban": LocalizedText(en="City or metro", gu="મોટું શહેર", hi="बड़ा शहर"),
    "semi_urban": LocalizedText(en="Small town", gu="નાનું શહેર", hi="छोटा शहर"),
    "rural": LocalizedText(en="Village", gu="ગામ", hi="गाँव"),
}
AREA_SYNONYMS = {
    "metro_urban": ["મેટ્રો", "શહેર", "મોટું શહેર", "અમદાવાદ", "સુરત", "વડોદરા", "રાજકોટ", "metro", "city", "urban", "महानगर", "शहर", "बड़ा शहर"],
    "semi_urban": ["નાનું શહેર", "તાલુકો", "કસ્બો", "semi urban", "semi-urban", "small town", "town", "कस्बा", "छोटा शहर", "तहसील"],
    "rural": ["ગામ", "ગામડું", "ગામડે", "village", "rural", "गाँव", "गांव", "देहात"],
}
_KNOW_NOT = {w for p in ["ખબર", "पता", "know", "sure"] for w in tokens(p)}


# ---- optional boxes: "ઈમેલ ઉમેરો", "PAN પણ લખો" --------------------------------
_ADD_WORDS = {w for p in ["ઉમેરો", "ઉમેરવું", "ઉમેરવો", "ઉમેરવી", "પણ લખો", "add", "also", "जोड़ो", "जोड़ें", "भी लिखो"] for w in tokens(p)}
_DONE_WORDS = {w for p in ["બસ", "કંઈ નહીં", "કશું નહીં", "nothing", "done", "बस", "कुछ नहीं"] for w in tokens(p)}
_OPTIONAL_SYNONYMS = {
    "email": ["ઈમેલ", "ઇમેલ", "મેઇલ", "email", "e-mail", "mail", "ईमेल"],
    "pan_no": ["પાન", "pan", "पैन"],
    "landline": ["લેન્ડલાઇન", "ફોન", "landline", "phone", "telephone", "लैंडलाइन", "फ़ोन"],
    "passport_no": ["પાસપોર્ટ", "passport", "पासपोर्ट"],
    "title": ["સંબોધન", "શ્રી", "શ્રીમતી", "title", "mr", "mrs", "संबोधन"],
    "qualification": ["અભ્યાસ", "ભણતર", "education", "qualification", "पढ़ाई", "शिक्षा"],
    "internet_banking": ["ઇન્ટરનેટ", "નેટ બેંકિંગ", "internet", "net banking", "इंटरनेट"],
    "sms_alert": ["એસએમએસ", "sms", "એલર્ટ", "alert", "एसएमएस"],
    "nationality": ["રાષ્ટ્રીયતા", "nationality", "राष्ट्रीयता"],
    "applicant_middle_name": ["વચલું નામ", "middle name", "बीच का नाम"],
    "mother_first_name": ["માતા", "માતાનું નામ", "મમ્મી", "mother", "माँ", "माता"],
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
        for label in (name.en, name.gu, name.hi):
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


class SessionNotFound(LookupError):
    """No session has this id."""


@dataclass
class _Turn:
    parts: list[str] = field(default_factory=list)
    updates: list[FormUpdate] = field(default_factory=list)
    ask: bool = True  # append the question for the next step
    repeat: bool = False

    def say(self, text: str) -> None:
        if text:
            self.parts.append(text)


class ConversationEngine:
    def __init__(
        self,
        store: SessionStore,
        packs: PackRegistry,
        today: Callable[[], dt.date] = india_today,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
        assist: Assist | None = None,
    ):
        # The model path (app/agent/assist.py). None: the rules alone, as with no key.
        self.assist = assist
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self.store = store
        self.packs = packs
        self.today = today
        self.now = now

    # ------------------------------------------------------------------ sessions

    def create_session(
        self,
        form_id: str | None = None,
        service_id: str | None = None,
        language: Language | None = None,
    ) -> SessionState:
        if form_id is not None and self.packs.get(form_id) is None:
            raise KeyError(f"No form pack {form_id!r}.")
        if service_id is not None:
            pack = self.packs.get(form_id) if form_id else self._only_pack()
            if pack is None or service_id not in pack.services:
                raise KeyError(f"No service {service_id!r}.")
            form_id = pack.form_id
        now = self.now()
        s = SessionState(
            session_id=uuid.uuid4().hex,
            created_at=now,
            updated_at=now,
            language=language or Language.GU,
            form_id=form_id,
            service_id=service_id,
        )
        s.last_agent_text = f"{t('greeting', s.language)} {t('consent_ask', s.language)}"
        self._audit(s, "agent_turn", transcript=s.last_agent_text)
        self.store.save(s)
        return s

    def get(self, session_id: str) -> SessionState:
        s = self.store.get(session_id)
        if s is None:
            raise SessionNotFound(session_id)
        return s

    def view(self, session_id: str) -> SessionView:
        s = self.get(session_id)
        pack = self._pack(s)
        p = self._plan(s, pack)
        step = next_step(s, p) if s.turns else Step(AgentState.GREETING)
        return SessionView(
            session_id=s.session_id,
            state=s.state,
            language=s.language,
            language_locked=s.language_locked,
            bank_code=s.bank_code,
            spelling_field=s.spelling_for if s.awaiting is Awaiting.SPELLING else None,
            product_stage=s.product_stage if s.product_stage in ("area", "decide") else None,
            optional_fields=list(p.optional) if (p := self._plan(s, self._pack(s))) is not None else [],
            last_heard=s.last_heard.get(s.spelling_for or "") if s.awaiting is Awaiting.SPELLING else None,
            form_id=s.form_id,
            service_id=s.service_id,
            current_field=s.current_field,
            agent_text=s.last_agent_text,
            values={k: mask_value(self._field(pack, k), v) for k, v in self._plan_values(s, p).items()},
            progress=self._progress(s, p),
            needs_confirm=self._needs_confirm(s, step),
            consent=s.consent,
            confirmed=s.confirmed,
        )

    def _lock(self, session_id: str) -> threading.Lock:
        """One lock per session: a turn reads, changes and saves the whole session,
        so two requests at once (a double tap, voice and typing together) would
        otherwise each save their own copy and one of them would be lost."""
        with self._locks_guard:
            lock = self._locks.get(session_id)
            if lock is None:
                if len(self._locks) > 2000:  # drop locks nobody holds
                    for sid in [k for k, v in self._locks.items() if not v.locked()]:
                        del self._locks[sid]
                lock = self._locks[session_id] = threading.Lock()
            return lock

    def set_language(self, session_id: str, language: Language) -> SessionView:
        """The user tapped the language badge: an explicit switch, locked."""
        with self._lock(session_id):
            return self._set_language(session_id, language)

    def _set_language(self, session_id: str, language: Language) -> SessionView:
        s = self.get(session_id)
        s.language = language
        s.language_locked = True
        self._audit(s, "language_set", detail={"language": str(language)})
        s.updated_at = self.now()
        self.store.save(s)
        return self.view(session_id)

    def session_values(self, session_id: str) -> dict[str, FieldValue]:
        """Full values of the fields in the current plan. For the PDF renderer only."""
        s = self.get(session_id)
        return self._plan_values(s, self._plan(s, self._pack(s)))

    def is_confirmed(self, session_id: str) -> bool:
        return self.get(session_id).confirmed

    # ---------------------------------------------------------------------- turn

    def run_turn(
        self,
        session_id: str,
        text: str,
        language_hint: Language | str | None = None,
        source: str = "typed",
    ) -> TurnResult:
        with self._lock(session_id):
            return self._run_turn(session_id, text, language_hint, source)

    def _run_turn(
        self,
        session_id: str,
        text: str,
        language_hint: Language | str | None,
        source: str,
    ) -> TurnResult:
        s = self.get(session_id)
        text = (text or "").strip()
        src = InputSource.VOICE if source == "voice" else InputSource.TYPED
        s.turns += 1
        detail = {"source": str(src)}
        if language_hint:
            detail["language_hint"] = str(language_hint)
        self._audit(s, "user_turn", transcript=mask_text(text), detail=detail)

        turn = _Turn()
        pack = self._pack(s)
        p = self._plan(s, pack)
        step = next_step(s, p)
        current = self._field(pack, step.field_id)

        if s.paused:
            s.paused = False
            turn.say(t("resumed", s.language))
            # "ચાલુ કરો" or "હા" only resumes. Anything else is also the answer: keep it.
            words = tokens(text)
            if not words or all(w in _RESUME_WORDS or is_yes_or_no_word(w) for w in words):
                return self._finish(s, turn)

        if pack is not None and p is not None and s.consent and step.state is not AgentState.OPTIONAL_PICK:
            added = _optional_named(text, pack, p, require_add_word=True)
            if added is not None:
                self._add_optional(s, pack, added, turn)
                return self._finish(s, turn)

        answering = step.state is AgentState.FILLING and s.pending is None and current is not None
        intent = detect_intent(text, self._correctable(s, pack, p), answering=answering)
        if intent.kind is IntentKind.LANGUAGE_CHANGE and intent.language:
            s.language = intent.language
            s.language_locked = True
            turn.say(t("language_changed", s.language))
            return self._finish(s, turn)

        s.language = decide_language(
            s.language,
            text,
            locked=s.language_locked,
            field_type=current.type if current else None,
            expecting_yes_no=self._needs_confirm(s, step),
        )
        if intent.kind is IntentKind.CHANGE_FORM and s.consent:
            self._restart_choice(s, turn)
        elif intent.kind is IntentKind.STOP:
            s.paused = True
            turn.say(t("stopped", s.language))
            turn.ask = False
        elif intent.kind is IntentKind.CORRECTION and pack is not None and s.consent:
            self._correct(s, pack, intent.field_id, turn)
        elif intent.kind is IntentKind.REPEAT:
            turn.repeat = True
        elif intent.kind is IntentKind.HELP:
            turn.say(self._help(s, current))
        else:
            self._answer(s, pack, p, step, text, src, turn)
        return self._finish(s, turn)

    # ------------------------------------------------------------------- answers

    def _answer(
        self,
        s: SessionState,
        pack: FormPack | None,
        p: Plan | None,
        step: Step,
        text: str,
        src: InputSource,
        turn: _Turn,
    ) -> None:
        lang = s.language
        if s.awaiting is Awaiting.FIELD_CHOICE and pack is not None:
            if read_yes_no(text) is YesNo.YES:
                # "બધું બરાબર છે": nothing to change after all. Ask the open question again.
                s.awaiting = Awaiting.NOTHING
                return
            field_id, _ = match_field_by_label(tokens(text), self._correctable(s, pack, p))
            if field_id is None:
                turn.say(t("correction_which", lang))
                turn.ask = False
                return
            s.awaiting = Awaiting.NOTHING
            self._clear(s, pack, field_id, turn)
            return

        state = step.state
        if state is AgentState.CONSENT:
            yn = read_yes_no(text)
            if yn is YesNo.YES:
                s.consent = True
                self._audit(s, "consent", transcript=mask_text(text))
            elif yn is YesNo.NO:
                turn.say(t("consent_declined", lang))
                turn.ask = False
            else:
                turn.say(t("yes_no_unclear", lang))
        elif state is AgentState.BANK_PICK:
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
        elif state is AgentState.SERVICE_PICK:
            choices = self._service_choices(s)
            labels = {key: label for key, (_, _, label) in choices.items()}
            # The whole label, or one word only this service has: "NEFT", "CKYC", "સગીર".
            picked = match_enum(text, labels) or _match_bank_words(text, labels)
            if picked:
                s.form_id, s.service_id = choices[picked][0], choices[picked][1]
            else:
                turn.say(t("not_understood", lang))
        elif state is AgentState.EXPLAIN_PRODUCT:
            self._product_answer(s, text, turn)
        elif state is AgentState.OPTIONAL_PICK and pack is not None and p is not None:
            self._optional_answer(s, pack, p, text, turn)
        elif state is AgentState.FILLING and pack is not None and step.field_id:
            self._fill(s, pack, step.field_id, text, src, turn)
        elif state is AgentState.SECTION_READ_BACK:
            yn = read_yes_no(text)
            if yn is YesNo.YES:
                s.read_back_ok = True
            elif yn is YesNo.NO:
                s.awaiting = Awaiting.FIELD_CHOICE
                turn.say(t("correction_which", lang))
                turn.ask = False
            else:
                turn.say(t("yes_no_unclear", lang))
        elif state is AgentState.FINAL_CONFIRM:
            yn = read_yes_no(text)
            if yn is YesNo.YES:
                s.confirmed = True
                self._audit(s, "final_confirm", transcript=mask_text(text))
            elif yn is YesNo.NO:
                s.awaiting = Awaiting.FIELD_CHOICE
                turn.say(t("correction_which", lang))
                turn.ask = False
            else:
                turn.say(t("yes_no_unclear", lang))
        # RENDER_PDF: nothing to read; the reply repeats the closing line.

    def _fill(
        self, s: SessionState, pack: FormPack, field_id: str, text: str, src: InputSource, turn: _Turn
    ) -> None:
        f = pack.fieldmap.get(field_id)
        assert f is not None
        lang = s.language

        if s.pending is not None:
            yn = read_yes_no(text)
            if yn is YesNo.YES:
                self._commit(s)
                return
            if yn is YesNo.NO:
                # "ના, 9876543211": the no carries the right value. Use it, after the same checks.
                rest = " ".join(w for w in tokens(text) if not is_yes_or_no_word(w))
                again = extract(f, rest, values=s.values, today=self.today()) if rest else None
                if again is not None and again.ok and again.value != s.pending.value:
                    if self._too_long_for_form(pack, f, again.value, lang):
                        s.pending = None
                        turn.updates.append(FormUpdate(field_id=field_id, value=None, source=src))
                        turn.say(t("err_too_long_box", lang, max=filler.chain_capacity(pack, f)))
                        return
                    self._hold(s, f, again.value, again.original, again.warning, src, turn)
                    return
                rejected = s.pending
                s.pending = None
                turn.updates.append(FormUpdate(field_id=field_id, value=None, source=src))
                if _is_person_name(f):
                    s.name_noes[field_id] = s.name_noes.get(field_id, 0) + 1
                    s.last_heard[field_id] = str(rejected.value)
                    if s.name_noes[field_id] >= SPELL_AFTER_NOES:
                        # Saying it again gives the same spelling: ask for it letter by letter.
                        s.awaiting = Awaiting.SPELLING
                        s.spelling_for = field_id
                        turn.say(t("spell_ask", lang))
                        turn.ask = False  # the spelling request is the question
                        return
                turn.say(t("value_rejected", lang))
                return
            # Not yes or no: maybe the user just said the value again, corrected.
            ex = extract(f, text, values=s.values, today=self.today())
            if ex.ok and ex.value != s.pending.value:
                if self._too_long_for_form(pack, f, ex.value, lang):
                    # The same measure as a first answer: never hold what cannot print.
                    turn.say(t("err_too_long_box", lang, max=filler.chain_capacity(pack, f)))
                    return
                self._hold(s, f, ex.value, ex.original, ex.warning, src, turn)
            else:
                turn.say(t("yes_no_unclear", lang))
            return

        if _same_leader(pack, f) and _says_same(text):
            self._hold_same(s, pack, f, src, turn)
            return

        if s.awaiting is Awaiting.SPELLING:
            if s.spelling_for != field_id:
                s.awaiting, s.spelling_for = Awaiting.NOTHING, None  # another box now
            else:
                self._spelled(s, pack, f, text, src, turn)
                return

        ex = extract(f, text, values=s.values, today=self.today())
        if not ex.ok and ex.error != "empty" and self.assist is not None:
            # The rules could not read it. The model may rewrite these words for this
            # one field; the rewrite passes the same checks, then the read-back "yes".
            plain = self.assist(f, text, lang)
            if plain:
                again = extract(f, plain, values=s.values, today=self.today())
                if again.ok:
                    ex = again
        if ex.ok and self._too_long_for_form(pack, f, ex.value, lang):
            # Ask now, not at the download: the same measure the PDF uses says it will not fit.
            s.retries[field_id] = s.retries.get(field_id, 0) + 1
            turn.say(t("err_too_long_box", lang, max=filler.chain_capacity(pack, f)))
            if s.retries[field_id] >= OFFER_TYPING_AFTER:
                turn.say(t("offer_typing", lang))
            return
        if ex.ok:
            self._hold(s, f, ex.value, ex.original, ex.warning, src, turn)
            return
        s.retries[field_id] = s.retries.get(field_id, 0) + 1
        turn.say(self._error_text(f, ex.error or "invalid", lang))
        if s.retries[field_id] >= OFFER_TYPING_AFTER:
            turn.say(t("offer_typing", lang))

    # ------------------------------------------------------- optional boxes

    def _add_optional(self, s: SessionState, pack: FormPack, field_id: str, turn: _Turn) -> None:
        if field_id not in s.extra_fields:
            s.extra_fields.append(field_id)
        s.read_back_ok = s.confirmed = False  # a new box: the read-back and the final yes again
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

    # ---------------------------------------------------------- the account

    def _product(self, s: SessionState):  # noqa: ANN202 - ProductPack | None
        """The bank's facts for the chosen service: product id "<bank code>_<service id>"."""
        pack = self._pack(s)
        if pack is None or s.service_id is None:
            return None
        try:
            from app.products import facts

            found = facts.default_registry().get(f"{pack.source.bank.code.lower()}_{s.service_id}")
        except Exception:  # facts are an extra; never a reason to fail a turn
            return None
        return found if found is not None and found.bank_code == pack.source.bank.code else None

    def _start_product(self, s: SessionState) -> None:
        """When the service is known: explain the account first, if the bank's facts exist."""
        if s.product_stage is not None or s.service_id is None:
            return
        product = self._product(s)
        if product is None:
            s.product_stage = "done"
            return
        mb = product.fact("minimum_balance")
        tiers = {mb.value.get(k) for k in AREAS} if mb is not None and mb.value else set()
        s.product_stage = "area" if len(tiers - {None}) > 1 else "decide"

    def _product_answer(self, s: SessionState, text: str, turn: _Turn) -> None:
        lang = s.language
        if s.product_stage == "area":
            area = match_enum(text, AREA_LABELS, AREA_SYNONYMS)
            if area is None and not (_KNOW_NOT & set(tokens(text))):
                turn.say(t("not_understood", lang))
                return
            s.area = area  # None: "ખબર નથી", so every area's amount is said
            s.product_stage = "decide"
            return
        yn = read_yes_no(text)
        if yn is YesNo.YES:
            s.product_stage = "done"
            self._audit(s, "account_chosen", detail={"service": s.service_id or ""})
            # No extra line: the reply goes on with "the form is ready, N boxes" and the first question.
        elif yn is YesNo.NO:
            # Another account: back to the bank's services; nothing was filled yet.
            pack = self._pack(s)
            s.bank_code = pack.source.bank.code if pack else s.bank_code
            s.form_id = s.service_id = None
            s.product_stage = None
            s.area = None
            # Nothing was asked yet; only that form's automatic values (country code 91) are here.
            s.values.clear()
            s.originals.clear()
            turn.say(t("product_other", lang))
        else:
            turn.say(t("yes_no_unclear", lang))

    def _product_text(self, s: SessionState, lang: Language) -> str:
        product = self._product(s)
        if product is None:  # facts vanished: go on to the form
            s.product_stage = "done"
            return t("product_go", lang)
        if s.product_stage == "area":
            return t("product_area_ask", lang)
        code = lang.value.split("-")[0]
        parts = [loc(product.name, lang) + "."]
        for key in ("eligibility", "interest_rate", "minimum_balance", "debit_card", "cheque_book", "limits", "documents", "other_accounts"):
            fact = product.fact(key)
            if fact is None:
                continue
            if key == "minimum_balance" and s.area and fact.value and fact.value.get(s.area):
                amount = localize_digits(format_inr(int(fact.value[s.area])), lang)
                parts.append(t("product_area_balance", lang, amount=amount))
                waived = (fact.value.get("waived_say") or {}).get(code)
                if waived:
                    parts.append(waived)
                continue
            parts.append(getattr(fact.say, code, None) or fact.say.en)
        as_of = loc(product.disclaimer, lang).replace("{as_of}", localize_digits(product.as_of.strftime("%d/%m/%Y"), lang))
        parts.append(as_of)
        parts.append(t("product_decide_ask", lang))
        return " ".join(parts)

    def _hold_same(self, s: SessionState, pack: FormPack, f: FieldDef, src: InputSource, turn: _Turn) -> None:
        """ "એ જ": the block takes the current address's values, read back for a yes."""
        p = self._plan(s, pack)
        known = {**(p.forced if p else {}), **s.values}
        source = _same_source(f)
        if known.get(source) in (None, ""):
            turn.say(t("not_understood", s.language))  # nothing to copy yet: ask for it plainly
            return
        copies = {
            m.id: known[_same_source(m)]
            for m in _same_members(pack, f)
            if m.id != f.id and known.get(_same_source(m)) not in (None, "")
        }
        self._hold(s, f, known[source], None, None, src, turn)
        assert s.pending is not None
        s.pending.copies = copies
        s.pending.same = True

    def _spelled(self, s: SessionState, pack: FormPack, f: FieldDef, text: str, src: InputSource, turn: _Turn) -> None:
        """A name spelled letter by letter, or typed in Latin letters: the same name
        checks as any answer, then a letter-by-letter read-back and the customer's yes."""
        lang = s.language
        latin = spell(text)
        if latin is None and text.strip().replace(" ", "").isascii() and text.strip().replace(" ", "").isalpha():
            latin = " ".join(text.upper().split())  # typed, or heard as one Latin word
        if latin is None:
            turn.say(t("spell_again", lang))
            turn.ask = False  # not "say the first name": that is what failed
            return
        ex = extract(f, latin, values=s.values, today=self.today())
        if not ex.ok:
            turn.say(self._error_text(f, ex.error or "invalid", lang))
            return
        if self._too_long_for_form(pack, f, ex.value, lang):
            turn.say(t("err_too_long_box", lang, max=filler.chain_capacity(pack, f)))
            return
        self._hold(s, f, ex.value, None, ex.warning, src, turn)
        assert s.pending is not None
        s.pending.spelled = True

    def _hold(
        self,
        s: SessionState,
        f: FieldDef,
        value: FieldValue,
        original: str | None,
        warning: str | None,
        src: InputSource,
        turn: _Turn,
    ) -> None:
        s.pending = PendingValue(field_id=f.id, value=value, original=original, warning=warning)
        turn.updates.append(FormUpdate(field_id=f.id, value=mask_value(f, value), source=src))

    def _commit(self, s: SessionState) -> None:
        pending = s.pending
        assert pending is not None
        s.values[pending.field_id] = pending.value
        if pending.same:
            pack = self._pack(s)
            leader = pack.fieldmap.get(pending.field_id) if pack else None
            s.copied_from[pending.field_id] = _same_source(leader) if leader else ""
            for member_id, value in pending.copies.items():
                s.values[member_id] = value
                member = pack.fieldmap.get(member_id) if pack else None
                if member is not None:
                    s.copied_from[member_id] = _same_source(member)
        else:
            s.copied_from.pop(pending.field_id, None)
        if pending.original:
            s.originals[pending.field_id] = pending.original
        else:
            s.originals.pop(pending.field_id, None)
        s.retries.pop(pending.field_id, None)
        s.name_noes.pop(pending.field_id, None)
        s.last_heard.pop(pending.field_id, None)
        if s.spelling_for == pending.field_id:
            s.awaiting, s.spelling_for = Awaiting.NOTHING, None
        s.pending = None
        self._audit(s, "value_committed", detail={"field_id": pending.field_id})

    def _restart_choice(self, s: SessionState, turn: _Turn) -> None:
        """ "બેંક બદલો", "change form": back to the bank question. The answers were for
        the other form, so they go too; nothing of them can reach the new form."""
        s.bank_code = s.form_id = s.service_id = None
        s.values.clear()
        s.originals.clear()
        s.retries.clear()
        s.pending = None
        s.awaiting = Awaiting.NOTHING
        s.explained = s.read_back_ok = s.confirmed = False
        self._audit(s, "form_restarted")
        turn.say(t("form_restarted", s.language))

    def _correct(self, s: SessionState, pack: FormPack, field_id: str | None, turn: _Turn) -> None:
        if field_id is None:
            s.awaiting = Awaiting.FIELD_CHOICE
            turn.say(t("correction_which", s.language))
            turn.ask = False
            return
        self._clear(s, pack, field_id, turn)

    def _clear(self, s: SessionState, pack: FormPack, field_id: str, turn: _Turn) -> None:
        """Forget one value, so the state machine asks for it again. Nothing else changes."""
        s.values.pop(field_id, None)
        s.originals.pop(field_id, None)
        s.retries.pop(field_id, None)
        s.copied_from.pop(field_id, None)
        for copy_id in [c for c, source in s.copied_from.items() if source == field_id]:
            # A copy of the box being changed: the copied block is asked again.
            for member_id in [c for c in s.copied_from if c.split("_")[0] == copy_id.split("_")[0]]:
                s.values.pop(member_id, None)
                s.copied_from.pop(member_id, None)
                turn.updates.append(FormUpdate(field_id=member_id, value=None, source=InputSource.TYPED))
        s.pending = None
        s.read_back_ok = False
        s.confirmed = False
        turn.updates.append(FormUpdate(field_id=field_id, value=None, source=InputSource.TYPED))
        f = pack.fieldmap.get(field_id)
        turn.say(t("correction_go", s.language, label=loc(f.label if f else None, s.language)))
        self._audit(s, "value_cleared", detail={"field_id": field_id})

    # --------------------------------------------------------------- the reply

    def _finish(self, s: SessionState, turn: _Turn) -> TurnResponse:
        self._start_product(s)
        if s.form_id is None and len(self.packs.packs) == 1:
            s.form_id = next(iter(self.packs.packs))
        if s.form_id is None and s.bank_code is None and len(self._banks()) == 1:
            only = next(iter(self._banks().values()))
            if len(only) == 1:
                s.form_id = only[0].form_id
            else:
                s.bank_code = only[0].source.bank.code
        if s.form_id is None and s.bank_code is not None:
            choices = self._service_choices(s)
            if len(choices) == 1:
                s.form_id, s.service_id = next(iter(choices.values()))[:2]
        pack = self._pack(s)
        if pack is not None and s.service_id is None and len(pack.services) == 1:
            s.service_id = next(iter(pack.services))
        p = self._plan(s, pack)
        lang = s.language

        if p is not None:
            for k, v in p.forced.items():
                s.values.setdefault(k, v)
            for key in p.says:
                if key not in s.said and has(key):
                    turn.say(t(key, lang))
            s.said = [k for k in p.says if has(k)]

        step = next_step(s, p)
        if step.state is AgentState.FILLING and not s.explained and pack is not None and p is not None:
            turn.parts.insert(0, t("form_ready", lang, title=loc(pack.source.title, lang)))
            key = "requirements" if p.skipped else "requirements_no_skip"
            turn.parts.insert(1, t(key, lang, required=len(p.required), skipped=len(p.skipped)))
            s.explained = True

        if turn.repeat:
            text = s.last_agent_text or self._prompt(s, pack, p, step)
        else:
            if turn.ask:
                turn.say(self._prompt(s, pack, p, step))
            text = " ".join(turn.parts)

        s.state = step.state
        s.current_field = step.field_id
        s.last_agent_text = text
        s.updated_at = self.now()
        self._audit(s, "agent_turn", transcript=mask_text(text))
        self.store.save(s)
        return TurnResponse(
            state=step.state,
            language=lang,
            agent_text=text,
            current_field=step.field_id,
            form_updates=turn.updates,
            progress=self._progress(s, p),
            needs_confirm=self._needs_confirm(s, step),
            error=None,
        )

    def _prompt(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str:
        lang = s.language
        state = step.state
        if state is AgentState.CONSENT:
            return t("consent_ask", lang)
        if state is AgentState.BANK_PICK:
            if not self.packs.packs:
                return t("no_forms", lang)
            names = ", ".join(loc(pks[0].source.bank.name, lang) for pks in self._banks().values())
            return t("bank_pick_ask", lang, options=names)
        if state is AgentState.SERVICE_PICK and (choices := self._service_choices(s)):
            names = ", ".join(loc(label, lang) for _, _, label in choices.values())
            return t("service_pick_ask", lang, options=names)
        if state is AgentState.EXPLAIN_PRODUCT:
            return self._product_text(s, lang)
        if state is AgentState.OPTIONAL_PICK and pack is not None and p is not None:
            key = "optional_more" if s.extra_fields else "optional_ask"
            return t(key, lang, options=_optional_examples(pack, p, lang))
        if state is AgentState.FILLING and pack is not None and step.field_id:
            f = pack.fieldmap.get(step.field_id)
            assert f is not None
            if s.pending is not None:
                parts = []
                if s.pending.warning and has(f"warn_{s.pending.warning}"):
                    parts.append(t(f"warn_{s.pending.warning}", lang))
                if s.pending.same:
                    parts.append(t("confirm_same", lang, label=loc(f.label, lang), value=str(s.pending.value)))
                elif s.pending.spelled:
                    parts.append(t("confirm_spelled", lang, letters=letter_by_letter(str(s.pending.value))))
                else:
                    parts.append(confirmation_text(f, s.pending.value, lang, s.pending.original))
                return " ".join(parts)
            if _same_leader(pack, f):
                return t("ask_same_as", lang, label=loc(f.label, lang))
            return t("ask_field", lang, label=loc(f.label, lang))
        if state is AgentState.SECTION_READ_BACK and pack is not None and p is not None:
            items = "; ".join(
                f"{loc(f.label, lang)}: {display_value(f, s.values.get(f.id), lang)}"
                for fid in p.required
                if (f := pack.fieldmap.get(fid)) is not None
            )
            return t("read_back", lang, items=items)
        if state is AgentState.FINAL_CONFIRM:
            return t("final_confirm", lang)
        if state is AgentState.RENDER_PDF:
            return t("confirmed", lang)
        return t("not_understood", lang)

    def _help(self, s: SessionState, f: FieldDef | None) -> str:
        lang = s.language
        if f is None:
            return t("help_general", lang)
        key = f"hint_{f.type}" if f.type else "hint_other"
        if f.type is FieldType.ENUM:
            hint = t("hint_enum", lang, options=options_text(f, lang))
        else:
            hint = t(key if has(key) else "hint_other", lang)
        return t("help_field", lang, label=loc(f.label, lang), hint=hint)

    @staticmethod
    def _too_long_for_form(pack: FormPack, f: FieldDef, value: FieldValue, lang: Language) -> bool:
        """True when the value cannot fit its box and continuation lines on the printed form."""
        if not isinstance(f.placement, (LinePlacement, CombPlacement)):
            return False
        text, issue = filler.format_value(f, value, lang)
        if issue is not None and issue.kind == "overflow":
            return True  # a name part longer than its section on the form
        return bool(text) and issue is None and filler.chain_overflows(pack, f, text)

    def _error_text(self, f: FieldDef, error: str, lang: Language) -> str:
        if error == "yes_no":
            return t("yes_no_unclear", lang)
        key = f"err_{error}"
        if not has(key):
            return t("not_understood", lang)
        return t(key, lang, max=f.max_chars or 0, options=options_text(f, lang))

    # ------------------------------------------------------------------ helpers

    def _banks(self) -> dict[str, list[FormPack]]:
        """Each bank code with its form packs, in pack order."""
        banks: dict[str, list[FormPack]] = {}
        for pk in self.packs.packs.values():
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

    def _pack(self, s: SessionState) -> FormPack | None:
        return self.packs.get(s.form_id) if s.form_id else None

    def _plan(self, s: SessionState, pack: FormPack | None) -> Plan | None:
        if pack is None or s.service_id is None or s.service_id not in pack.services:
            return None
        return plan(pack, s.service_id, s.values, self.today(), s.extra_fields)

    @staticmethod
    def _field(pack: FormPack | None, field_id: str | None) -> FieldDef | None:
        return pack.fieldmap.get(field_id) if pack is not None and field_id else None

    @staticmethod
    def _correctable(s: SessionState, pack: FormPack | None, p: Plan | None) -> list[FieldDef]:
        if pack is None or p is None:
            return []
        return [f for f in pack.fieldmap.fields if f.id in p.required]

    @staticmethod
    def _plan_values(s: SessionState, p: Plan | None) -> dict[str, FieldValue]:
        """Only values that the current plan uses. A guardian name stays out of the
        PDF if the date of birth was corrected to an adult one."""
        if p is None:
            return {}
        keep = list(p.required) + list(p.forced)
        return {k: s.values[k] for k in keep if k in s.values}

    @staticmethod
    def _progress(s: SessionState, p: Plan | None) -> Progress:
        if p is None:
            return Progress(filled=0, required=0, skipped=0)
        return Progress(filled=p.filled_count(s.values), required=len(p.required), skipped=len(p.skipped))

    @staticmethod
    def _needs_confirm(s: SessionState, step: Step) -> bool:
        if s.awaiting is Awaiting.FIELD_CHOICE:
            return False  # the agent asks "which box?": a box name is the answer, not yes or no
        return s.pending is not None or step.state in YES_NO_STATES or step.state is AgentState.GREETING

    def _audit(
        self,
        s: SessionState,
        kind: str,
        transcript: str | None = None,
        detail: dict[str, str] | None = None,
    ) -> None:
        s.audit.append(
            AuditEvent(at=self.now(), kind=kind, language=s.language, transcript=transcript, detail=detail or {})
        )


# ----------------------------------------------------------------------------
# Module-level functions: the contract of section 5.7.
# main.py calls configure() at startup. the forms and PDF side calls run_turn() from ws/voice.py.
# ----------------------------------------------------------------------------

_engine: ConversationEngine | None = None


def configure(engine: ConversationEngine) -> None:
    global _engine
    _engine = engine


def get_engine() -> ConversationEngine:
    if _engine is None:
        raise RuntimeError("The conversation engine is not configured. app.main starts it.")
    return _engine


def run_turn(session_id: str, text: str, language_hint: str | None, source: str) -> TurnResult:
    """One agent turn. Raises ``SessionNotFound`` for an unknown session id."""
    return get_engine().run_turn(session_id, text, language_hint, source)


def get_session_values(session_id: str) -> dict[str, FieldValue]:
    """Full, unmasked values for the PDF renderer (A3.5). Do not log the result."""
    return get_engine().session_values(session_id)


def is_confirmed(session_id: str) -> bool:
    """True only after the explicit final "yes". The renderer must check this."""
    return get_engine().is_confirmed(session_id)
