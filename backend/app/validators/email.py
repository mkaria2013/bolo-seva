"""A plain check of an email address before a form is sent to it.

Not the full grammar of RFC 5322: the addresses people really have. A wrong
address sends someone's Aadhaar number to a stranger, so a doubtful one is
refused and asked again.
"""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

_EMAIL_RE = re.compile(r"^[a-z0-9][a-z0-9._%+\-]{0,63}@(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


def validate_email(raw: str) -> ValidationResult:
    value = raw.strip().lower()
    if not value or len(value) > 254:
        return ValidationResult.bad("email_format")
    if ".." in value or not _EMAIL_RE.match(value):
        return ValidationResult.bad("email_format")
    return ValidationResult.good(value)


def mask_email(value: str) -> str:
    """``"ramesh.patel@gmail.com"`` -> ``"r***@gmail.com"``: enough to recognise, not to reuse."""
    name, _, domain = value.partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"
