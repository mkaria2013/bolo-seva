"""Fill any form: the upload endpoints (plan N12.2, N12.3, N12.5).

    POST   /api/forms/upload                      -> UploadSummary
    GET    /api/forms/upload/{upload_id}          -> UploadReview (boxes for the review screen)
    PATCH  /api/forms/upload/{upload_id}/fields   -> UploadSummary (turn a box on or off, relabel)
    DELETE /api/forms/upload/{upload_id}          -> 204

The order of work for an upload is fixed:

1. Sanitize (``app.forms.sanitize``): magic bytes, limits, no scripts.
2. A form we already reviewed? The SHA-256 of the original bytes decides.
   Then the reviewed pack is used and nothing is stored.
3. Scan and curate the cleaned bytes, in a worker thread with a time limit.
4. Build an in-memory pack (``app.forms.ephemeral``) under an ``up_...`` id.

After that the form is an ordinary form id: ``POST /api/sessions`` with
``form_id: "up_..."`` starts the usual conversation.

Sealed sessions (serverless hosting): the pack lives in this process only, so
another copy of the app could not serve the session. Version 1 refuses with
``upload_needs_full_app`` there instead of failing later, mid-conversation.

Privacy: a form can arrive half filled. Nothing read from the file (labels,
values, the file name) is ever logged; sizes and counts only.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, File, Form, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from app.api import limits
from app.db import seal
from app.forms import autocurate, filler, ingest, photo, rasterize
from app.forms.ephemeral import EphemeralPacks, Upload
from app.forms.models import (
    AcroFormPlacement,
    ApiError,
    CheckboxGroupPlacement,
    CombPlacement,
    ErrorResponse,
    FieldType,
    LinePlacement,
    PageSize,
    Placement,
    RegionPlacement,
)
from app.forms.pack import PackRegistry
from app.forms.pack_builder import PackBuildError
from app.forms.sanitize import MAX_BYTES, UploadRefused, sanitize, sniff

log = logging.getLogger("app.api.upload_form")

router = APIRouter(prefix="/forms/upload", tags=["upload"])

# A PDF that takes longer than this to scan is refused, not waited for.
PARSE_TIMEOUT_S = 20.0
# Reading the words off a photo takes longer than scanning a PDF's own text.
PHOTO_TIMEOUT_S = 45.0
PHOTO_WARNING = "This form was read from a photo. Check every box before you fill it."
# A form whose labels are drawn carries no words to read, so they are read off a
# picture of the page. That takes a few seconds a page, and runs after the scan.
# This and PARSE_TIMEOUT_S together must stay under the 120 s that nginx waits
# for the API (nginx/nginx.conf), or the citizen gets a gateway error instead of
# the answer. 20 + 75 leaves a margin for the upload itself.
OCR_BUDGET_S = 75.0
DRAWN_WARNING = (
    "The words on this form are drawn, so they were read as a picture. "
    "Check every box before you fill it."
)
_PHOTO_UNREADABLE = (
    "The words on this photo could not be read. Take it again: the whole page, "
    "flat, straight from above, in good light. A JPG or PNG photo works."
)
UPLOADS_PER_MINUTE = 5

# A box with one of these reasons can never be asked, whatever the review says:
# a signature is the user's own, an office box is the bank's, a secret (OTP,
# PIN, CVV) is never ours to hold, and the filler cannot tick or write the rest.
LOCKED_REASONS = frozenset({"signature", "office_use", "secret", "checkbox", "read_only"})
# Types the review may set. An enum needs options and a tick needs a reviewed box.
_FREE_TYPES = frozenset(t.value for t in FieldType) - {"enum", "bool"}

_STATUS = {
    "too_large": 413,
    "too_many_pages": 413,
    "not_a_pdf": 415,
    "photo_needs_vision": 415,
}

_placement = TypeAdapter(Placement)
_workers = concurrent.futures.ThreadPoolExecutor(max_workers=2, thread_name_prefix="upload-scan")


# ---------------------------------------------------------------------------
# Contracts
# ---------------------------------------------------------------------------


class Skipped(BaseModel):
    label: str
    reason: str


class Unsure(BaseModel):
    label: str


class UploadSummary(BaseModel):
    """What the scanner made of the file. ``upload_id`` is null for a known form."""

    upload_id: str | None
    form_id: str
    pages: int
    strategy: str | None
    fields_found: int
    fields_to_ask: int
    skipped: list[Skipped]
    unsure: list[Unsure]
    matched_pack: str | None
    warnings: list[str]


class Box(BaseModel):
    """PDF points, origin at the bottom-left of the page, y up."""

    x: float
    y: float
    w: float
    h: float


class ReviewField(BaseModel):
    id: str
    label: str
    page: int
    type: str | None
    ask: bool
    required: bool
    confidence: float
    skip_reason: str | None
    box: Box | None


class UploadReview(BaseModel):
    upload_id: str
    form_id: str
    pages: int
    page_sizes: list[PageSize]
    fields: list[ReviewField]


class FieldPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    ask: bool | None = None
    label: str | None = None
    type: str | None = None


class FieldsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fields: list[FieldPatch]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _error(status: int, code: str, message: str) -> JSONResponse:
    """The app's error body, with a code of our own (the global handler maps by status only)."""
    body = ErrorResponse(error=ApiError(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def _not_found() -> JSONResponse:
    return _error(404, "not_found", "This upload does not exist or has expired. Upload the form again.")


class RateGuard(limits.RateGuard):
    """The shared limiter (``app/api/limits.py``) with the upload limit as its default."""

    def __init__(self, per_minute: int = UPLOADS_PER_MINUTE, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(per_minute, clock)


_client_key = limits.client_key


def _guard(request: Request) -> RateGuard:
    guard = getattr(request.app.state, "upload_guard", None)
    if guard is None:
        guard = request.app.state.upload_guard = RateGuard()
    return guard


def _registry(request: Request) -> PackRegistry:
    return request.app.state.packs


def _store(request: Request) -> EphemeralPacks:
    registry = _registry(request)
    if registry.ephemeral is None:
        registry.ephemeral = EphemeralPacks()
    return registry.ephemeral


def _scan(pdf: bytes) -> ingest.Proposal:
    """Scan and curate. Runs in a worker thread, under the time limit."""
    return autocurate.curate(ingest.propose(pdf))


def _asks(proposal: ingest.Proposal) -> int:
    """How many boxes this proposal would ask about."""
    return sum(1 for f in proposal.fields if f.ask)


def _read_drawn_pages(
    pdf: bytes, proposal: ingest.Proposal
) -> tuple[ingest.Proposal, bytes] | None:
    """A second scan for a form whose labels are drawn, not written.

    Such a page gives the scanner its cells but no words to name them with, so
    every box stays unnamed and nothing can be asked. Here the words are read
    off a picture of the page and laid under the page itself, which keeps the
    cells. Runs in a worker thread, under its own time limit.

    Returns the new proposal and the copy it was read from, or ``None`` when
    there is nothing to read, when the reading fails, or when it found no more
    than the first scan did. The caller then keeps the proposal it already had.

    The copy goes into the pack, not only into the scan. The filler finds each
    box by looking for its label in the pack's own PDF, and the form as it
    arrived holds no such words. The copy keeps the page it came from on top,
    so the citizen still gets the form they brought.
    """
    answered = {f.page for f in proposal.fields if f.ask}
    pages = [n for n in rasterize.drawn_pages(pdf) if n not in answered]
    if not pages:
        return None
    try:
        enriched = rasterize.enrich(pdf, pages, deadline=time.monotonic() + OCR_BUDGET_S)
    except Exception as exc:  # a page that cannot be read must not lose the upload
        log.info("Drawn pages not read (%s).", type(exc).__name__)
        return None
    if enriched is pdf:
        return None
    try:
        better = autocurate.curate(ingest.propose(enriched))
    except Exception as exc:
        log.info("The enriched copy could not be scanned (%s).", type(exc).__name__)
        return None
    if _asks(better) <= _asks(proposal):
        return None
    better.warnings.insert(0, DRAWN_WARNING)
    return better, enriched


def _summary(upload: Upload) -> UploadSummary:
    proposal = upload.proposal
    asked = sum(1 for f in upload.pack.fieldmap.fields if not f.render.leave_blank)
    in_pack = {f.id for f in upload.pack.fieldmap.fields}
    warnings = list(proposal.warnings)
    lost = sum(1 for f in proposal.fields if f.ask and f.id not in in_pack)
    if lost:
        warnings.append(f"{lost} box(es) could not be placed and will stay empty.")
    return UploadSummary(
        upload_id=upload.upload_id,
        form_id=upload.form_id,
        pages=len(upload.pack.page_sizes),
        strategy=proposal.strategy,
        fields_found=len(proposal.fields),
        fields_to_ask=asked,
        skipped=[Skipped(label=f.label, reason=f.skip_reason) for f in proposal.fields if f.skip_reason],
        unsure=[Unsure(label=f.label) for f in proposal.fields if not f.ask and not f.skip_reason],
        matched_pack=None,
        warnings=warnings,
    )


def _boxes(upload: Upload) -> dict[str, tuple[float, float, float, float] | None]:
    """Where each proposed box is on the page, by the filler's own rule.

    The review screen draws these. They come from the same anchor index and
    the same ``_origin`` that place the printed value, so what the reviewer
    sees is where the ink goes. A box that cannot be resolved is ``None``:
    no outline is better than an outline in the wrong place.
    """
    if upload.boxes is not None:
        return upload.boxes
    try:
        import pdfplumber  # noqa: F401

        have_plumber = True
    except ImportError:
        have_plumber = False
    anchors = filler._anchor_index(upload.pdf) if have_plumber else {}
    out: dict[str, tuple[float, float, float, float] | None] = {}
    for f in upload.proposal.fields:
        out[f.id] = None
        if f.rect and len(f.rect) == 4:
            x0, x1 = sorted((f.rect[0], f.rect[2]))
            y0, y1 = sorted((f.rect[1], f.rect[3]))
            out[f.id] = (x0, y0, x1 - x0, y1 - y0)
            continue
        try:
            placement = _placement.validate_python(f.placement)
        except ValidationError:
            continue
        if isinstance(placement, (AcroFormPlacement, CheckboxGroupPlacement)):
            continue
        origin, issue = filler._origin(placement, f.id, f.page, anchors, have_plumber)
        if issue is not None or origin is None:
            continue
        if isinstance(placement, CombPlacement):
            size = (placement.cells * placement.cell_width, placement.height)
        elif isinstance(placement, LinePlacement):
            size = (placement.width, placement.height)
        elif isinstance(placement, RegionPlacement):
            size = (placement.w, placement.h)
        else:
            continue
        out[f.id] = (round(origin[0], 2), round(origin[1], 2), round(size[0], 2), round(size[1], 2))
    upload.boxes = out
    return out


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

ERRORS: dict[int | str, dict[str, Any]] = {
    code: {"model": ErrorResponse} for code in (404, 409, 413, 415, 422, 429, 503)
}


@router.post("", response_model=UploadSummary, responses=ERRORS)
def upload_form(
    request: Request,
    file: UploadFile = File(...),
    language: str | None = Form(default=None),  # Accepted for the client; the session sets the language.
) -> Any:
    """Take a form nobody mapped (a PDF, or a photo of the paper), and make it ready to fill by voice."""
    _ = language
    if seal.secret() is not None:
        return _error(
            503,
            "upload_needs_full_app",
            "Uploading a form works in the full app (Docker), not on this hosted copy.",
        )
    if not _guard(request).allow(_client_key(request)):
        return _error(429, "rate_limited", "Too many uploads. Wait a minute and try again.")

    # Read one byte past the limit: enough to know it is too large, never the whole file.
    data = file.file.read(MAX_BYTES + 1)
    # A photo of a paper form: read its words here (Tesseract, no key), then it is a PDF
    # like any other. With no reader installed the photo is refused below, as before.
    from_photo = False
    if len(data) <= MAX_BYTES and sniff(data) == "photo" and photo.available():
        reading = _workers.submit(photo.to_pdf, data)
        try:
            data = reading.result(timeout=PHOTO_TIMEOUT_S)
        except concurrent.futures.TimeoutError:
            reading.cancel()
            log.info("Upload refused: reading the photo passed %.0f s.", PHOTO_TIMEOUT_S)
            return _error(422, "photo_unreadable", _PHOTO_UNREADABLE)
        except Exception as exc:  # PhotoUnreadable, or anything the picture library raises
            log.info("Upload refused: the photo could not be read (%s, %d bytes).", type(exc).__name__, len(data))
            return _error(422, "photo_unreadable", _PHOTO_UNREADABLE)
        from_photo = True

    try:
        clean = sanitize(data)
    except UploadRefused as exc:
        return _error(_STATUS.get(exc.code, 422), exc.code, exc.message)

    # A form we reviewed by hand beats any automatic map of the same file.
    # A pack saved by Form Studio (plan N5) holds the cleaned bytes, so those count too.
    digests = {hashlib.sha256(data).hexdigest(), hashlib.sha256(clean.data).hexdigest()}
    for pack in _registry(request).packs.values():
        if pack.source.sha256 in digests:
            log.info("Upload matched a reviewed pack: %s.", pack.form_id)
            return UploadSummary(
                upload_id=None,
                form_id=pack.form_id,
                pages=pack.source.pages,
                strategy=None,
                fields_found=len(pack.fieldmap.fields),
                fields_to_ask=sum(1 for f in pack.fieldmap.fields if not f.render.leave_blank),
                skipped=[],
                unsure=[],
                matched_pack=pack.form_id,
                warnings=[],
            )

    future = _workers.submit(_scan, clean.data)
    try:
        proposal = future.result(timeout=PARSE_TIMEOUT_S)
    except concurrent.futures.TimeoutError:
        future.cancel()  # Stops it only if it has not started; a running scan ends on its own.
        log.info("Upload refused: the scan passed %.0f s (%d bytes).", PARSE_TIMEOUT_S, len(data))
        return _error(422, "too_complex", "This file is too complex to read. Try a simpler PDF.")
    except Exception as exc:  # A damaged page raises many error types.
        log.info("Upload refused: the scan failed (%s, %d bytes).", type(exc).__name__, len(data))
        return _error(422, "unreadable", "This PDF cannot be read.")

    # A form whose labels are drawn gives cells with no words against them. Read
    # the words off a picture of those pages, under a limit of their own, and keep
    # the result only when it asks about more than the first scan could.
    source = clean.data
    if not from_photo and _asks(proposal) == 0 and rasterize.available():
        reading = _workers.submit(_read_drawn_pages, clean.data, proposal)
        try:
            read = reading.result(timeout=OCR_BUDGET_S)
        except concurrent.futures.TimeoutError:
            reading.cancel()  # Stops it only if it has not started.
            log.info("The drawn pages passed %.0f s; the first scan stands.", OCR_BUDGET_S)
        except Exception as exc:
            log.info("The drawn pages could not be read (%s).", type(exc).__name__)
        else:
            if read is not None:
                proposal, source = read

    if from_photo and not proposal.fields:
        return _error(422, "photo_unreadable", _PHOTO_UNREADABLE)
    if not proposal.fields and proposal.has_text_layer is False:
        return _error(
            422,
            "scan_needs_vision",
            "This PDF is a scan with no text. Reading it needs a vision key; "
            "a PDF with text works without one.",
        )
    if from_photo:
        proposal.warnings.insert(0, PHOTO_WARNING)
    try:
        upload = _store(request).add(source, proposal)
    except PackBuildError:
        return _error(422, "photo_unreadable" if from_photo else "no_fields", _PHOTO_UNREADABLE if from_photo else "No box to fill was found on this form.")
    log.info(
        "Upload mapped: %d page(s), %d box(es) found, %d to ask.",
        clean.pages,
        len(proposal.fields),
        sum(1 for f in upload.pack.fieldmap.fields if not f.render.leave_blank),
    )
    return _summary(upload)


@router.get("/{upload_id}", response_model=UploadReview, responses=ERRORS)
def review(request: Request, upload_id: str) -> Any:
    """Every proposed box with its place on the page, for the review screen."""
    upload = _store(request).get(upload_id)
    if upload is None:
        return _not_found()
    boxes = _boxes(upload)
    fields = []
    for f in upload.proposal.fields:
        box = boxes.get(f.id)
        fields.append(
            ReviewField(
                id=f.id,
                label=f.label,
                page=f.page,
                type=f.type_guess,
                ask=f.ask,
                required=f.required_guess,
                confidence=f.confidence,
                skip_reason=f.skip_reason,
                box=Box(x=box[0], y=box[1], w=box[2], h=box[3]) if box else None,
            )
        )
    return UploadReview(
        upload_id=upload.upload_id,
        form_id=upload.form_id,
        pages=len(upload.pack.page_sizes),
        page_sizes=list(upload.pack.page_sizes),
        fields=fields,
    )


@router.patch("/{upload_id}/fields", response_model=UploadSummary, responses=ERRORS)
def patch_fields(request: Request, upload_id: str, body: FieldsPatch) -> Any:
    """Apply the reviewer's changes and rebuild the pack. All or nothing."""
    store = _store(request)
    upload = store.get(upload_id)
    if upload is None:
        return _not_found()
    proposal = upload.proposal.model_copy(deep=True)
    by_id = {f.id: f for f in proposal.fields}
    for change in body.fields:
        target = by_id.get(change.id)
        if target is None:
            return _error(422, "unknown_field", "This form has no such box.")
        if change.type is not None:
            if change.type not in _FREE_TYPES:
                return _error(422, "bad_type", "This type cannot be set here.")
            if target.type_guess is not None:  # A blank-by-design area has no type.
                target.type_guess, target.type_matched = change.type, True
                cells = target.placement.get("cells")
                size = target.render.get("size", 10.0)
                target.render = ingest._render_for(change.type, cells, size)
        if change.label is not None:
            label = " ".join(change.label.split())[:80]
            if not label:
                return _error(422, "bad_label", "A box needs a name.")
            target.label = label
        if change.ask is True:
            if target.skip_reason in LOCKED_REASONS:
                return _error(409, "locked_field", "This box always stays empty. It cannot be asked.")
            target.ask, target.skip_reason = True, None
        elif change.ask is False:
            target.ask = False
    try:
        updated = store.replace(upload_id, proposal)
    except PackBuildError:
        return _error(422, "no_fields", "At least one box must stay on.")
    if updated is None:
        return _not_found()
    return _summary(updated)


@router.delete("/{upload_id}", status_code=204, responses=ERRORS)
def delete_upload(request: Request, upload_id: str) -> Response:
    """Forget the upload now, before it expires on its own."""
    if not _store(request).delete(upload_id):
        return _not_found()
    return Response(status_code=204)
