"""FastAPI entry point.

nginx serves the application on port 8080 and sends /api and /ws here.
Everything is under /api, including the interactive docs at /api/docs.

Error rule: every non-2xx response has the body
``{"error": {"code": "...", "message": "...", "details": [...] | null}}``.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import APP_NAME, __version__
from app.agent import orchestrator
from app.api import (
    delivery,
    documents,
    forms,
    pdf,
    products,
    sessions,
    speech,
    stats,
    status,
    upload_form,
    verify,
    whatsapp_webhook,
)
from app.config import Settings
from app.db import seal
from app.db.store import DEFAULT_DB_PATH, SessionStore
from app.forms.ephemeral import EphemeralPacks
from app.forms.models import ApiError, ErrorResponse
from app.forms.pack import PACKS_DIR, load_all
from app.ws import voice

log = logging.getLogger("app")

ERROR_CODES = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
}


def _error(status_code: int, code: str, message: str, details=None) -> JSONResponse:
    body = ErrorResponse(error=ApiError(code=code, message=message, details=details))
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = ERROR_CODES.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return _error(exc.status_code, code, message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Drop the raw input from the details: it can hold an Aadhaar or a PAN.
        details = [
            {"loc": list(e.get("loc", ())), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return _error(422, "validation_error", "The request is not valid.", jsonable_encoder(details))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return _error(500, "internal_error", "Something went wrong on the server.")


def create_app(
    settings: Settings | None = None,
    packs_dir: Path | None = None,
    session_db: str | Path | None = None,
) -> FastAPI:
    """``session_db``: the SQLite file for sessions. ``":memory:"`` for tests.

    Without it, ``SESSION_DB_PATH`` from the environment, then ``data/sessions.db``
    (``/srv/data/sessions.db`` in Docker).
    """
    settings = settings or Settings.from_env()
    db_path = session_db or os.environ.get("SESSION_DB_PATH", "").strip() or DEFAULT_DB_PATH
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        registry = load_all(packs_dir or PACKS_DIR)
        # Uploaded forms ("fill any form"): in memory, found through registry.get.
        registry.ephemeral = EphemeralPacks()
        app.state.packs = registry
        store = SessionStore(db_path)
        store.purge_idle()  # sessions left from an earlier run: a customer's details, not kept
        # Both of these read configuration only. Neither calls a provider nor
        # the network, so the app still starts with no keys and no network.
        try:
            from app.providers.router import ProviderRouter

            app.state.providers = ProviderRouter()
        except Exception:
            app.state.providers = None
            log.warning("The provider router did not start. Status falls back.")
        assist = None
        if app.state.providers is not None and os.environ.get("LLM_ASSIST", "on").strip().lower() != "off":
            from app.agent.assist import make_assist

            assist = make_assist(app.state.providers)
        # CONFIRM_MODE=all_explicit brings back a spoken yes for every single box.
        confirm_mode = os.environ.get("CONFIRM_MODE", "tiered").strip().lower() or "tiered"
        # With no speech key of its own, this copy borrows the hosted speech server:
        # the customer's voice then leaves this machine, and the consent must say so.
        from app.providers.hosted import hosted_url

        borrows_speech = bool(hosted_url(os.environ)) and settings.sarvam_api_key is None and settings.openai_api_key is None
        engine = orchestrator.ConversationEngine(
            store, registry, assist=assist, confirm_mode=confirm_mode, hosted_speech=borrows_speech
        )
        # The same notifier serves the send button and the delivery question in the conversation.
        engine.notifier = delivery.notifier(app)
        try:
            engine.signing_key = verify.signing_key(app)
        except Exception as exc:  # a broken key setting: forms still go out, without the verify page
            log.warning("Verify key unavailable: %s", type(exc).__name__)
        orchestrator.configure(engine)
        app.state.engine = engine
        # /ws/voice listens and speaks through the same provider chains as /api/speech.
        # With no router, or no key, the socket tells the client to use the browser.
        if app.state.providers is not None:
            from app.ws.transcriber import RouterSynthesizer, RouterTranscriber

            voice.set_transcriber(RouterTranscriber(app.state.providers))
            voice.set_synthesizer(RouterSynthesizer(app.state.providers))
            # Load the keyless voice model, if one is unpacked, before the
            # first customer: a cold model inside the first read-back would cost
            # that turn a filler. On a thread, because the router speaks on one
            # too, and the thread that warms it is the one that will use it.
            # Reads a directory, never the network. With no model: instant.
            from app.providers.tts import local as local_tts

            await asyncio.to_thread(local_tts.warm)
        try:
            from app.products import facts as product_facts

            app.state.products = product_facts.default_registry()
        except Exception:
            app.state.products = None
            log.warning("The product packs did not load.")
        log.info(
            "%s %s started: %d form pack(s), %d pack error(s).",
            APP_NAME,
            __version__,
            len(registry.packs),
            len(registry.errors),
        )
        # The phone greeting is the same words for every caller. Their sound is made now,
        # in the background, so the first caller does not wait for it. Off without a phone line.
        if os.environ.get("TELEPHONY_PROVIDER", "").strip():
            from app.api.telephony import warm_greeting

            warm_greeting(app)
        yield
        store.close()
        log.info("%s stopped.", APP_NAME)

    app = FastAPI(
        title="Bolo Seva API",
        version=__version__,
        description="Gujarati-first voice agent that fills official bank forms.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    _install_error_handlers(app)
    seal_key = seal.secret()
    if seal_key is not None:
        _install_sealed_sessions(app, seal_key)
    app.include_router(status.router, prefix="/api")
    app.include_router(verify.router, prefix="/api")
    app.include_router(stats.router, prefix="/api")
    app.include_router(delivery.router, prefix="/api")
    app.include_router(whatsapp_webhook.router, prefix="/api")
    # Before the forms router: "/forms/upload" must not be read as a form id.
    app.include_router(upload_form.router, prefix="/api")
    # Form Studio (plan N5) saves a reviewed upload as a pack in this directory, then reloads the packs.
    from app.api import form_studio

    app.state.packs_dir = packs_dir or PACKS_DIR
    app.include_router(form_studio.router, prefix="/api")
    app.include_router(forms.router, prefix="/api")
    app.include_router(sessions.router, prefix="/api")
    app.include_router(pdf.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(products.router, prefix="/api")
    app.include_router(speech.router, prefix="/api")
    # nginx proxies /ws straight to here, so this router takes no prefix.
    app.include_router(voice.router)
    # The phone channel: its doors (/api/telephony/...) and its socket (/ws/phone/...) in one router.
    from app.api import telephony

    app.include_router(telephony.router)
    return app



_SESSION_PATH = re.compile(r"^/api/sessions/([^/]+)")


def _install_sealed_sessions(app: FastAPI, key: bytes) -> None:
    """Serverless hosting: any copy of the app can serve any session (see app/db/seal.py)."""
    log.info("Sealed sessions are on: the browser carries each session.")

    @app.middleware("http")
    async def sealed_sessions(request: Request, call_next):  # type: ignore[no-untyped-def]
        match = _SESSION_PATH.match(request.url.path)
        token = request.headers.get(seal.HEADER)
        engine = getattr(request.app.state, "engine", None)
        if match and token and engine is not None:
            carried = seal.unseal(token, key, match.group(1))
            if carried is not None:
                here = engine.store.get(carried.session_id)
                # Restore when this copy has never seen the session, or has an older turn of it.
                if here is None or (here.turns, here.updated_at) < (carried.turns, carried.updated_at):
                    engine.store.save(carried, force=True)  # the browser's copy is the session
        saved: list = []
        reset = seal.saved_in_request.set(saved)
        try:
            response = await call_next(request)
        finally:
            seal.saved_in_request.reset(reset)
        if saved:
            response.headers[seal.HEADER] = seal.seal(saved[-1], key)
        return response


app = create_app()
