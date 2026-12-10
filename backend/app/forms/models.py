"""Shared contracts for Bolo Seva.

Source of truth: docs/design-rules.md the forms and PDF side owns this file.
the conversation engine and the browser app write code against these models. Do not change a
contract after the freeze on 28 November, 22:00, without a team decision.

The file has four parts:

1. Form pack files: source.json, fieldmap.json, services.json, rules.json.
2. REST responses: health, status, forms.
3. The turn request and the turn response (section 5.4).
4. The WebSocket event envelope (section 5.5).

Coordinate rule for every placement: PDF points (1/72 inch), origin at the
bottom-left corner of the page, as in the PDF itself. (x, y) is the
bottom-left corner of the box. A browser overlay must flip the y axis:
``top_px = (page_height - y - height) * scale``.
"""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    RootModel,
    model_validator,
)

FIELD_ID_PATTERN = r"^[a-z][a-z0-9_]*$"
# A field reference in services.json may end with "*" to match a prefix,
# for example "address_*" or "nominee_*".
FIELD_REF_PATTERN = r"^[a-z][a-z0-9_]*\*?$"


class Contract(BaseModel):
    """Base for every contract. Unknown keys are an error, so a typo fails early."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Shared value types
# ---------------------------------------------------------------------------


class Language(StrEnum):
    GU = "gu-IN"
    HI = "hi-IN"
    EN = "en-IN"
    MR = "mr-IN"


class LocalizedText(Contract):
    """User text in each language. English is mandatory. It is the fallback.

    ``mr`` (Marathi) was added after the first packs were written, so most
    packs do not have it: a missing language always reads as English.
    """

    en: str = Field(min_length=1)
    gu: str | None = None
    hi: str | None = None
    mr: str | None = None


class FieldType(StrEnum):
    """Section 5.2. Do not add a type without a team decision."""

    TEXT = "text"  # string, as spoken
    NAME = "name"  # string, plus a Latin capital form
    DATE = "date"  # ISO 8601 string, "1991-04-17"
    MOBILE_IN = "mobile_in"  # 10 digits, string
    AADHAAR = "aadhaar"  # 12 digits, string, masked in all logs
    PAN = "pan"  # 10 characters, upper case
    IFSC = "ifsc"  # 11 characters, upper case
    PINCODE = "pincode"  # 6 digits, string
    INR_AMOUNT = "inr_amount"  # integer, rupees
    ENUM = "enum"  # the option code, not the label
    BOOL = "bool"  # true or false


# A canonical field value. Dates are ISO strings, amounts are integers.
FieldValue = str | int | bool | None


class ApiError(Contract):
    """The error body. Every non-2xx response is {"error": ApiError}."""

    code: str = Field(min_length=1, examples=["not_found"])
    message: str
    details: list[dict[str, Any]] | None = None


class ErrorResponse(Contract):
    error: ApiError


# ---------------------------------------------------------------------------
# 1. Form pack files
# ---------------------------------------------------------------------------


class Bank(Contract):
    code: str = Field(pattern=r"^[A-Z]{4}$", examples=["SBIN"])
    name: LocalizedText


class FormSource(Contract):
    """source.json: where the PDF came from and how far we trust the map."""

    form_id: str = Field(pattern=FIELD_ID_PATTERN)
    version: str = Field(min_length=1)
    bank: Bank
    title: LocalizedText
    official_page: HttpUrl | None = None
    pdf_url: HttpUrl | None = None
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    downloaded_at: dt.date
    pages: int = Field(ge=1)
    verified: bool
    verification_note: str | None = None
    # True for a form that we generated ourselves. It is not a bank document.
    specimen: bool = False
    # False: not offered in a conversation's bank and service menu, where it would
    # repeat another form's service (the Gujarati print of the same account form).
    # It is still filled when chosen by its id, or when the same file is uploaded.
    listed: bool = True


class Anchor(Contract):
    """A label on the page. The value goes at an offset from this label."""

    text: str = Field(min_length=1)
    occurrence: int = Field(default=1, ge=1)


class Positioned(Contract):
    """A position is an anchor plus an offset, or an absolute (x, y).

    docs/design-rules.md prefers anchors, because anchors survive a re-issue of
    the PDF. Absolute positions are for generated forms and image-only scans.
    """

    anchor: Anchor | None = None
    dx: float = 0.0
    dy: float = 0.0
    x: float | None = Field(default=None, ge=0)
    y: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _anchor_or_absolute(self) -> Positioned:
        has_abs = self.x is not None or self.y is not None
        if self.anchor is not None and has_abs:
            raise ValueError("use an anchor or an absolute x/y, not both")
        if self.anchor is None and (self.x is None or self.y is None):
            raise ValueError("an absolute position needs both x and y")
        return self


class AcroFormPlacement(Contract):
    type: Literal["acroform"]
    field_name: str = Field(min_length=1)


class CombPlacement(Positioned):
    """A row of character cells. One character goes in each cell."""

    type: Literal["comb"]
    cells: int = Field(ge=1)
    cell_width: float = Field(gt=0)
    height: float = Field(gt=0)


class LinePlacement(Positioned):
    """A free-text line or box."""

    type: Literal["line"]
    width: float = Field(gt=0)
    height: float = Field(default=14.0, gt=0)


class CheckboxOption(Positioned):
    size: float = Field(default=10.0, gt=0)


class CheckboxGroupPlacement(Contract):
    """One tick box for each option code. The filler marks one box."""

    type: Literal["checkbox_group"]
    options: dict[str, CheckboxOption] = Field(min_length=1)


class RegionPlacement(Positioned):
    """An area such as a signature box or a photo box."""

    type: Literal["region"]
    w: float = Field(gt=0)
    h: float = Field(gt=0)


Placement = Annotated[
    AcroFormPlacement
    | CombPlacement
    | LinePlacement
    | CheckboxGroupPlacement
    | RegionPlacement,
    Field(discriminator="type"),
]


class Render(Contract):
    """How to print the canonical value. Rendering is a separate, simple step."""

    case: Literal["upper", "as_is"] | None = None
    font: Literal["mono", "sans"] = "mono"
    size: float = Field(default=10.0, gt=0)
    align: Literal["left", "center", "right"] = "left"
    # Date layout for the box, for example "DDMMYYYY" or "DD/MM/YYYY".
    format: str | None = None
    # The mark for a tick box.
    mark: str | None = None
    # Overflow goes to these fields, in order.
    wrap_to: list[str] = Field(default_factory=list)
    # Print one comma-separated piece of the value: "RAJKOT, GUJARAT" with part 1
    # is GUJARAT, for a form with separate city, district and state boxes.
    part: int | None = Field(default=None, ge=0)
    # True for signature, thumb and photo areas. The filler never marks them.
    leave_blank: bool = False
    reason: str | None = None

    @model_validator(mode="after")
    def _blank_needs_reason(self) -> Render:
        if self.leave_blank and not self.reason:
            raise ValueError("leave_blank needs a reason")
        return self


class FieldDef(Contract):
    """One fillable position on the form. Keys from section 5.6, plus type and label."""

    id: str = Field(pattern=FIELD_ID_PATTERN)
    page: int = Field(ge=1)
    # The data type. A blank-by-design region (a signature) has no type.
    type: FieldType | None = None
    label: LocalizedText
    placement: Placement
    render: Render
    max_chars: int | None = Field(default=None, ge=1)
    # Option code -> label, for an enum field.
    options: dict[str, LocalizedText] | None = None
    # The part of the form this box belongs to ("address", "nominee"). The
    # read-back goes part by part; without it the page number groups the boxes.
    section: str | None = None
    # How the value is confirmed. "explicit": the agent reads it back and waits
    # for a yes. "implicit": it is written at once and echoed with the next
    # question; "no" takes it back. None: decided by the type (app.agent.readback).
    confirm: Literal["explicit", "implicit"] | None = None
    # The id of a PIN code box of the same address. When that PIN code is known,
    # this box (city and state) is offered from the postal directory and the
    # customer only says yes; the PIN code is therefore asked first.
    derive_from: str | None = Field(default=None, pattern=FIELD_ID_PATTERN)
    verified: bool

    @model_validator(mode="after")
    def _consistent(self) -> FieldDef:
        if self.render.leave_blank:
            if self.type is not None:
                raise ValueError(f"{self.id}: a leave_blank field has no type")
        elif self.type is None:
            raise ValueError(f"{self.id}: a fillable field needs a type")

        if self.type is FieldType.ENUM and not self.options:
            raise ValueError(f"{self.id}: an enum field needs options")
        if self.type is not FieldType.ENUM and self.options:
            raise ValueError(f"{self.id}: only an enum field has options")

        if isinstance(self.placement, CheckboxGroupPlacement):
            if self.type is not FieldType.ENUM:
                raise ValueError(f"{self.id}: a checkbox_group must be an enum field")
            if set(self.placement.options) != set(self.options or {}):
                raise ValueError(
                    f"{self.id}: checkbox options must match the enum options"
                )

        if isinstance(self.placement, CombPlacement) and self.max_chars is not None:
            if self.max_chars > self.placement.cells:
                raise ValueError(f"{self.id}: max_chars is larger than the cell count")
        return self


class FieldMap(Contract):
    """fieldmap.json."""

    strategy_notes: str | None = None
    fields: list[FieldDef] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_unique_and_wraps_exist(self) -> FieldMap:
        ids = [f.id for f in self.fields]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate field ids: {dupes}")
        known = set(ids)
        for f in self.fields:
            missing = [w for w in f.render.wrap_to if w not in known]
            if missing:
                raise ValueError(f"{f.id}: wrap_to names unknown fields {missing}")
        return self

    def get(self, field_id: str) -> FieldDef | None:
        return next((f for f in self.fields if f.id == field_id), None)


# In services.json, ``"force": {"date": "@today"}`` fills that box with the day
# the form is filled. Nobody should have to say what day it is.
TODAY_TOKEN = "@today"


class ServiceDef(Contract):
    """One service in services.json.

    The planner (the conversation engine) resolves:
    ``require ∪ (ask_only_if where true) ∪ (rule effects) − skip``.
    A field outside that set is never asked and never printed.
    """

    label: LocalizedText
    require: list[Annotated[str, Field(pattern=FIELD_REF_PATTERN)]] = Field(
        min_length=1
    )
    skip: list[Annotated[str, Field(pattern=FIELD_REF_PATTERN)]] = Field(
        default_factory=list
    )
    # Boxes the customer may add if they want (email, PAN, passport...). Not asked
    # unless chosen; then asked, checked and confirmed like any other box.
    optional: list[Annotated[str, Field(pattern=FIELD_REF_PATTERN)]] = Field(
        default_factory=list
    )
    # field id -> condition expression, for example "has_pan == true".
    ask_only_if: dict[str, str] = Field(default_factory=dict)
    # field id -> fixed value that the service sets without a question.
    force: dict[str, FieldValue] = Field(default_factory=dict)
    # What the customer carries to the branch with this form. Printed on the
    # summary sheet and said after the final yes. The usual list, not a promise:
    # the sheet says the branch may ask for more.
    documents: list[LocalizedText] = Field(default_factory=list)


class Services(RootModel[dict[str, ServiceDef]]):
    """services.json: service id -> ServiceDef."""

    @model_validator(mode="after")
    def _not_empty(self) -> Services:
        if not self.root:
            raise ValueError("services.json needs at least one service")
        return self


class RuleDef(BaseModel):
    """One rule in rules.json.

    ``trigger`` is a condition expression. ``effects`` is a list of
    ``verb:argument`` strings, for example ``require:guardian_name`` or
    ``say:minor_account_explain``. the conversation engine owns the meaning of the verbs.
    Other keys are allowed, because rules such as the nominee rule need them.
    """

    model_config = ConfigDict(extra="allow")

    trigger: str | None = None
    effects: list[str] = Field(default_factory=list)
    note: str | None = None


class Rules(RootModel[dict[str, RuleDef]]):
    """rules.json: rule id -> RuleDef. An empty file ({}) is valid."""


# ---------------------------------------------------------------------------
# 2. REST responses
# ---------------------------------------------------------------------------


class HealthResponse(Contract):
    ok: Literal[True] = True


class CapabilityName(StrEnum):
    FORM_SOURCE = "form_source"
    PRODUCT_FACTS = "product_facts"
    STT = "stt"
    TTS = "tts"
    LLM = "llm"
    OCR = "ocr"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class CapabilityMode(StrEnum):
    """What serves a capability now. The UI labels (docs/design-rules.md) are in brackets."""

    LOCAL_KEY = "local_key"  # a provider with a key ("Local key")
    KEYLESS = "keyless"  # a provider that needs no key ("Offline")
    KEY_NOT_SET = "key_not_set"  # nothing can serve it ("key not set")


class ProviderReason(StrEnum):
    KEY_SET = "key_set"
    KEYLESS = "keyless"
    KEY_NOT_SET = "key_not_set"
    DISABLED = "disabled"
    UNKNOWN_PROVIDER = "unknown_provider"


class ProviderState(Contract):
    provider: str
    ready: bool
    reason: ProviderReason


class CapabilityStatus(Contract):
    capability: CapabilityName
    active_provider: str | None
    mode: CapabilityMode
    chain: list[ProviderState]


class PackError(Contract):
    pack: str
    error: str


class FormPackStatus(Contract):
    loaded: list[str]
    errors: list[PackError]


class StatusResponse(Contract):
    """GET /api/status. It never contains a key value, only whether a key is set."""

    app: str
    version: str
    # True when no capability uses a key. This is the judges' path.
    keyless: bool
    # The status comes from the configuration. It is not a live health probe.
    basis: Literal["configuration"] = "configuration"
    capabilities: list[CapabilityStatus]
    form_packs: FormPackStatus


class PageSize(Contract):
    page: int = Field(ge=1)
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class ServiceSummary(Contract):
    id: str
    label: LocalizedText


class FormSummary(Contract):
    """One item of GET /api/forms."""

    form_id: str
    version: str
    bank: Bank
    title: LocalizedText
    pages: int
    field_count: int
    services: list[ServiceSummary]
    verified: bool
    specimen: bool


class FormDetail(Contract):
    """GET /api/forms/{form_id}: the field map and the service list."""

    form_id: str
    source: FormSource
    # "bundled" until the live fetch exists.
    form_source: Literal["bundled", "live"]
    pdf_path: str = Field(examples=["/api/forms/mock_demo_form/pdf"])
    page_sizes: list[PageSize]
    fields: list[FieldDef]
    services: dict[str, ServiceDef]
    rules: dict[str, RuleDef]


# ---------------------------------------------------------------------------
# 3. Sessions and turns (section 5.3, 5.4). the conversation engine owns the behaviour.
# ---------------------------------------------------------------------------


class AgentState(StrEnum):
    """The conversation states from docs/design-rules.md

    Global intents (correction, help, pause, language change, product fact)
    are not states. They can happen in any state.
    """

    GREETING = "GREETING"
    CONSENT = "CONSENT"
    BANK_PICK = "BANK_PICK"
    SERVICE_PICK = "SERVICE_PICK"
    EXPLAIN_PRODUCT = "EXPLAIN_PRODUCT"
    OPTIONAL_PICK = "OPTIONAL_PICK"  # "anything else to fill?" before the read-back (additive)
    FORM_FETCH = "FORM_FETCH"
    EXPLAIN_REQUIREMENTS = "EXPLAIN_REQUIREMENTS"
    DOCUMENTS = "DOCUMENTS"
    FILLING = "FILLING"
    SECTION_READ_BACK = "SECTION_READ_BACK"
    FINAL_CONFIRM = "FINAL_CONFIRM"
    RENDER_PDF = "RENDER_PDF"
    DELIVER = "DELIVER"


class InputSource(StrEnum):
    TYPED = "typed"
    VOICE = "voice"
    OCR = "ocr"


class CreateSessionRequest(Contract):
    """POST /api/sessions body. Every key is optional.

    With one form pack and one service, the engine chooses them itself.
    """

    form_id: str | None = None
    service_id: str | None = None
    language: Language | None = None


class SessionCreated(Contract):
    """POST /api/sessions.

    ``session_id`` is the frozen contract. The other keys are an additive
    extension (the conversation engine, 29 Nov): the opening line, so the UI can show and
    speak it without a second request.
    """

    session_id: str = Field(min_length=1)
    state: AgentState | None = None
    language: Language | None = None
    agent_text: str | None = None


class SetLanguageRequest(Contract):
    """POST /api/sessions/{id}/language: the user tapped the language badge."""

    language: Language


class TurnRequest(Contract):
    """POST /api/sessions/{id}/turn."""

    text: str = Field(min_length=1, max_length=2000)
    language_hint: Language | None = None
    # A turn comes from the keyboard or the microphone. OCR does not make a turn.
    source: Literal["typed", "voice"] = "typed"
    # Additive (V-1). The same id twice is the same turn: the stored reply comes
    # back and nothing is answered a second time (a client that reconnected).
    turn_id: str | None = Field(default=None, min_length=1, max_length=64)


class FormUpdate(Contract):
    field_id: str = Field(pattern=FIELD_ID_PATTERN)
    value: FieldValue
    source: InputSource


class Progress(Contract):
    filled: int = Field(ge=0)
    required: int = Field(ge=0)
    skipped: int = Field(ge=0)


class TurnResponse(Contract):
    """The result of one agent turn. ``run_turn`` (section 5.7) returns this."""

    state: AgentState
    language: Language
    agent_text: str
    current_field: str | None = None
    form_updates: list[FormUpdate] = Field(default_factory=list)
    progress: Progress
    needs_confirm: bool = False
    error: ApiError | None = None


# Section 5.7 names the return type of run_turn "TurnResult".
TurnResult = TurnResponse


class SessionView(Contract):
    """GET /api/sessions/{id}: the session state and all field values.

    Aadhaar and PAN values are masked. The full values go only to the PDF
    renderer, through ``app.agent.orchestrator.get_session_values``.
    """

    session_id: str
    state: AgentState
    language: Language
    language_locked: bool
    # The chosen bank while its service (and so its form) is still open. Additive, 30 Nov.
    bank_code: str | None = None
    # Spelling mode (additive): the box being spelled, and the last spelling the
    # agent read back for it, so the screen can offer it for a one-letter fix.
    product_stage: str | None = None  # "area" / "decide" while the account is explained (additive)
    # Optional boxes the customer can still add, in the order they are offered (additive).
    optional_fields: list[str] = Field(default_factory=list)
    # The form is made and the agent is still asking where to send it (additive). A screen
    # that hides its answer box once the form is done keeps it open while this is true.
    delivery_open: bool = False
    spelling_field: str | None = None
    last_heard: str | None = None
    form_id: str | None
    service_id: str | None
    current_field: str | None
    agent_text: str | None
    values: dict[str, FieldValue]
    progress: Progress
    needs_confirm: bool
    consent: bool
    confirmed: bool


# ---------------------------------------------------------------------------
# 4. WebSocket events (section 5.5). The names must not change.
# ---------------------------------------------------------------------------


class WsEventName(StrEnum):
    PARTIAL_TRANSCRIPT = "partial_transcript"
    FINAL_TRANSCRIPT = "final_transcript"
    LANGUAGE_CHANGE = "language_change"
    AGENT_TEXT = "agent_text"
    FORM_UPDATE = "form_update"
    STATE_CHANGE = "state_change"
    AUDIO_CHUNK = "audio_chunk"
    PROVIDER_USED = "provider_used"
    ERROR = "error"
    # Additive (V-1): the server has no voice for this text, the browser speaks it.
    SPEAK_IN_BROWSER = "speak_in_browser"
    PONG = "pong"


class WsEvent(Contract):
    """Every WebSocket message: {"event": "<name>", "data": {...}}."""

    event: WsEventName
    data: dict[str, Any] = Field(default_factory=dict)
