"""Form Studio: turn a reviewed upload into a pack on disk (plan N5).

    GET  /api/forms/studio/uploads                 -> the live uploads, for the curator to pick one
    POST /api/forms/upload/{upload_id}/promote     -> writes form_packs/<pack_id>/ and reloads the packs

"Fill any form" maps an unknown PDF in memory, for one person, for one
session. When the same form keeps arriving, a curator opens it here, corrects
the names of the boxes in three languages, and saves it as a pack. From then
on the form is in the public list like any other.

**This endpoint writes into the source tree.** So it is refused unless the app
is not in production (``APP_ENV``), or the request carries ``X-Studio-Token``
equal to ``STUDIO_TOKEN``. In production with no token configured it is always
refused. The list of uploads has the same guard: an upload id is the key to
one person's form.

A promoted pack is not a checked pack. ``source.json`` says ``verified:
false`` and every field stays ``"verified": false`` until somebody compares a
print with the bank's paper.

Nothing read from the file (a label can carry a name on a half-filled form)
is logged; counts only.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, HttpUrl, ValidationError

from app.api.limits import limit
from app.clock import today as india_today
from app.forms import ingest
from app.forms.ephemeral import EphemeralPacks, Upload
from app.forms.models import (
    FIELD_ID_PATTERN,
    ApiError,
    Bank,
    Contract,
    ErrorResponse,
    FieldDef,
    FieldMap,
    FieldType,
    FormSource,
    LocalizedText,
    ServiceDef,
)
from app.forms.pack import PACKS_DIR, PackLoadError, PackRegistry, load_all, load_pack
from app.forms.pack_builder import UPLOAD_PREFIX

log = logging.getLogger("app.api.form_studio")

router = APIRouter(prefix="/forms", tags=["studio"])

TOKEN_HEADER = "x-studio-token"
PACK_ID = re.compile(r"^[a-z][a-z0-9_]{2,40}$")
# Names Windows keeps for devices: a directory cannot have them.
_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10)}
# Types the curator may set. An enum needs options and a tick needs a measured box.
_FREE_TYPES = frozenset(t.value for t in FieldType) - {"enum", "bool"}
SERVICE_ID = "fill"
_MAX_TEXT = 200

VERIFICATION_NOTE = (
    "Promoted in Form Studio from an automatic map of an uploaded file. A curator named the "
    "boxes; the positions are the scanner's. Nobody has compared a print with the bank's "
    "paper. A person at a branch must check every box before any field is marked verified."
)

# One promotion at a time: two curators saving the same id must not interleave.
_write_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Contracts
# ---------------------------------------------------------------------------


class PromoteField(Contract):
    """One box of the upload, as the curator wants it in the pack."""

    id: str = Field(pattern=FIELD_ID_PATTERN, max_length=60)
    new_id: str | None = Field(default=None, pattern=FIELD_ID_PATTERN, max_length=60)
    label: LocalizedText
    type: str
    required: bool
    section: str | None = Field(default=None, pattern=FIELD_ID_PATTERN, max_length=40)
    confirm: Literal["explicit", "implicit"] | None = None


class PromoteRequest(Contract):
    pack_id: str = Field(max_length=64)
    title: LocalizedText
    bank_code: str = Field(pattern=r"^[A-Z]{4}$")
    bank_name: LocalizedText
    official_page: HttpUrl | None = None
    pdf_url: HttpUrl | None = None
    service_label: LocalizedText
    fields: list[PromoteField] = Field(default_factory=list, max_length=600)


class PromoteSummary(BaseModel):
    form_id: str
    directory: str  # the name of the new directory under form_packs/
    pages: int
    fields: int
    fields_to_ask: int
    required: list[str]
    optional: list[str]
    sha256: str
    verified: Literal[False] = False
    packs_loaded: int


class StudioUpload(BaseModel):
    upload_id: str
    form_id: str
    pages: int
    fields_to_ask: int


class StudioUploads(BaseModel):
    uploads: list[StudioUpload]
    # True when this server asks for the token (production).
    token_required: bool


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ApiError(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


# The only environment names that open the Studio without a token. Anything
# else counts as production: a typo ("prod", "produciton") must close the door
# that writes into the source tree, not open it.
_OPEN_ENVIRONMENTS = {"development", "dev", "local", "test"}


def _production(request: Request) -> bool:
    return str(request.app.state.settings.app_env).strip().lower() not in _OPEN_ENVIRONMENTS


def allowed(request: Request) -> bool:
    """The guard. Not production: yes. Production: only with the configured token."""
    if not _production(request):
        return True
    configured = request.app.state.settings.studio_token
    given = request.headers.get(TOKEN_HEADER, "")
    if configured is None or not given:
        return False
    return hmac.compare_digest(given.encode("utf-8"), configured.get_secret_value().encode("utf-8"))


def _forbidden() -> JSONResponse:
    return _error(403, "studio_forbidden", "Form Studio is closed on this server. It needs the studio token.")


def _registry(request: Request) -> PackRegistry:
    return request.app.state.packs


def _store(request: Request) -> EphemeralPacks | None:
    return _registry(request).ephemeral


def packs_dir(request: Request) -> Path:
    """The directory this app loaded its packs from (``create_app(packs_dir=...)``)."""
    return Path(getattr(request.app.state, "packs_dir", None) or PACKS_DIR)


def reload_packs(request: Request) -> int:
    """Read the packs directory again, into the registry object everyone already holds.

    The engine, the upload store and the API all keep a reference to the same
    ``PackRegistry``. Its lists are replaced in place, so nobody has to be told
    and the uploads in memory (``registry.ephemeral``) stay attached.
    """
    registry = _registry(request)
    fresh = load_all(packs_dir(request))
    registry.packs = fresh.packs
    registry.errors = fresh.errors
    return len(fresh.packs)


def _short(text: LocalizedText) -> LocalizedText:
    """Trimmed, one line, capped: these words are printed and spoken."""

    def clean(value: str | None) -> str | None:
        value = " ".join((value or "").split())[:_MAX_TEXT]
        return value or None

    return LocalizedText(en=clean(text.en) or "", gu=clean(text.gu), hi=clean(text.hi))


def _dump(model: BaseModel, **kwargs: Any) -> str:
    return json.dumps(model.model_dump(mode="json", exclude_none=True, **kwargs), ensure_ascii=False, indent=2) + "\n"


class _Refused(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _build(upload: Upload, body: PromoteRequest, today: dt.date) -> tuple[FormSource, FieldMap, ServiceDef]:
    """The three models of the new pack. Raises ``_Refused`` for a bad request."""
    pack = upload.pack
    service = next(iter(pack.services.values()))
    changes: dict[str, PromoteField] = {}
    for change in body.fields:
        target = pack.fieldmap.get(change.id)
        if target is None or target.render.leave_blank:
            raise _Refused(422, "unknown_field", "This form has no such box to fill.")
        if change.id in changes:
            raise _Refused(422, "duplicate_field", "A box is named twice in the request.")
        changes[change.id] = change

    rename = {old: (c.new_id or old) for old, c in changes.items()}
    new_ids = [rename.get(f.id, f.id) for f in pack.fieldmap.fields]
    if len(set(new_ids)) != len(new_ids):
        raise _Refused(422, "duplicate_id", "Two boxes would have the same id.")

    fields: list[FieldDef] = []
    for f in pack.fieldmap.fields:
        change = changes.get(f.id)
        raw = f.model_dump(mode="json", exclude_none=True)
        raw["verified"] = False  # whatever the request says: nobody has checked the paper
        if change is not None:
            raw["id"] = rename[f.id]
            raw["label"] = _short(change.label).model_dump(exclude_none=True)
            if change.type != (f.type.value if f.type else None):
                if change.type not in _FREE_TYPES:
                    raise _Refused(422, "bad_type", "This type cannot be set here.")
                raw["type"] = change.type
                raw.pop("options", None)
                cells = raw["placement"].get("cells")
                # The same rule the scanner uses: capitals for a name, DDMMYYYY in an 8-cell date.
                raw["render"] = ingest._render_for(change.type, cells, raw["render"].get("size", 10.0))
            if change.section:
                raw["section"] = change.section
            else:
                raw.pop("section", None)
            if change.confirm:
                raw["confirm"] = change.confirm
            else:
                raw.pop("confirm", None)
        if raw.get("derive_from"):
            raw["derive_from"] = rename.get(raw["derive_from"], raw["derive_from"])
        if raw.get("render", {}).get("wrap_to"):
            raw["render"]["wrap_to"] = [rename.get(w, w) for w in raw["render"]["wrap_to"]]
        try:
            fields.append(FieldDef.model_validate(raw))
        except ValidationError as exc:
            raise _Refused(422, "bad_field", f"A box does not pass the pack contract ({exc.error_count()} error(s)).") from exc

    forced = {rename.get(k, k): v for k, v in service.force.items()}
    asked = [f.id for f in fields if not f.render.leave_blank and f.id not in forced]
    was_required = {rename.get(i, i) for i in service.require}
    wanted = {rename[old]: c.required for old, c in changes.items()}
    required = [i for i in asked if wanted.get(i, i in was_required)]
    if not required:
        raise _Refused(422, "no_required_field", "At least one box must be required, or the form asks nothing.")
    optional = [i for i in asked if i not in set(required)]

    notes = (
        "Promoted in Form Studio from an automatic map (app/forms/ingest.py). The box positions are "
        "the scanner's and were not measured by hand. Every field is unverified."
    )
    try:
        fieldmap = FieldMap(strategy_notes=notes, fields=fields)
        new_service = ServiceDef(
            label=_short(body.service_label),
            require=required,
            optional=optional,
            force=forced,
            ask_only_if={rename.get(k, k): v for k, v in service.ask_only_if.items()},
        )
        source = FormSource(
            form_id=body.pack_id,
            version=today.strftime("%Y-%m"),
            bank=Bank(code=body.bank_code, name=_short(body.bank_name)),
            title=_short(body.title),
            official_page=body.official_page,
            pdf_url=body.pdf_url,
            sha256=hashlib.sha256(upload.pdf).hexdigest(),
            downloaded_at=today,
            pages=len(pack.page_sizes),
            verified=False,
            verification_note=VERIFICATION_NOTE,
            specimen=False,
        )
    except ValidationError as exc:
        raise _Refused(422, "bad_pack", f"The pack does not pass its contract ({exc.error_count()} error(s)).") from exc
    return source, fieldmap, new_service


def _readme(source: FormSource, fieldmap: FieldMap, service: ServiceDef) -> str:
    rows = "\n".join(
        f"| `{f.id}` | `{f.type.value if f.type else 'blank'}` | {f.page} | "
        f"{'required' if f.id in service.require else 'optional' if f.id in service.optional else 'not asked'} |"
        for f in fieldmap.fields
    )
    return (
        f"# {source.form_id}: promoted from an automatic map\n\n"
        f"Saved by Form Studio on {source.downloaded_at.isoformat()} from an uploaded PDF.\n\n"
        "**Not a checked pack.** The scanner found the boxes and a curator named them. "
        "Nobody has compared a print with the bank's paper, so `source.json` says "
        "`verified: false` and every field is `\"verified\": false`.\n\n"
        "## Before this pack is trusted\n\n"
        "1. Fill the form with test answers and print it.\n"
        "2. A person at a branch compares each box with the bank's own copy.\n"
        "3. Only then set `\"verified\": true` on the fields that are right, and fix the rest.\n"
        "4. Check `official_page` and `pdf_url` in `source.json`: `form.pdf` is the uploaded file "
        "with scripts and attachments removed, not a fresh download from the bank.\n\n"
        "## Fields\n\n| id | type | page | asked |\n|---|---|---|---|\n"
        f"{rows}\n"
    )


def _write(directory: Path, pdf: bytes, source: FormSource, fieldmap: FieldMap, service: ServiceDef) -> None:
    (directory / "form.pdf").write_bytes(pdf)
    (directory / "fieldmap.json").write_text(_dump(fieldmap), encoding="utf-8")
    services = {SERVICE_ID: service.model_dump(mode="json", exclude_none=True, exclude_defaults=True)}
    (directory / "services.json").write_text(json.dumps(services, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (directory / "rules.json").write_text("{}\n", encoding="utf-8")
    (directory / "source.json").write_text(_dump(source), encoding="utf-8")
    (directory / "README.md").write_text(_readme(source, fieldmap, service), encoding="utf-8")


def _target(root: Path, pack_id: str) -> Path:
    """Where the pack goes. Raises ``_Refused`` for a bad id or a place outside the packs."""
    if not PACK_ID.fullmatch(pack_id) or pack_id.startswith(UPLOAD_PREFIX) or pack_id in _RESERVED:
        raise _Refused(
            422,
            "bad_pack_id",
            "The pack id is 3 to 41 small letters, digits or '_', starts with a letter and not with 'up_'.",
        )
    root = root.resolve()
    target = (root / pack_id).resolve()
    if target.parent != root or target.name != pack_id:
        raise _Refused(422, "bad_pack_id", "The pack id must name a directory inside the packs.")
    return target


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

ERRORS: dict[int | str, dict[str, Any]] = {code: {"model": ErrorResponse} for code in (403, 404, 409, 422, 429)}


@router.get("/studio/uploads", response_model=StudioUploads, responses=ERRORS)
def studio_uploads(request: Request) -> Any:
    """The uploads still in memory, for the curator to pick one. Ids and counts only."""
    if not allowed(request):
        return _forbidden()
    store = _store(request)
    uploads = store.recent() if store is not None else []
    return StudioUploads(
        uploads=[
            StudioUpload(
                upload_id=u.upload_id,
                form_id=u.form_id,
                pages=len(u.pack.page_sizes),
                fields_to_ask=sum(1 for f in u.pack.fieldmap.fields if not f.render.leave_blank),
            )
            for u in uploads[:50]
        ],
        token_required=_production(request),
    )


@router.post(
    "/upload/{upload_id}/promote",
    response_model=PromoteSummary,
    status_code=201,
    responses=ERRORS,
    dependencies=[Depends(limit("studio_promote", 10))],
)
def promote(request: Request, upload_id: str, body: PromoteRequest) -> Any:
    """Write the upload as a pack on disk, check it with the pack loader, and load it."""
    if not allowed(request):
        return _forbidden()
    store = _store(request)
    upload = store.get(upload_id) if store is not None else None
    if upload is None:
        return _error(404, "not_found", "This upload does not exist or has expired. Upload the form again.")

    root = packs_dir(request)
    today = india_today()
    try:
        target = _target(root, body.pack_id)
        source, fieldmap, service = _build(upload, body, today)
    except _Refused as exc:
        return _error(exc.status, exc.code, exc.message)

    with _write_lock:
        if body.pack_id in _registry(request).packs or target.exists():
            return _error(409, "pack_exists", "A pack with this id already exists. Choose another id.")
        root.mkdir(parents=True, exist_ok=True)
        # Written under a hidden name first (the loader skips names that start with "."),
        # so a half-written pack is never loaded and never left behind.
        staging = root / f".studio_{secrets.token_hex(6)}"
        try:
            staging.mkdir()
            _write(staging, upload.pdf, source, fieldmap, service)
            checked = load_pack(staging)
            if any(f.verified for f in checked.fieldmap.fields) or checked.source.verified:
                raise PackLoadError("a promoted pack cannot be verified")
            staging.rename(target)  # fails if the id was taken meanwhile: never an overwrite
        except PackLoadError as exc:
            shutil.rmtree(staging, ignore_errors=True)
            # The loader's message names a file and a rule, never a customer's value.
            return _error(422, "pack_invalid", f"The pack was not saved: {exc}")
        except OSError as exc:
            shutil.rmtree(staging, ignore_errors=True)
            log.warning("Form Studio could not write a pack: %s", type(exc).__name__)
            return _error(409, "pack_not_written", "The pack could not be written. Nothing was saved.")
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        loaded = reload_packs(request)

    log.info("Form Studio saved a pack: %d field(s), %d page(s).", len(fieldmap.fields), source.pages)
    return PromoteSummary(
        form_id=source.form_id,
        directory=target.name,
        pages=source.pages,
        fields=len(fieldmap.fields),
        fields_to_ask=len(service.require) + len(service.optional),
        required=list(service.require),
        optional=list(service.optional),
        sha256=source.sha256,
        packs_loaded=loaded,
    )
