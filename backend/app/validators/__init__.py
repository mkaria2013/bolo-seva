"""Field validators. Validation is code, never a model's opinion.

Each validator takes a cleaned string and returns a ``ValidationResult`` with
the canonical value of section 5.2. Owner: the conversation engine.
"""

from __future__ import annotations

from app.validators.aadhaar import mask_aadhaar, validate_aadhaar, verhoeff_valid
from app.validators.age import age_on, is_minor
from app.validators.date import validate_date
from app.validators.ifsc import validate_ifsc
from app.validators.mobile_in import validate_mobile
from app.validators.pan import validate_pan
from app.validators.pincode import validate_pincode
from app.validators.result import ValidationResult

__all__ = [
    "ValidationResult",
    "age_on",
    "is_minor",
    "mask_aadhaar",
    "mask_pan",
    "validate_aadhaar",
    "validate_date",
    "validate_ifsc",
    "validate_mobile",
    "validate_pan",
    "validate_pincode",
    "verhoeff_valid",
]


def mask_pan(value: str) -> str:
    """``"ABCDE1234F"`` -> ``"XXXXXX234F"``. docs/design-rules.md: same policy as Aadhaar."""
    return "X" * max(len(value) - 4, 0) + value[-4:]
