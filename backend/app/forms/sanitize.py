"""Check and clean an uploaded form before anything parses it.

An upload is untrusted bytes from a stranger. This module is the gate:

1. The magic bytes decide what the file is. The file name and the declared
   content type are never trusted.
2. Size and page limits stop a file that would take the server down.
3. The PDF is re-written with pypdf, without anything that runs or hides:
   JavaScript, open actions, additional actions, embedded files and XFA.

Everything after this gate (the scanner, the filler, the browser preview)
sees only the cleaned bytes.

Photos are refused here with their own code. The upload endpoint turns a photo
into a PDF first when it can (``app.forms.photo``), so a photo reaches this
function only on a machine with no reader installed.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from typing import Any

log = logging.getLogger(__name__)

MAX_BYTES = 15 * 1024 * 1024
MAX_PAGES = 30

_PDF_MAGIC = b"%PDF-"
_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
# ISO base media "ftyp" brands that HEIC and HEIF photos carry at byte 4.
_HEIF_BRANDS = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1")

# Keys that start an action. On the catalog, a page, an annotation or a field.
_ACTION_KEYS = ("/OpenAction", "/AA", "/A", "/JS", "/JavaScript")


class UploadRefused(Exception):
    """The file cannot be used. ``code`` is stable; ``message`` is for the user."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CleanPdf:
    data: bytes
    pages: int
    # How many dangerous entries were removed. A count only, for the log.
    removed: int


def sniff(data: bytes) -> str:
    """Return "pdf", "photo" or "unknown" from the first bytes alone."""
    head = data[:16]
    # A PDF may start with a few whitespace bytes or a byte order mark.
    if data[:1024].lstrip(b"\xef\xbb\xbf \t\r\n\x00").startswith(_PDF_MAGIC):
        return "pdf"
    if head.startswith(_JPEG_MAGIC) or head.startswith(_PNG_MAGIC):
        return "photo"
    if head[4:8] == b"ftyp" and head[8:12] in _HEIF_BRANDS:
        return "photo"
    return "unknown"


def _resolve(obj: Any) -> Any:
    return obj.get_object() if hasattr(obj, "get_object") else obj


def _drop(node: Any, keys: tuple[str, ...]) -> int:
    """Delete these keys from a dictionary object. Return how many were there."""
    removed = 0
    if not hasattr(node, "keys"):
        return 0
    for key in keys:
        if key in node:
            del node[key]
            removed += 1
    return removed


def _clean_fields(fields: Any, depth: int = 0) -> int:
    """Remove the actions of every form field, through the whole field tree."""
    removed = 0
    if depth > 20:  # A field tree this deep is not a form; stop following it.
        return 0
    for ref in _resolve(fields) or []:
        node = _resolve(ref)
        removed += _drop(node, ("/AA", "/A"))
        if hasattr(node, "keys") and "/Kids" in node:
            removed += _clean_fields(node["/Kids"], depth + 1)
    return removed


def _strip(writer: Any) -> int:
    """Remove everything that runs or hides. Return the number of entries removed."""
    root = writer._root_object
    removed = _drop(root, ("/OpenAction", "/AA", "/JavaScript"))

    names = _resolve(root.get("/Names"))
    removed += _drop(names, ("/JavaScript", "/EmbeddedFiles"))

    acro = _resolve(root.get("/AcroForm"))
    if acro is not None:
        removed += _drop(acro, ("/XFA",))
        if hasattr(acro, "keys") and "/Fields" in acro:
            removed += _clean_fields(acro["/Fields"])

    for page in writer.pages:
        removed += _drop(page, ("/AA",))
        annots = _resolve(page.get("/Annots"))
        if not annots:
            continue
        kept = []
        for ref in annots:
            annot = _resolve(ref)
            subtype = annot.get("/Subtype") if hasattr(annot, "get") else None
            if subtype in ("/FileAttachment", "/RichMedia", "/Movie", "/Sound", "/Screen", "/3D"):
                removed += 1  # An attachment or media annotation carries a payload.
                continue
            removed += _drop(annot, ("/A", "/AA"))
            kept.append(ref)
        if len(kept) != len(annots):
            from pypdf.generic import ArrayObject, NameObject

            page[NameObject("/Annots")] = ArrayObject(kept)
    return removed


def sanitize(data: bytes) -> CleanPdf:
    """Return the cleaned PDF, or raise ``UploadRefused``.

    Never log the bytes or anything read from them: a half-filled form
    carries a person's details.
    """
    if len(data) > MAX_BYTES:
        raise UploadRefused("too_large", f"The file is larger than {MAX_BYTES // (1024 * 1024)} MB.")
    kind = sniff(data)
    if kind == "photo":
        raise UploadRefused(
            "photo_needs_vision",
            "A photo of a form cannot be read yet. Upload the form as a PDF with text.",
        )
    if kind != "pdf":
        raise UploadRefused("not_a_pdf", "This file is not a PDF.")

    from pypdf import PdfReader, PdfWriter

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            # Many forms carry an owner password only (no printing limits for
            # reading). An empty user password opens those; anything else needs
            # the user's own password, which we never ask for.
            try:
                opened = bool(reader.decrypt(""))
            except Exception:
                opened = False
            if not opened:
                raise UploadRefused(
                    "encrypted", "This PDF has a password. Remove the password and upload again."
                )
        pages = len(reader.pages)
    except UploadRefused:
        raise
    except Exception as exc:  # pypdf raises many types for a broken file
        log.info("Upload refused: unreadable PDF (%s, %d bytes).", type(exc).__name__, len(data))
        raise UploadRefused("unreadable", "This PDF cannot be read.") from exc

    if pages == 0:
        raise UploadRefused("unreadable", "This PDF has no pages.")
    if pages > MAX_PAGES:
        raise UploadRefused("too_many_pages", f"The form has more than {MAX_PAGES} pages.")

    try:
        writer = PdfWriter(clone_from=reader)
        removed = _strip(writer)
        first = io.BytesIO()
        writer.write(first)
        # The removed entries only lost their parent: the script text and the
        # attached file are still in those bytes, unreachable. A clone copies
        # only what the catalog still reaches, so a second pass drops them.
        first.seek(0)
        out = io.BytesIO()
        PdfWriter(clone_from=PdfReader(first)).write(out)
    except Exception as exc:
        log.info("Upload refused: cannot rewrite (%s, %d bytes).", type(exc).__name__, len(data))
        raise UploadRefused("unreadable", "This PDF cannot be read.") from exc

    log.info("Upload cleaned: %d page(s), %d bytes, %d entr(ies) removed.", pages, len(data), removed)
    return CleanPdf(data=out.getvalue(), pages=pages, removed=removed)
