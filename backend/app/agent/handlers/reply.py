"""Building the reply and saving the session.

The second half of every turn. After the customer's words were handled, the
engine plans again (an answer can add boxes), asks the state machine what is
next, puts the reply together and saves. This is the only place that saves a
turn, and the place where the reply is last checked before it leaves: a full
Aadhaar number is taken out here, whatever built the sentence.

The question for each state comes from the part that owns the state; the table
``PROMPT_HANDLERS`` says which. A state with no entry, or a handler that has
nothing to ask (no form yet), gets "I did not understand".
"""

from __future__ import annotations

from app.agent.confirm import mask_text, options_text, redact_aadhaar
from app.agent.handlers.common import _Turn
from app.agent.planner import Plan
from app.agent.state_machine import Step, next_step
from app.agent.strings import has, loc, t
from app.db.models import SessionState
from app.db.store import StaleSession
from app.forms.models import AgentState, ApiError, FieldDef, FieldType, TurnResponse
from app.forms.pack import FormPack

# The question each state asks: the name of the engine method that builds it.
# Every method takes (s, pack, p, step) and returns the text, or None when it
# has nothing to ask. Names, not functions, so the table needs no import of the
# other parts and a subclass may still replace a method.
PROMPT_HANDLERS: dict[AgentState, str] = {
    AgentState.CONSENT: "_ask_consent",
    AgentState.BANK_PICK: "_ask_bank_pick",
    AgentState.SERVICE_PICK: "_ask_service_pick",
    AgentState.EXPLAIN_PRODUCT: "_ask_product",
    AgentState.OPTIONAL_PICK: "_ask_optional",
    AgentState.FILLING: "_ask_field",
    AgentState.SECTION_READ_BACK: "_ask_read_back",
    AgentState.FINAL_CONFIRM: "_ask_final_confirm",
    AgentState.EXPLAIN_REQUIREMENTS: "_ask_refused",
    AgentState.DELIVER: "_ask_deliver",
    AgentState.RENDER_PDF: "_ask_closing",
}


class ReplyMixin:
    """The reply. Needs ``self.store``, ``self.packs``, ``self.now`` and the planning helpers."""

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
            # A value an earlier plan set by itself goes when this plan no longer sets it.
            # A minor's account sets "single" for the marital status; corrected to
            # an adult, that box must be asked, not printed as "single" unasked.
            stale = [k for k, v in s.forced_by_plan.items() if p.forced.get(k) != v and s.values.get(k) == v]
            for k in stale:
                s.values.pop(k, None)
                s.read_ok = [i for i in s.read_ok if i != k]
            s.forced_by_plan = {k: v for k, v in s.forced_by_plan.items() if k not in stale and k in p.forced}
            if stale:
                p = self._plan(s, pack) or p
            for k, v in p.forced.items():
                if k not in s.values:
                    s.values[k] = v
                    s.forced_by_plan[k] = v
            for key in p.says:
                if key not in s.said and has(key):
                    turn.say(t(key, lang))
            s.said = [k for k in p.says if has(k)]
            # The read-back is complete when every required box was accepted. A box
            # the plan added since (an optional one, a guardian) opens it again.
            s.read_back_ok = all(i in s.read_ok for i in p.required)

        step = next_step(s, p, self._channels_ready(s))
        if step.state is AgentState.FILLING and step.field_id and s.pending is None and pack is not None:
            # The next box can be offered from the PIN code: the customer only says yes.
            self._offer_derived(s, pack, step.field_id, turn)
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

        # Whatever built the sentence, this session's Aadhaar never leaves in full:
        # the text goes to a speech provider and out of a loudspeaker.
        text = redact_aadhaar(text, self._aadhaar_numbers(s, pack))

        s.state = step.state
        s.current_field = step.field_id
        if step.field_id and s.asked[-1:] != [step.field_id]:
            s.asked.append(step.field_id)  # the order of the questions, for "go back"
        s.last_agent_text = text
        s.updated_at = self.now()
        self._audit(s, "agent_turn", transcript=mask_text(text))
        try:
            self.store.save(s)
        except StaleSession:
            # Another worker answered a turn on this session while we worked on ours.
            # Ours is dropped, never written over theirs; the customer says it again.
            return self._turn_in_progress(s.session_id)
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

    def _turn_in_progress(self, session_id: str) -> TurnResponse:
        """The reply when this turn lost a race: the session as it is stored, and an error to show."""
        fresh = self.get(session_id)
        pack = self._pack(fresh)
        p = self._plan(fresh, pack)
        step = next_step(fresh, p, self._channels_ready(fresh))
        return TurnResponse(
            state=fresh.state,
            language=fresh.language,
            agent_text=fresh.last_agent_text or "",
            current_field=fresh.current_field,
            form_updates=[],
            progress=self._progress(fresh, p),
            needs_confirm=self._needs_confirm(fresh, step),
            error=ApiError(
                code="turn_in_progress",
                message="Another answer was being handled for this session. Please say that again.",
            ),
        )

    def _prompt(self, s: SessionState, pack: FormPack | None, p: Plan | None, step: Step) -> str:
        """The question for the step that is open now."""
        name = PROMPT_HANDLERS.get(step.state)
        said = getattr(self, name)(s, pack, p, step) if name is not None else None
        return said if said is not None else t("not_understood", s.language)

    def _help(self, s: SessionState, f: FieldDef | None) -> str:
        lang = s.language
        if f is None:
            return t("help_general", lang)
        key = f"hint_{f.type}" if f.type else "hint_other"
        if f.type is FieldType.ENUM:
            hint = t("hint_enum", lang, options=options_text(f, lang, heard_only=s.channel == "phone"))
        else:
            hint = t(key if has(key) else "hint_other", lang)
        return t("help_field", lang, label=loc(f.label, lang), hint=hint)
