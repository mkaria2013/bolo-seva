"""Document reader with a provider seam (tasks A6.4 and A6.5).

Providers, in the order of ``OCR_CHAIN`` (default ``openai,fixture``):

* ``openai``: a vision model. It runs only when ``OPENAI_API_KEY`` is set.
* ``fixture``: bundled SAMPLE data. It needs no key and makes no network call.

Privacy rules:

* The image file is deleted in a ``finally`` block, also after an error.
* A log line never holds an Aadhaar number, a PAN, a file name or image bytes.
* The response holds masked values only. See ``mask_result``.
"""

from __future__ import annotations

import base64
import contextlib
import json
import logging
import os
import re
import tempfile
from collections.abc import Iterator, Mapping
from pathlib import Path

from app.config import Settings
from app.ocr.models import (
    KNOWN_FIELDS,
    DocumentResponse,
    ExtractedField,
    ExtractionResult,
)
from app.validators import mask_aadhaar, mask_pan, verhoeff_valid

log = logging.getLogger(__name__)

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
FIXTURE_FILES: dict[str, str] = {"aadhaar": "sample_aadhaar.json", "pan": "sample_pan.json"}

# 4 MB: under the 4.5 MB request limit of serverless hosts (Vercel), the same everywhere.
MAX_IMAGE_BYTES = 4 * 1024 * 1024
ALLOWED_MIME = ("image/jpeg", "image/png", "image/webp")

# TODO: confirm against the provider docs. Use a vision-capable model.
DEFAULT_VISION_MODEL = "gpt-4o-mini"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
OPENAI_TIMEOUT_S = 25.0

FIXTURE_NOTICE = "Sample data. The app did not read your document."
NO_QUALITY_CHECK = "Image quality is not checked without a vision model."

VISION_PROMPT = (
    "You read an Indian identity document: Aadhaar or PAN. "
    "Return only one JSON object. "
    'Keys: "doc_type" ("aadhaar", "pan" or "unknown"), "readable" (true or false), '
    '"fields" (object), "issues" (list of short English sentences). '
    'Each entry in fields is {"value": string, "confidence": number 0 to 1}. '
    f"Allowed field names: {', '.join(KNOWN_FIELDS)}. "
    "Write dob as YYYY-MM-DD. Write aadhaar as 12 digits. Write pan in upper case. "
    "Set readable to false if the image is blurred, has glare, is cropped, or is not an "
    "identity document. Then explain the reason in issues. "
    "Leave out a field that you cannot read. Never guess a digit."
)

_SUFFIX = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


# ---------------------------------------------------------------------------
# Image checks
# ---------------------------------------------------------------------------


