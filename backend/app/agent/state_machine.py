"""Which state comes next, and which field to ask.

This is a pure function of the session and the plan. The same answers always
give the same sequence of states and fields. The model never decides this.

    GREETING -> CONSENT -> BANK_PICK -> SERVICE_PICK -> FILLING (field by field)
             -> SECTION_READ_BACK -> FINAL_CONFIRM -> RENDER_PDF

States that need no answer are passed without a turn: BANK_PICK with one
form pack, SERVICE_PICK with one service, FORM_FETCH and EXPLAIN_REQUIREMENTS
(the orchestrator says those lines in the same reply as the first question).
EXPLAIN_PRODUCT comes with the product facts (Block 5).

A correction clears a value, and "the first empty required field" is then
that field again. So a correction needs no special state.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.agent.planner import Plan
from app.db.models import SessionState
from app.forms.models import AgentState


@dataclass(frozen=True)
class Step:
    state: AgentState
    field_id: str | None = None


def next_step(session: SessionState, plan: Plan | None, channels_ready: bool = False) -> Step:
    """``channels_ready``: WhatsApp or email can send here. Only then is the
    customer asked where to send the form; with no channel the conversation
    ends at the download, as it always did."""
    if not session.consent:
        return Step(AgentState.CONSENT)
    if session.form_id is None and session.bank_code is None:
        return Step(AgentState.BANK_PICK)
    if session.service_id is None or plan is None:
        return Step(AgentState.SERVICE_PICK)
    if session.product_stage in ("area", "decide"):
        return Step(AgentState.EXPLAIN_PRODUCT)
    if session.pending is not None:
        return Step(AgentState.FILLING, session.pending.field_id)
    field_id = plan.next_empty(session.values)
    if field_id is not None:
        return Step(AgentState.FILLING, field_id)
    if plan.refused:
        # A rule says this form cannot be made for this person (a scheme's age
        # limit). The conversation rests here: no read-back, no final yes, no
        # PDF. A correction of the answer, or another form, moves it on.
        return Step(AgentState.EXPLAIN_REQUIREMENTS)
    if plan.optional and not session.optional_done:
        return Step(AgentState.OPTIONAL_PICK)
    if not session.read_back_ok:
        return Step(AgentState.SECTION_READ_BACK)
    if not session.confirmed:
        return Step(AgentState.FINAL_CONFIRM)
    if channels_ready and session.delivery_stage != "done":
        return Step(AgentState.DELIVER)
    return Step(AgentState.RENDER_PDF)
