"""Document upload (task A6.4). Owner: Lane 7.

    POST /api/sessions/{id}/documents   multipart: file, doc_type_hint (optional)

The endpoint returns PROPOSED fields. It does not write them to the session.
The agent confirms each value aloud before the engine stores it.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile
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
from app.ocr.models import DocumentResponse

router = APIRouter(prefix="/sessions", tags=["documents"])

# The multipart envelope adds a little to the file size.
_ENVELOPE_SLACK = 64 * 1024

RESPONSES = {
    404: {"model": ErrorResponse, "description": "No session has this id."},
    413: {"model": ErrorResponse, "description": "The image is larger than 5 MB."},
    415: {"model": ErrorResponse, "description": "The file is not a JPEG, PNG or WebP image."},
}


def _error(status: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ApiError(code=code, message=message))
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def _too_large() -> JSONResponse:
    return _error(413, "payload_too_large", "The image is larger than 5 MB. Send a smaller photo.")


def _not_image(message: str = "The file is not a JPEG, PNG or WebP image.") -> JSONResponse:
    return _error(415, "unsupported_media_type", message)


def _engine(request: Request) -> ConversationEngine:
    return request.app.state.engine


@router.post("/{session_id}/documents", response_model=DocumentResponse, responses=RESPONSES)
async def upload_document(
    request: Request,
    session_id: str,
    file: Annotated[UploadFile, File(description="A JPEG, PNG or WebP photo, up to 5 MB.")],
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
