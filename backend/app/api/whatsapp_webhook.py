"""Messages arriving from WhatsApp, for the bot (``app.channels.whatsapp_bot``).

Two doors, one for each provider:

* ``GET/POST /api/whatsapp/webhook``   Meta's Cloud API
* ``POST     /api/whatsapp/evolution`` an Evolution API server

Anyone on the internet can call these addresses, so each call must prove
where it comes from before a single byte of it is used. Meta signs the body
with the app secret (``X-Hub-Signature-256``); Evolution sends a shared
secret. With no secret configured the door stays shut: an open door would let
a stranger start conversations and have forms sent.

The answer is 200 at once and the message is handled afterwards, because a
provider that waits too long delivers the message again.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request, Response

from app.api.limits import RateGuard
from app.channels.whatsapp_bot import Incoming, WhatsAppBot, router_transcriber

log = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])

MAX_BODY = 6 * 1024 * 1024  # a voice note in base64 is the largest thing that arrives
PER_SENDER_PER_MINUTE = 30


def bot(app: Any) -> WhatsAppBot:
    """The application's bot, made once."""
    found = getattr(app.state, "whatsapp_bot", None)
    if found is None:
        from app.api.delivery import notifier

        providers = getattr(app.state, "providers", None)
        found = app.state.whatsapp_bot = WhatsAppBot(
            app.state.engine,
            notifier(app),
            transcribe=router_transcriber(providers) if providers is not None else None,
        )
    return found


def _sender_guard(app: Any) -> RateGuard:
    guard = getattr(app.state, "whatsapp_guard", None)
    if guard is None:
        guard = app.state.whatsapp_guard = RateGuard(PER_SENDER_PER_MINUTE)
    return guard


def _secret(value: Any) -> str:
    return value.get_secret_value() if value is not None else ""


def _handle_all(app: Any, messages: list[Incoming]) -> None:
    guard = _sender_guard(app)
    for message in messages:
        if guard.allow(message.sender):  # one number cannot flood the engine
            bot(app).handle(message)


# --- Meta ---------------------------------------------------------------------------


def meta_messages(payload: dict[str, Any], fetch_media: Any = None) -> list[Incoming]:
    """The customer messages in one Meta webhook call. Status updates are not messages."""
    out: list[Incoming] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            for raw in (change.get("value") or {}).get("messages") or []:
                sender, message_id, kind = str(raw.get("from") or ""), str(raw.get("id") or ""), raw.get("type")
                if not sender.isdigit() or not message_id:
                    continue
                if kind == "text":
                    out.append(Incoming(message_id, sender, "text", text=str((raw.get("text") or {}).get("body") or "")))
                elif kind == "audio":
                    media_id = str((raw.get("audio") or {}).get("id") or "")
                    audio = fetch_media(media_id) if fetch_media is not None and media_id else None
                    out.append(Incoming(message_id, sender, "audio", audio=audio))
                else:
                    out.append(Incoming(message_id, sender, "other"))
    return out


@router.get("/webhook")
def meta_verify(request: Request) -> Response:
    """Meta's handshake when the webhook address is registered."""
    q = request.query_params
    token = _secret(request.app.state.settings.meta_wa_verify_token)
    if token and q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), token):
        return Response(content=q.get("hub.challenge", ""), media_type="text/plain")
    return Response(status_code=403)


@router.post("/webhook")
async def meta_webhook(request: Request, background: BackgroundTasks) -> Response:
    app = request.app
    secret = _secret(app.state.settings.meta_wa_app_secret)
    body = await request.body()
    if not secret or len(body) > MAX_BODY:
        return Response(status_code=401 if not secret else 413)
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(request.headers.get("x-hub-signature-256", ""), expected):
        return Response(status_code=401)
    try:
        payload = json.loads(body)
    except ValueError:
        return Response(status_code=400)

    def work() -> None:
        from app.api.delivery import notifier

        provider = getattr(notifier(app), "whatsapp", None)
        fetch = getattr(provider, "fetch_media", None)
        _handle_all(app, meta_messages(payload if isinstance(payload, dict) else {}, fetch))

    background.add_task(work)
    return Response(status_code=200)


# --- Evolution -----------------------------------------------------------------------


def evolution_messages(payload: dict[str, Any]) -> list[Incoming]:
    """The customer message in one Evolution webhook call.

    Our own outgoing messages come back through the same webhook (``fromMe``);
    answering them would make the bot talk to itself. Group chats are ignored.
    """
    if str(payload.get("event") or "").replace("_", ".").lower() != "messages.upsert":
        return []
    data = payload.get("data") or {}
    key = data.get("key") or {}
    jid = str(key.get("remoteJid") or "")
    if key.get("fromMe") or not jid.endswith("@s.whatsapp.net"):
        return []
    sender, message_id = jid.split("@", 1)[0], str(key.get("id") or "")
    if not sender.isdigit() or not message_id:
        return []
    message = data.get("message") or {}
    text = message.get("conversation") or (message.get("extendedTextMessage") or {}).get("text")
    if isinstance(text, str) and text.strip():
        return [Incoming(message_id, sender, "text", text=text)]
    if "audioMessage" in message:
        encoded = message.get("base64") or data.get("base64")
        audio: bytes | None = None
        if isinstance(encoded, str):
            try:
                audio = base64.b64decode(encoded, validate=True)
            except ValueError:
                audio = None
        return [Incoming(message_id, sender, "audio", audio=audio)]
    return [Incoming(message_id, sender, "other")]


@router.post("/evolution")
async def evolution_webhook(request: Request, background: BackgroundTasks) -> Response:
    app = request.app
    secret = _secret(app.state.settings.evolution_webhook_secret)
    given = request.headers.get("x-webhook-secret") or request.query_params.get("secret", "")
    if not secret or not hmac.compare_digest(given, secret):
        return Response(status_code=401)
    body = await request.body()
    if len(body) > MAX_BODY:
        return Response(status_code=413)
    try:
        payload = json.loads(body)
    except ValueError:
        return Response(status_code=400)
    messages = evolution_messages(payload if isinstance(payload, dict) else {})
    background.add_task(_handle_all, app, messages)
    return Response(status_code=200)
