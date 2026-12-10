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

from app.forms.models import AgentState, FieldValue, Language, TurnResponse


class Awaiting(StrEnum):
    """A sub-question inside a state."""

    NOTHING = "nothing"
    FIELD_CHOICE = "field_choice"  # "which box do you want to change?"
    SPELLING = "spelling"  # a name heard wrong twice: spell it, letter by letter
    BOX_GUESS = "box_guess"  # "do you want to change <box>?": the box the words fit best, for a yes


class PendingValue(BaseModel):
    """A value that the agent heard and now asks the user to confirm."""

    field_id: str
    value: FieldValue
    original: str | None = None  # the text as spoken, for a name
    warning: str | None = None
    spelled: bool = False  # spelled or typed in spelling mode: read back letter by letter
    derived: bool = False  # offered from the postal directory, not said by the customer
    # "Same as the current address": the other boxes of the block, copied on the yes.
    copies: dict[str, FieldValue] = Field(default_factory=dict)
    same: bool = False


class QueuedAnswer(BaseModel):
    """Words that came with another answer and belong to a later box (app.agent.multi)."""

    field_id: str
    text: str


class DeliveryRecord(BaseModel):
    """One attempt to send the form somewhere. The address is masked; the full one is not kept."""

    key: str  # The same key twice is the same send: it is not repeated.
    channel: str  # "whatsapp" or "email"
    masked_to: str
    ok: bool
    code: str | None = None  # why it failed, or the provider's "sent"
    password_rule: str | None = None  # "dob" or "mobile6": how the file opens
    at: dt.datetime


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
    # Raised by one on every write. A copy is written only while the stored
    # session still has the version this copy was read at (app.db.store.save).
    version: int = 0

    state: AgentState = AgentState.GREETING
    language: Language = Language.GU
    language_locked: bool = False

    consent: bool = False
    # The bank, when it has several forms: the service answer then picks the form.
    bank_code: str | None = None
    form_id: str | None = None
    service_id: str | None = None
    explained: bool = False  # the "N of M boxes apply to you" turn is done
    # True when every required box was read back and accepted. The engine keeps
    # it in step with ``read_ok``; the state machine reads only this flag.
    read_back_ok: bool = False
    # The boxes whose read-back the customer accepted. The read-back goes part
    # by part, and a correction takes out only the corrected box, so one change
    # re-reads one part and not the whole form.
    read_ok: list[str] = Field(default_factory=list)
    # The boxes in the order they were asked, so that "go back" knows the one before.
    asked: list[str] = Field(default_factory=list)
    # The box written without a yes on the last turn (a low-risk box, echoed
    # with the next question). A "no" on the next turn takes it back.
    last_implicit: str | None = None
    implicit_hint_given: bool = False  # "say no if that is wrong" was said once
    confirmed: bool = False
    paused: bool = False

    values: dict[str, FieldValue] = Field(default_factory=dict)
    originals: dict[str, str] = Field(default_factory=dict)
    current_field: str | None = None
    pending: PendingValue | None = None
    awaiting: Awaiting = Awaiting.NOTHING
    # Boxes the customer's words fit, best first, while "do you want to change <box>?" is open.
    box_guesses: list[str] = Field(default_factory=list)
    retries: dict[str, int] = Field(default_factory=dict)
    # A name the customer said "no" to: how often, and the last spelling heard
    # (the screen offers it to correct one letter).
    name_noes: dict[str, int] = Field(default_factory=dict)
    last_heard: dict[str, str] = Field(default_factory=dict)
    spelling_for: str | None = None  # the box being spelled
    # A box filled by "same as": the box it was copied from. If that one changes,
    # the copy is cleared and asked again, so it can never go stale.
    copied_from: dict[str, str] = Field(default_factory=dict)
    # The boxes that one "same as" filled together: the box that was asked ->
    # every box of that block (itself included). A correction clears this block.
    copy_groups: dict[str, list[str]] = Field(default_factory=dict)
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
    # Values heard together with another answer ("... Anand 388001"), waiting for
    # the box they came with to be settled. Then each is checked and confirmed
    # like any answer. Emptied when that box is rejected or the form changes.
    pending_queue: list[QueuedAnswer] = Field(default_factory=list)
    # Values the plan wrote without a question (a service's "force"), so they can
    # be taken back when the plan changes and no longer sets them.
    forced_by_plan: dict[str, FieldValue] = Field(default_factory=dict)
    # Boxes for which the customer refused the value offered from a lookup: not offered again.
    derive_declined: list[str] = Field(default_factory=list)
    # Boxes the customer asked to be asked later: they move to the end of the questions.
    deferred: list[str] = Field(default_factory=list)
    # Boxes the customer does not have a value for and chose to leave empty. They
    # are not asked again, not counted as required, and the summary sheet says so.
    blank_by_choice: list[str] = Field(default_factory=list)
    # Where the conversation happens: "web" (the desk), "whatsapp" (the bot), "phone".
    channel: str = "web"
    # Every attempt to send the form by WhatsApp or email, newest last.
    deliveries: list[DeliveryRecord] = Field(default_factory=list)
    # The delivery question after the final yes: None (not asked), "ask_channel",
    # "ask_to", "confirm_to", "done".
    delivery_stage: str | None = None
    delivery_channel: str | None = None
    delivery_to: str | None = None  # the address being confirmed; cleared once sent
    voice_turns: int = 0  # how many of the turns were spoken, for the impact numbers
    counted: bool = False  # this session's finished form is already in the impact numbers
    # The last turn that came with an id, and its reply. The same id again gets this
    # reply back: a client that reconnected and resent does not answer twice (V-1).
    last_turn_id: str | None = None
    last_turn_response: TurnResponse | None = None
    audit: list[AuditEvent] = Field(default_factory=list)
