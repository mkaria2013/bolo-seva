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

This file keeps what callers see (``ConversationEngine`` and its public
methods, the module-level functions) and the turn loop (steps 1 to 3). What a
turn does in each state lives in ``app.agent.handlers``, one module per kind of
behaviour; the engine inherits from them. Every helper and constant that used
to be defined here is still importable from here.

Functions for the forms and PDF side:

* ``run_turn``            the WebSocket server calls this (section 5.7)
* ``get_session_values``  full, unmasked values for the PDF renderer
* ``is_confirmed``        True only after the explicit final "yes"
"""

from __future__ import annotations

import datetime as dt
import threading
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from app.agent.assist import Assist
from app.agent.confirm import mask_text, mask_value
from app.agent.handlers.answer import AnswerMixin
from app.agent.handlers.choice import (  # noqa: F401 - names re-exported for old imports
    BANK_SYNONYMS,
    _BANK_STOP_WORDS,
    ChoiceMixin,
    _bank_hits,
    _match_bank_words,
)
from app.agent.handlers.common import (  # noqa: F401 - names re-exported for old imports
    OFFER_TYPING_AFTER,
    SPELL_AFTER_NOES,
    YES_NO_STATES,
    _SAME_WORDS,
    SessionNotFound,
    _is_person_name,
    _same_leader,
    _same_members,
    _same_source,
    _says_same,
    _Turn,
)
from app.agent.handlers.correction import _CORRECTION_FILLER, CorrectionMixin  # noqa: F401
from app.agent.handlers.delivery import DeliveryMixin
from app.agent.handlers.optional import (  # noqa: F401 - names re-exported for old imports
    _ADD_WORDS,
    _DONE_WORDS,
    _OPTIONAL_SYNONYMS,
    OptionalMixin,
    _optional_examples,
    _optional_named,
)
from app.agent.handlers.product import (  # noqa: F401 - names re-exported for old imports
    AREA_LABELS,
    AREA_SYNONYMS,
    AREAS,
    _KNOW_NOT,
    _PRODUCT_FACTS_SPOKEN,
    _SCHEME_FACTS,
    ProductMixin,
)
from app.agent.handlers.reply import ReplyMixin
from app.agent.handlers.review import ReviewMixin
from app.agent.handlers.safety import SafetyMixin
from app.agent.handlers.stats import (  # noqa: F401 - names re-exported for old imports
    AUDIT_MAX_EVENTS,
    _AUDIT_ALWAYS_KEPT,
    StatsMixin,
    _audit_is_kept,
)
from app.agent.intents import IntentKind, detect_intent, is_scam_signal
from app.agent.planner import Plan, plan
from app.agent.state_machine import Step, next_step
from app.agent.strings import t
from app.agent.yesno import is_yes_or_no_word
from app.clock import today as india_today
from app.db.models import Awaiting, DeliveryRecord, SessionState
from app.db.store import SessionStore
from app.forms.models import (
    AgentState,
    FieldDef,
    FieldValue,
    InputSource,
    Language,
    Progress,
    SessionView,
    TurnResult,
)
from app.forms.pack import FormPack, PackRegistry
from app.language.normalize import tokens
from app.language.session_language import decide_language

# Words that only resume after "બંધ કરો"; anything else said then is an answer too.
_RESUME_WORDS = {w for p in ["ચાલુ", "ચાલુ કરો", "આગળ", "આગળ વધો", "continue", "resume", "go on", "जारी", "चालू", "शुरू", "आगे", "सुरू", "सुरू करा", "चालू करा", "पुढे", "पुढे चला"] for w in tokens(p)}

# Who reads the answer in each state: the name of the engine method. Every
# method takes (s, pack, p, step, text, src, turn). A handler that needs a form,
# a plan or an open box checks for it itself and does nothing without it, as
# the branch it replaces did. A state with no entry (GREETING, RENDER_PDF) has
# nothing to read. Names, not functions, so a subclass may still replace a method.
ANSWER_HANDLERS: dict[AgentState, str] = {
    AgentState.CONSENT: "_hear_consent",
    AgentState.BANK_PICK: "_hear_bank_pick",
    AgentState.SERVICE_PICK: "_hear_service_pick",
    AgentState.EXPLAIN_PRODUCT: "_hear_product",
    AgentState.OPTIONAL_PICK: "_hear_optional",
    AgentState.FILLING: "_hear_filling",
    AgentState.SECTION_READ_BACK: "_hear_read_back",
    AgentState.FINAL_CONFIRM: "_hear_final_confirm",
    AgentState.EXPLAIN_REQUIREMENTS: "_hear_refused",
    AgentState.DELIVER: "_hear_deliver",
}


class ConversationEngine(
    ChoiceMixin,
    ProductMixin,
    AnswerMixin,
    CorrectionMixin,
    OptionalMixin,
    SafetyMixin,
    ReviewMixin,
    DeliveryMixin,
    ReplyMixin,
    StatsMixin,
):
    """The conversation engine: sessions, the turn loop, and the planning helpers.

    The behaviour of each state comes from the mixins in ``app.agent.handlers``.
    They are parts of this one class, not separate objects: they share the
    session lock, the store and the plan, and call each other through ``self``.
    """

    def __init__(
        self,
        store: SessionStore,
        packs: PackRegistry,
        today: Callable[[], dt.date] = india_today,
        now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
        assist: Assist | None = None,
        confirm_mode: str = "all_explicit",
        hosted_speech: bool = False,
    ):
        # True when the customer's voice leaves this machine for our hosted speech
        # server. The consent question then says so: consent must cover it.
        self.hosted_speech = hosted_speech
        # Sends the finished form by WhatsApp or email (app.notify.service). None,
        # or no channel set up: the conversation ends at the download, as before.
        self.notifier: Any = None
        self.signing_key: Any = None  # signs the Verify page of a form that is sent
        # The model path (app/agent/assist.py). None: the rules alone, as with no key.
        self.assist = assist
        # "tiered": a low-risk box is written at once and echoed (app.agent.readback).
        # "all_explicit": every box is read back and waits for a yes.
        self.confirm_mode = confirm_mode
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
        channel: str = "web",
    ) -> SessionState:
        if form_id is not None and self.packs.get(form_id) is None:
            raise KeyError(f"No form pack {form_id!r}.")
        if service_id is not None:
            pack = self.packs.get(form_id) if form_id else self._only_pack()
            if pack is None or service_id not in pack.services:
                raise KeyError(f"No service {service_id!r}.")
            form_id = pack.form_id
        # An uploaded form ("up_...") has one service, "fill this form": the
        # bank and service questions have nothing to choose between.
        chosen = self.packs.get(form_id) if form_id else None
        if chosen is not None and chosen.auto_mapped and service_id is None and len(chosen.services) == 1:
            service_id = next(iter(chosen.services))
        now = self.now()
        s = SessionState(
            session_id=uuid.uuid4().hex,
            created_at=now,
            updated_at=now,
            language=language or Language.GU,
            form_id=form_id,
            service_id=service_id,
            channel=channel,
        )
        s.last_agent_text = f"{t('greeting', s.language)} {self._consent_text(s.language)}"
        self._audit(s, "agent_turn", transcript=s.last_agent_text)
        self.store.save(s)
        return s

    def get(self, session_id: str) -> SessionState:
        s = self.store.get(session_id)
        if s is None:
            raise SessionNotFound(session_id)
        return s

    def record_delivery(self, session_id: str, record: DeliveryRecord) -> None:
        """Note one attempt to send the form. Under the session lock, like a turn."""
        with self._lock(session_id):
            s = self.get(session_id)
            s.deliveries.append(record)
            self._audit(s, "delivery", detail={"channel": record.channel, "ok": str(record.ok), "code": record.code or ""})
            if record.ok:
                self._count(s, f"delivery_{record.channel}")
            self.store.save(s)

    def delete(self, session_id: str) -> None:
        """Delete a session now. The customer's answers go with it; an unknown id is not an error."""
        with self._lock(session_id):
            self.store.delete(session_id)

    def view(self, session_id: str) -> SessionView:
        s = self.get(session_id)
        pack = self._pack(s)
        p = self._plan(s, pack)
        step = next_step(s, p, self._channels_ready(s)) if s.turns else Step(AgentState.GREETING)
        return SessionView(
            session_id=s.session_id,
            state=s.state,
            language=s.language,
            language_locked=s.language_locked,
            bank_code=s.bank_code,
            spelling_field=s.spelling_for if s.awaiting is Awaiting.SPELLING else None,
            product_stage=s.product_stage if s.product_stage in ("area", "decide") else None,
            optional_fields=list(p.optional) if (p := self._plan(s, self._pack(s))) is not None else [],
            delivery_open=self._delivery_open(s, step),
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
        turn_id: str | None = None,
    ) -> TurnResult:
        with self._lock(session_id):
            if not turn_id:
                return self._run_turn(session_id, text, language_hint, source)
            # The same id again (a client that reconnected and resent its turn):
            # the stored reply comes back and the question is not answered twice.
            before = self.get(session_id)
            if before.last_turn_id == turn_id and before.last_turn_response is not None:
                return before.last_turn_response
            result = self._run_turn(session_id, text, language_hint, source)
            after = self.get(session_id)
            after.last_turn_id, after.last_turn_response = turn_id, result
            self.store.save(after)
            return result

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
        if src is InputSource.VOICE:
            s.voice_turns += 1
        detail = {"source": str(src)}
        if language_hint:
            detail["language_hint"] = str(language_hint)

        turn = _Turn(last_implicit=s.last_implicit)
        s.last_implicit = None  # one turn only: after that, a change is a correction
        pack = self._pack(s)
        p = self._plan(s, pack)
        step = next_step(s, p, self._channels_ready(s))
        current = self._field(pack, step.field_id)
        answering = step.state is AgentState.FILLING and s.pending is None and current is not None

        # The scam guard comes first, before the words are kept anywhere: an OTP
        # that was read out must not reach the audit trail, a box or the model.
        if is_scam_signal(text, answering=answering) or self._otp_like_answer(text, current):
            self._audit(s, "user_turn", detail=detail)  # no transcript
            self._audit(s, "scam_guard")
            self._count(s, "scam_guard")
            turn.say(t("scam_guard", s.language))
            return self._finish(s, turn)  # warns, then asks the open question again
        self._audit(s, "user_turn", transcript=mask_text(text), detail=detail)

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
            # "ના, મારો મોબાઇલ નંબર 9876543211 છે": the correction carries the new value. Use it.
            if not self._correction_with_value(s, pack, intent.field_id, text, src, turn):
                self._correct(s, pack, intent.field_id, turn, text, p, step)
        elif intent.kind is IntentKind.GO_BACK and pack is not None and s.consent:
            # The box answered last, by no name: the one asked before the open one that has a value.
            before = [i for i in s.asked if i != s.current_field and s.values.get(i) not in (None, "")]
            allowed = {f.id for f in self._correctable(s, pack, p)}
            before = [i for i in before if i in allowed]
            if before:
                self._clear(s, pack, before[-1], turn)
            else:
                turn.repeat = True  # nothing before this: the question again
        elif intent.kind is IntentKind.GO_BACK:
            turn.repeat = True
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
        """Read the customer's words for the step that is open now.

        "Which box is wrong?" comes first, whatever the state: once the agent
        asked it, the next words name a box. Otherwise the part that owns the
        state reads the answer (``ANSWER_HANDLERS``).
        """
        if s.awaiting is Awaiting.FIELD_CHOICE and pack is not None:
            self._hear_field_choice(s, pack, p, step, text, turn)
            return
        if s.awaiting is Awaiting.BOX_GUESS and pack is not None:
            self._hear_box_guess(s, pack, p, step, text, turn)
            return
        name = ANSWER_HANDLERS.get(step.state)
        if name is not None:
            getattr(self, name)(s, pack, p, step, text, src, turn)
        # RENDER_PDF: nothing to read; the reply repeats the closing line.

    # ------------------------------------------------------------------ helpers

    def _pack(self, s: SessionState) -> FormPack | None:
        return self.packs.get(s.form_id) if s.form_id else None

    def _plan(
        self, s: SessionState, pack: FormPack | None, values: Mapping[str, FieldValue] | None = None
    ) -> Plan | None:
        """The plan for this session. ``values`` tries the plan with other values (a box not yet written).

        Two things the customer decided are applied on top of the pack's plan:
        a box they asked to be asked later goes to the end of the questions,
        and a box they do not have a value for leaves the required set.
        """
        if pack is None or s.service_id is None or s.service_id not in pack.services:
            return None
        p = plan(pack, s.service_id, s.values if values is None else values, self.today(), s.extra_fields)
        if not s.deferred and not s.blank_by_choice:
            return p
        blank = [i for i in p.required if i in s.blank_by_choice]
        keep = [i for i in p.required if i not in s.blank_by_choice]
        late = [i for i in keep if i in s.deferred]
        return p.model_copy(
            update={"required": [i for i in keep if i not in late] + late, "skipped": [*p.skipped, *blank]}
        )

    def session_plan(self, session_id: str) -> Plan | None:
        """The session's plan as the conversation sees it. For the PDF renderer."""
        s = self.get(session_id)
        return self._plan(s, self._pack(s))

    @staticmethod
    def _field(pack: FormPack | None, field_id: str | None) -> FieldDef | None:
        return pack.fieldmap.get(field_id) if pack is not None and field_id else None

    @staticmethod
    def _correctable(s: SessionState, pack: FormPack | None, p: Plan | None) -> list[FieldDef]:
        if pack is None or p is None:
            return []
        # A box left empty by choice can still be named: "change the PIN code" fills it after all.
        wanted = set(p.required) | set(s.blank_by_choice)
        return [f for f in pack.fieldmap.fields if f.id in wanted]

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
    def _delivery_open(s: SessionState, step: Step) -> bool:
        """True while the agent waits for an answer about sending the made form."""
        return step.state is AgentState.DELIVER and s.delivery_stage in ("offer", "ask_to", "confirm_to")

    @staticmethod
    def _needs_confirm(s: SessionState, step: Step) -> bool:
        if s.awaiting is Awaiting.FIELD_CHOICE:
            return False  # the agent asks "which box?": a box name is the answer, not yes or no
        if s.awaiting is Awaiting.BOX_GUESS:
            return True  # "do you want to change <box>?"
        if step.state is AgentState.EXPLAIN_PRODUCT:
            # "Open this account?" / "join this scheme?" is a yes or a no; where the branch
            # is (city, town or village) is not. A caller could not press 1 or 2 here.
            return s.product_stage == "decide"
        if step.state is AgentState.DELIVER:
            return s.delivery_stage in ("offer", "confirm_to")  # "ask_to" wants a number, not a yes
        return s.pending is not None or step.state in YES_NO_STATES or step.state is AgentState.GREETING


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


def run_turn(
    session_id: str, text: str, language_hint: str | None, source: str, turn_id: str | None = None
) -> TurnResult:
    """One agent turn. Raises ``SessionNotFound`` for an unknown session id."""
    return get_engine().run_turn(session_id, text, language_hint, source, turn_id)


def get_session_values(session_id: str) -> dict[str, FieldValue]:
    """Full, unmasked values for the PDF renderer (A3.5). Do not log the result."""
    return get_engine().session_values(session_id)


def is_confirmed(session_id: str) -> bool:
    """True only after the explicit final "yes". The renderer must check this."""
    return get_engine().is_confirmed(session_id)
