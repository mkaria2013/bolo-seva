"""FastAPI entry point.

nginx serves the application on port 8080 and sends /api and /ws here.
Everything is under /api, including the interactive docs at /api/docs.

Error rule: every non-2xx response has the body
``{"error": {"code": "...", "message": "...", "details": [...] | null}}``.
"""

from __future__ import annotations

import logging
import os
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
from app.api import documents, forms, pdf, products, sessions, speech, status
from app.config import Settings
from app.db.store import DEFAULT_DB_PATH, SessionStore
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
        app.state.packs = registry
        store = SessionStore(db_path)
        engine = orchestrator.ConversationEngine(store, registry)
        orchestrator.configure(engine)
        app.state.engine = engine
        # Both of these read configuration only. Neither calls a provider nor
        # the network, so the app still starts with no keys and no network.
        try:
            from app.providers.router import ProviderRouter

            app.state.providers = ProviderRouter()
        except Exception:
            app.state.providers = None
            log.warning("The provider router did not start. Status falls back.")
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
    app.include_router(status.router, prefix="/api")
    app.include_router(forms.router, prefix="/api")
    app.include_router(sessions.router, prefix="/api")
    app.include_router(pdf.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(products.router, prefix="/api")
    app.include_router(speech.router, prefix="/api")
    # nginx proxies /ws straight to here, so this router takes no prefix.
    app.include_router(voice.router)
    return app


app = create_app()
