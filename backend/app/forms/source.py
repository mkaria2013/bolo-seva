"""Choose the PDF for a form: the live official file or the bundled copy.

Each form pack ships a reviewed PDF, its source URL and its SHA-256.
When live fetch is on, this module tries the official URL first.
The bundled copy is always the fallback. A live failure is normal.
This module never raises on a fetch problem.

The live file is used only if its hash equals the expected hash.
A different hash means the bank changed the form. The bundled copy
stays in use, and the result carries a drift note for review.
The downloaded bytes are untrusted. We check the magic bytes and the
hash. We never parse or run them.
"""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.request import Request, urlopen

from app.forms.pack import FormPack

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT_MS = 2000
DEFAULT_MAX_BYTES = 20 * 1024 * 1024
DEFAULT_TTL_S = 600
PDF_MAGIC = b"%PDF"
_CHUNK = 1 << 16

DRIFT_NOTE = (
    "The official PDF changed since the pack was reviewed. "
    "The bundled copy stays in use. The field map needs review."
)


class FetchError(Exception):
    """A live fetch failed. The caller falls back to the bundled copy."""


@dataclass(frozen=True)
class PdfSource:
    path: Path
    origin: Literal["bundled", "live"]
    sha256: str
    matches_expected: bool
    note: str | None = None


_lock = threading.Lock()
_cache: dict[str, tuple[float, PdfSource]] = {}
_tmp_dir: Path | None = None


def clear_cache() -> None:
    """Forget all cached results. Tests call this."""
    with _lock:
        _cache.clear()


def _env_int(name: str, default: int, minimum: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= minimum else default


def _fetch(url: str, timeout_s: float, max_bytes: int) -> bytes:
    """Download the URL. Raise FetchError on any problem.

    The timeout is a total budget for connect and read.
    Tests replace this function, so no test needs a network.
    """
    if not url.lower().startswith(("http://", "https://")):
        raise FetchError("the URL scheme is not http or https")
    deadline = time.monotonic() + timeout_s
    request = Request(url, headers={"User-Agent": "form-guide/1.0"})
    chunks: list[bytes] = []
    size = 0
    try:
        with urlopen(request, timeout=timeout_s) as response:  # noqa: S310
            while True:
                if time.monotonic() > deadline:
                    raise FetchError("the time budget ran out")
                chunk = response.read(_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise FetchError("the response is too large")
                chunks.append(chunk)
    except FetchError:
        raise
    except Exception as exc:  # URLError, timeout, ssl, http errors
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    return b"".join(chunks)


def _bundled(pack: FormPack, matches: bool = True, note: str | None = None) -> PdfSource:
    return PdfSource(
        path=pack.pdf_path,
        origin="bundled",
        sha256=pack.source.sha256,
        matches_expected=matches,
        note=note,
    )


def _write_temp(form_id: str, data: bytes) -> Path:
    global _tmp_dir
    if _tmp_dir is None or not _tmp_dir.is_dir():
        _tmp_dir = Path(tempfile.mkdtemp(prefix="form_live_"))
    target = _tmp_dir / f"{form_id}.pdf"
    target.write_bytes(data)
    return target


def _live(pack: FormPack, timeout_s: float, max_bytes: int) -> PdfSource:
    url = str(pack.source.pdf_url) if pack.source.pdf_url else ""
    if not url:
        return _bundled(pack)
    try:
        data = _fetch(url, timeout_s, max_bytes)
        if not data.startswith(PDF_MAGIC):
            raise FetchError("the bytes are not a PDF")
        digest = hashlib.sha256(data).hexdigest()
        if digest != pack.source.sha256:
            log.info("Form %s: the official PDF hash changed (%s).", pack.form_id, digest)
            return _bundled(pack, matches=False, note=DRIFT_NOTE)
        path = _write_temp(pack.form_id, data)
    except (FetchError, OSError) as exc:
        log.info("Form %s: live fetch failed, using the bundled copy (%s).", pack.form_id, exc)
        return _bundled(pack)
    return PdfSource(path=path, origin="live", sha256=digest, matches_expected=True)


def resolve_pdf(pack: FormPack, settings: Any) -> PdfSource:
    """Return the PDF to serve for a pack. Never raise on a fetch problem."""
    # An uploaded form has no official URL: the bytes the user gave are the form.
    if not getattr(settings, "form_live_fetch", False) or pack.pdf_bytes is not None:
        return _bundled(pack)

    ttl = _env_int("FORM_FETCH_CACHE_TTL_S", DEFAULT_TTL_S, 0)
    max_bytes = _env_int("FORM_FETCH_MAX_BYTES", DEFAULT_MAX_BYTES, 1)
    timeout_ms = int(getattr(settings, "form_fetch_timeout_ms", DEFAULT_TIMEOUT_MS))
    now = time.monotonic()

    with _lock:
        hit = _cache.get(pack.form_id)
        if hit and hit[0] > now and hit[1].path.is_file():
            return hit[1]

    result = _live(pack, max(timeout_ms, 1) / 1000.0, max_bytes)
    with _lock:
        _cache[pack.form_id] = (time.monotonic() + ttl, result)
    return result
