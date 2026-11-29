"""Result models for the document OCR step (tasks A6.4 and A6.5).

The reader returns PROPOSED values. The agent confirms each one aloud.
Nothing here writes to a session.
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.forms.models import Contract

DocType = Literal["aadhaar", "pan", "unknown"]

# The only field names a reader may return. They match the form field ids.
KNOWN_FIELDS = ("full_name", "father_name", "dob", "gender", "aadhaar", "pan", "address")


class ExtractedField(Contract):
    """One proposed value. Confidence runs from 0.0 to 1.0."""

    value: str
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractionResult(Contract):
    """What a provider returns. It holds the raw values."""

    doc_type: DocType
    readable: bool
    fields: dict[str, ExtractedField] = Field(default_factory=dict)
    issues: list[str] = Field(default_factory=list)


class DocumentResponse(Contract):
    """The API body. Aadhaar and PAN values are masked."""

    doc_type: DocType
    readable: bool
    fields: dict[str, ExtractedField]
    issues: list[str]
    # The provider that read the image: "openai" or "fixture".
    provider: str
    # True when no key was used. The values may be sample data.
    keyless: bool
    # Why an earlier provider in the chain did not run. None if none skipped.
    fallback_reason: str | None = None
    # Always False. The endpoint never writes a proposed value to the session.
    stored: Literal[False] = False
