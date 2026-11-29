"""Aadhaar: 12 digits, the first digit 2-9, and a valid Verhoeff check digit.

The full number goes only into the box on the form. Everywhere else, use
``mask_aadhaar``: the UI, the transcript, the logs and the audit trail.
"""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

# Verhoeff tables: multiplication (D5 dihedral group), permutation, inverse.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(number: str) -> bool:
    if not number.isdigit():
        return False
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> str:
    """The digit to append to ``number`` so that the result is Verhoeff-valid."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


def normalize_aadhaar(raw: str) -> str:
    return re.sub(r"[\s\-]", "", raw)


def validate_aadhaar(raw: str) -> ValidationResult:
    value = normalize_aadhaar(raw)
    if not value.isdigit() or len(value) != 12:
        return ValidationResult.bad("aadhaar_length")
    if value[0] in "01":
        return ValidationResult.bad("aadhaar_format")
    if not verhoeff_valid(value):
        return ValidationResult.bad("aadhaar_checksum")
    return ValidationResult.good(value)


def mask_aadhaar(value: str) -> str:
    """Keep the last 4 digits: ``"XXXXXXXX9012"`` (section 5.2)."""
    digits = normalize_aadhaar(value)
    return "X" * max(len(digits) - 4, 0) + digits[-4:]
