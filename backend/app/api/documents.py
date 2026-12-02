"""Document upload. Owner: Lane 7.

    POST /api/sessions/{id}/documents   multipart: file, doc_type_hint (optional)

The endpoint returns PROPOSED fields. It does not write them to the session.
The agent confirms each value aloud before the engine stores it.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import Field

from app.api.limits import limit
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.forms.models import ApiError, ErrorResponse
from app.ocr.document_reader import (
    ALLOWED_MIME,
    MAX_IMAGE_BYTES,
    DocumentReader,
    sniff_image_mime,
)
from app.forms.models import Contract
from app.ocr import aadhaar_qr
from app.ocr.models import DocumentResponse, ExtractedField

log = logging.getLogger(__name__)

router = APIRouter(prefix="/sessions", tags=["documents"])

# The multipart envelope adds a little to the file size.
_ENVELOPE_SLACK = 64 * 1024

RESPONSES = {
    404: {"model": ErrorResponse, "description": "No session has this id."},
    413: {"model": ErrorResponse, "description": "The image is larger than 4 MB."},
    415: {"model": ErrorResponse, "description": "The file is not a JPEG, PNG or WebP image."},
}


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ApiError(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def _too_large() -> JSONResponse:
    return _error(413, "payload_too_large", "The image is larger than 4 MB. Send a smaller photo.")


def _not_image(message: str = "The file is not a JPEG, PNG or WebP image.") -> JSONResponse:
    return _error(415, "unsupported_media_type", message)


def _engine(request: Request) -> ConversationEngine:
    return request.app.state.engine


@router.post(
    "/{session_id}/documents",
    response_model=DocumentResponse,
    responses=RESPONSES,
    # A photo goes to OCR, which is slow and may cost money.
    dependencies=[Depends(limit("documents", 12))],
)
async def upload_document(
    request: Request,
    session_id: str,
    file: Annotated[UploadFile, File(description="A JPEG, PNG or WebP photo, up to 4 MB.")],
    doc_type_hint: Annotated[str, Form()] = "aadhaar",
) -> DocumentResponse | JSONResponse:
    try:
        _engine(request).get(session_id)
    except SessionNotFound:
        return _error(404, "not_found", f"No session {session_id!r}.")

    if file.content_type not in ALLOWED_MIME:
        return _not_image("Send a JPEG, PNG or WebP image.")

    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_IMAGE_BYTES + _ENVELOPE_SLACK:
        return _too_large()

    data = await file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        return _too_large()
    mime = sniff_image_mime(data)
    if mime is None:
        return _not_image()

    reader = DocumentReader(request.app.state.settings)
    hint = doc_type_hint if doc_type_hint in ("aadhaar", "pan") else "aadhaar"
    # The reader deletes its temp file in a finally block.
    return await run_in_threadpool(reader.read, data, mime, hint)


# ---------------------------------------------------------------------------
# The Secure QR code on an Aadhaar card (plan F-6)
# ---------------------------------------------------------------------------

QR_NOT_CHECKED = (
    "The signature of this QR code was not checked: no UIDAI certificate is installed. "
    "Check these details against the card."
)
QR_FORGED = "The signature of this QR code does not match. Its details are not used."


class AadhaarQrRequest(Contract):
    """The text a QR scanner read. It is decoded in memory and then dropped."""

    qr_text: str = Field(min_length=1, max_length=aadhaar_qr.MAX_QR_DIGITS + 64)


class AadhaarQrResponse(DocumentResponse):
    """The document reader's body, plus the signature result.

    ``verified``: true = signed by the installed UIDAI certificate; false = the
    signature does not match (no value is returned); null = not checked.
    ``prefill``: field id of the session's form -> the answer to offer. The
    desk sends each one as a typed answer when the engine asks that box, so
    the customer hears it and says yes like any other answer.
    """

    verified: bool | None
    prefill: dict[str, str] = Field(default_factory=dict)


@router.post(
    "/{session_id}/documents/aadhaar-qr",
    response_model=AadhaarQrResponse,
    responses={404: RESPONSES[404], 422: {"model": ErrorResponse, "description": "Not a readable Aadhaar Secure QR."}},
    dependencies=[Depends(limit("aadhaar_qr", 12))],
)
def read_aadhaar_qr(request: Request, session_id: str, body: AadhaarQrRequest) -> AadhaarQrResponse | JSONResponse:
    try:
        session = _engine(request).get(session_id)
    except SessionNotFound:
        return _error(404, "not_found", f"No session {session_id!r}.")
    try:
        qr = aadhaar_qr.decode(body.qr_text)
    except aadhaar_qr.AadhaarQrError as exc:
        return _error(413 if exc.code == "too_large" else 422, exc.code, exc.message)

    settings = request.app.state.settings
    verified = aadhaar_qr.verify(qr, aadhaar_qr.load_certificate(settings.aadhaar_qr_cert_path))
    # The layout version and the result only. Never a value, never the payload.
    log.info("Aadhaar QR read: layout=%s verified=%s", qr.version or "2019", verified)
    if verified is False:
        return AadhaarQrResponse(
            doc_type="aadhaar", readable=False, fields={}, issues=[QR_FORGED],
            provider="aadhaar_qr", keyless=True, verified=False,
        )  # fmt: skip

    pack = request.app.state.packs.get(session.form_id) if session.form_id else None
    ids = None if pack is None else [f.id for f in pack.fieldmap.fields if not f.render.leave_blank]
    # The code is read exactly, so the reading is certain. Whether the card is
    # genuine is a different question: ``verified`` answers it, not the confidence.
    fields = {k: ExtractedField(value=v, confidence=1.0) for k, v in aadhaar_qr.document_fields(qr).items()}
    return AadhaarQrResponse(
        doc_type="aadhaar",
        readable=True,
        fields=fields,
        issues=[] if verified else [QR_NOT_CHECKED],
        provider="aadhaar_qr",
        keyless=True,
        verified=verified,
        prefill=aadhaar_qr.prefill_for(qr, ids),
    )
