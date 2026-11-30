"""The state of one conversation session. Owner: the conversation engine.

The store (``db/store.py``) saves this model as JSON after every turn.

Privacy: ``values`` holds the full Aadhaar and PAN, because the form needs
them. Everything that leaves the engine is masked: the API views, the
``form_updates``, the audit trail and the logs (docs/design-rules.md).
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum

from pydantic import BaseModel, Field

from app.forms.models import AgentState, FieldValue, Language


class Awaiting(StrEnum):
    """A sub-question inside a state."""

    NOTHING = "nothing"
    FIELD_CHOICE = "field_choice"  # "which box do you want to change?"
    SPELLING = "spelling"  # a name heard wrong twice: spell it, letter by letter


class PendingValue(BaseModel):
    """A value that the agent heard and now asks the user to confirm."""

    field_id: str
    value: FieldValue
    original: str | None = None  # the text as spoken, for a name
    warning: str | None = None
    spelled: bool = False  # spelled or typed in spelling mode: read back letter by letter
    # "Same as the current address": the other boxes of the block, copied on the yes.
    copies: dict[str, FieldValue] = Field(default_factory=dict)
    same: bool = False


class AuditEvent(BaseModel):
    at: dt.datetime
    kind: str  # "user_turn", "agent_turn", "consent", "value_committed", "final_confirm", ...
    language: Language
    transcript: str | None = None  # masked
    detail: dict[str, str] = Field(default_factory=dict)


class SessionState(BaseModel):
    session_id: str
    created_at: dt.datetime
    updated_at: dt.datetime

    state: AgentState = AgentState.GREETING
    language: Language = Language.GU
    language_locked: bool = False

    consent: bool = False
    # The bank, when it has several forms: the service answer then picks the form.
    bank_code: str | None = None
    form_id: str | None = None
    service_id: str | None = None
    explained: bool = False  # the "N of M boxes apply to you" turn is done
    read_back_ok: bool = False
    confirmed: bool = False
    paused: bool = False

    values: dict[str, FieldValue] = Field(default_factory=dict)
    originals: dict[str, str] = Field(default_factory=dict)
    current_field: str | None = None
    pending: PendingValue | None = None
    awaiting: Awaiting = Awaiting.NOTHING
    retries: dict[str, int] = Field(default_factory=dict)
    # A name the customer said "no" to: how often, and the last spelling heard
    # (the screen offers it to correct one letter).
    name_noes: dict[str, int] = Field(default_factory=dict)
    last_heard: dict[str, str] = Field(default_factory=dict)
    spelling_for: str | None = None  # the box being spelled
    # A box filled by "same as": the box it was copied from. If that one changes,
    # the copy is cleared and asked again, so it can never go stale.
    copied_from: dict[str, str] = Field(default_factory=dict)
    # Before filling a savings form: the account explained from the bank's own pages.
    # None (not decided yet), "area" (asking where the branch is), "decide" (facts told,
    # asking "open this account?"), "done" (or no facts for this service).
    product_stage: str | None = None
    area: str | None = None  # metro_urban, semi_urban, rural
    # Optional boxes the customer chose to fill, and whether "anything else?" is answered.
    extra_fields: list[str] = Field(default_factory=list)
    optional_done: bool = False
    said: list[str] = Field(default_factory=list)  # "say:" keys already spoken

    last_agent_text: str | None = None
    turns: int = 0
    audit: list[AuditEvent] = Field(default_factory=list)
