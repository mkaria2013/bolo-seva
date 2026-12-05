"""Send the finished form by WhatsApp or email.

* ``GET  /api/sessions/{id}/delivery``  which channels work, and what was sent
* ``POST /api/sessions/{id}/send``      send it

A full address never comes back in a response: only its masked form.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.agent.orchestrator import SessionNotFound
from app.api.limits import limit
from app.forms.models import ApiError, ErrorResponse
from app.forms.render import RenderRefused
from app.notify.service import DeliveryOutcome, Notifier

router = APIRouter(prefix="/sessions", tags=["delivery"])


class SendRequest(BaseModel):
    channel: Literal["whatsapp", "email"]
    # None: the customer's own number or address from the form.
    to: str | None = Field(default=None, max_length=254)


class DeliveryView(BaseModel):
    channel: str
    masked_to: str
    ok: bool
    code: str | None = None
    password_rule: str | None = None


class DeliveryStatus(BaseModel):
    # channel -> can it send now. False means "key not set", not an error.
    channels: dict[str, bool]
    deliveries: list[DeliveryView]


class SendResponse(BaseModel):
    ok: bool
    channel: str
    masked_to: str
    code: str | None = None
    # "dob" or "mobile6": how the customer opens the file. None: not protected.
    password_rule: str | None = None
    repeated: bool = False


def notifier(app: Any) -> Notifier:
    """The application's notifier, made once from the settings."""
    found = getattr(app.state, "notifier", None)
    if found is None:
        found = app.state.notifier = Notifier(app.state.settings)
    return found


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ApiError(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


ERRORS: dict[int | str, dict[str, Any]] = {c: {"model": ErrorResponse} for c in (404, 409, 422, 429, 502, 503)}

# What to tell a person for each reason a send did not happen.
_MESSAGES = {
    "channel_not_ready": (503, "This way of sending is not set up here. Download the form."),
    "bad_address": (422, "That number or address does not look right. Check it and try again."),
    "no_password": (422, "The file cannot be protected with a password, so it was not sent. Download the form."),
    "not_on_whatsapp": (502, "This number is not on WhatsApp. Try email or download the form."),
    "outside_window": (502, "WhatsApp did not accept the message. Ask the customer to send 'Hi' first, then try again."),
    "template_missing": (502, "The WhatsApp message template is not approved yet."),
    "auth_failed": (502, "The sending account was refused. Check its key."),
    "rate_limited": (502, "Too many messages just now. Wait a minute and try again."),
    "too_large": (502, "The file is too large to send. Download the form."),
    "network": (502, "The sending service could not be reached. Try again."),
}


@router.get("/{session_id}/delivery", response_model=DeliveryStatus, responses=ERRORS)
def delivery_status(session_id: str, request: Request) -> DeliveryStatus | JSONResponse:
    try:
        state = request.app.state.engine.get(session_id)
    except SessionNotFound:
        return _error(404, "not_found", f"No session {session_id!r}.")
    return DeliveryStatus(
        channels=notifier(request.app).channels(),
        deliveries=[DeliveryView(**d.model_dump(include=set(DeliveryView.model_fields))) for d in state.deliveries],
    )


@router.post(
    "/{session_id}/send",
    response_model=SendResponse,
    responses=ERRORS,
    # A send reaches someone's phone or inbox: a few a minute is plenty for a desk.
    dependencies=[Depends(limit("send", 6))],
)
def send(
    session_id: str,
    body: SendRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, max_length=128),
) -> SendResponse | JSONResponse:
    from app.api.verify import signing_key

    app = request.app
    try:
        key = signing_key(app)
    except Exception:
        key = None
    try:
        outcome: DeliveryOutcome = notifier(app).send(
            app.state.engine,
            app.state.packs,
            session_id,
            body.channel,
            body.to,
            signing_key=key,
            idempotency_key=idempotency_key,
        )
    except RenderRefused as exc:
        return _error(exc.status, "not_found" if exc.status == 404 else "not_ready", exc.message)
    if not outcome.ok:
        status, message = _MESSAGES.get(outcome.code or "", (502, "The form could not be sent. Download it instead."))
        return _error(status, outcome.code or "unknown", message)
    return SendResponse(
        ok=True,
        channel=outcome.channel,
        masked_to=outcome.masked_to,
        code=outcome.code,
        password_rule=outcome.password_rule,
        repeated=outcome.repeated,
    )
