"""IFSC: 4 letters (the bank), the digit 0, then 6 letters or digits (the branch)."""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

IFSC_RE = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")


def validate_ifsc(raw: str) -> ValidationResult:
    value = re.sub(r"[\s\-]", "", raw).upper()
    if len(value) != 11:
        return ValidationResult.bad("ifsc_length")
    if not IFSC_RE.match(value):
        return ValidationResult.bad("ifsc_format")
    return ValidationResult.good(value)