def sniff_image_mime(data: bytes) -> str | None:
    """Return the MIME type from the magic bytes, or None."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@contextlib.contextmanager
def temp_image(data: bytes, suffix: str = "") -> Iterator[Path]:
    """Write the image to a temp file. Delete the file on exit, also on error."""
    fd, name = tempfile.mkstemp(prefix="bs_doc_", suffix=suffix)
    path = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        yield path
    finally:
        with contextlib.suppress(OSError):
            path.unlink()


# ---------------------------------------------------------------------------
# Masking
# ---------------------------------------------------------------------------


def mask_field_value(name: str, value: str) -> str:
    """Mask an Aadhaar or PAN value. Other values pass through."""
    if name == "aadhaar":
        return mask_aadhaar(value)
    if name == "pan":
        return mask_pan(value)
    return value


def mask_result(result: ExtractionResult) -> dict[str, ExtractedField]:
    """Return the fields with Aadhaar and PAN masked. Use this for any output."""
    return {
        name: ExtractedField(value=mask_field_value(name, f.value), confidence=f.confidence)
        for name, f in result.fields.items()
    }


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


class ProviderUnavailable(Exception):
    """A provider cannot run now. The reader tries the next one."""


def _clean(raw: object) -> ExtractionResult:
    """Turn model output into a safe result. Drop unknown fields."""
    data = raw if isinstance(raw, dict) else {}
    doc_type = data.get("doc_type")
    if doc_type not in ("aadhaar", "pan"):
        doc_type = "unknown"
    fields: dict[str, ExtractedField] = {}
    raw_fields = data.get("fields")
    for name, item in (raw_fields if isinstance(raw_fields, dict) else {}).items():
        if name not in KNOWN_FIELDS or not isinstance(item, dict):
            continue
        value = str(item.get("value") or "").strip()
        if not value:
            continue
        if name == "aadhaar":
            value = re.sub(r"[\s\-]", "", value)
        if name == "pan":
            value = value.replace(" ", "").upper()
        try:
            confidence = min(max(float(item.get("confidence", 0.0)), 0.0), 1.0)
        except (TypeError, ValueError):
            confidence = 0.0
        fields[name] = ExtractedField(value=value, confidence=confidence)
    raw_issues = data.get("issues")
    issues = [i for i in (raw_issues if isinstance(raw_issues, list) else []) if isinstance(i, str)]
    readable = data.get("readable") is True
    if not readable and not issues:
        issues.append("The image is not readable. Ask for a new photo.")
    if not fields:
        readable = False
        if not issues:
            issues.append("No field was read. Ask for a new photo.")
    return ExtractionResult(doc_type=doc_type, readable=readable, fields=fields, issues=issues)


def _check_aadhaar(result: ExtractionResult) -> ExtractionResult:
    """Add an issue when the Aadhaar value fails the checksum. Never quote the value."""
    f = result.fields.get("aadhaar")
    if f is None:
        return result
    digits = f.value
    if not (digits.isdigit() and len(digits) == 12 and verhoeff_valid(digits)):
        result.issues.append("The Aadhaar number fails the checksum. Check it digit by digit.")
    return result


class FixtureProvider:
    """Return the bundled SAMPLE data. It needs no key."""

    name = "fixture"

    def extract(self, image: bytes, mime: str, doc_type_hint: str) -> ExtractionResult:
        key = doc_type_hint if doc_type_hint in FIXTURE_FILES else "aadhaar"
        raw = json.loads((FIXTURES_DIR / FIXTURE_FILES[key]).read_text(encoding="utf-8"))
        result = _clean(raw)
        result.issues = [FIXTURE_NOTICE, NO_QUALITY_CHECK, *result.issues]
        return _check_aadhaar(result)


class OpenAIVisionProvider:
    """Read the image with a vision model. It needs ``OPENAI_API_KEY``."""

    name = "openai"

    def __init__(self, api_key: str, model: str) -> None:
        self._api_key = api_key
        self._model = model

    def extract(self, image: bytes, mime: str, doc_type_hint: str) -> ExtractionResult:
        try:
            import httpx  # imported late, so the app starts without it
        except ImportError as exc:
            raise ProviderUnavailable("httpx_missing") from exc
        url = f"data:{mime};base64,{base64.b64encode(image).decode('ascii')}"
        body = {
            "model": self._model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": VISION_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"Expected document: {doc_type_hint}."},
                        {"type": "image_url", "image_url": {"url": url, "detail": "high"}},
                    ],
                },
            ],
        }
        try:
            response = httpx.post(
                OPENAI_URL,
                json=body,
                headers={"Authorization": f"Bearer {self._api_key}"},
                timeout=OPENAI_TIMEOUT_S,
            )
            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            # Keep the error class only. The message can echo the request.
            raise ProviderUnavailable(type(exc).__name__) from exc
        return _check_aadhaar(_clean(parsed))


# ---------------------------------------------------------------------------
# The reader
# ---------------------------------------------------------------------------


class DocumentReader:
    """Run the OCR chain. Return the first provider that works."""

    def __init__(self, settings: Settings, environ: Mapping[str, str] | None = None) -> None:
        self._settings = settings
        self._env = os.environ if environ is None else environ

    def _model(self) -> str:
        return self._env.get("OPENAI_VISION_MODEL", "").strip() or DEFAULT_VISION_MODEL

    def _provider(
        self, name: str
    ) -> tuple[FixtureProvider | OpenAIVisionProvider | None, str | None]:
        """Return the provider, or None and the reason it cannot run."""
        if name == "fixture":
            return FixtureProvider(), None
        if name == "openai":
            key = self._settings.openai_api_key
            if key is None:
                return None, "openai_key_not_set"
            return OpenAIVisionProvider(key.get_secret_value(), self._model()), None
        return None, "unknown_provider"

    def resolve(self) -> str:
        """Name the provider that runs first. Use it for status."""
        for name in self._settings.ocr_chain:
            provider, _ = self._provider(name)
            if provider is not None:
                return provider.name
        return "fixture"

    def read(self, image: bytes, mime: str, doc_type_hint: str = "aadhaar") -> DocumentResponse:
        """Extract fields. The image file is deleted before this method returns."""
        reason: str | None = None
        with temp_image(image, _SUFFIX.get(mime, "")) as path:
            data = path.read_bytes()
            for name in self._settings.ocr_chain:
                provider, skip = self._provider(name)
                if provider is None:
                    reason = reason or skip
                    continue
                try:
                    result = provider.extract(data, mime, doc_type_hint)
                except ProviderUnavailable as exc:
                    log.warning("OCR provider %s failed: %s", name, exc)
                    reason = reason or f"{name}_failed"
                    continue
                return self._response(result, provider.name, reason)
            result = FixtureProvider().extract(data, mime, doc_type_hint)
            return self._response(result, "fixture", reason)

    @staticmethod
    def _response(result: ExtractionResult, provider: str, reason: str | None) -> DocumentResponse:
        # Log counts and flags only. Never log a value.
        log.info(
            "OCR done: provider=%s doc_type=%s readable=%s fields=%d",
            provider,
            result.doc_type,
            result.readable,
            len(result.fields),
        )
        return DocumentResponse(
            doc_type=result.doc_type,
            readable=result.readable,
            fields=mask_result(result),
            issues=result.issues,
            provider=provider,
            keyless=provider == "fixture",
            fallback_reason=reason,
        )
