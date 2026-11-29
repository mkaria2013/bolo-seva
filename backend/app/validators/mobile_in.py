"""Indian mobile number: 10 digits, the first digit 6-9.

The spoken-form parser (``app/language/mobile.py``) removes +91 and a leading 0.
This validator checks only the final 10 digits.
"""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")


def validate_mobile(raw: str) -> ValidationResult:
    value = re.sub(r"[\s\-]", "", raw)
    if not value.isdigit():
        return ValidationResult.bad("mobile_format")
    if len(value) != 10:
        return ValidationResult.bad("mobile_length")
    if not MOBILE_RE.match(value):
        return ValidationResult.bad("mobile_format")
    return ValidationResult.good(value)
