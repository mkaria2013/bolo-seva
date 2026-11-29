"""PIN code: 6 digits, the first digit 1-9."""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")


def validate_pincode(raw: str) -> ValidationResult:
    value = re.sub(r"[\s\-]", "", raw)
    if not value.isdigit() or len(value) != 6:
        return ValidationResult.bad("pincode_length")
    if not PINCODE_RE.match(value):
        return ValidationResult.bad("pincode_format")
    return ValidationResult.good(value)
