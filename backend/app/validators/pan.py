"""PAN: 5 letters, 4 digits, 1 letter. The 4th letter is the holder type.

For a person, the 5th letter is the first letter of the surname. A mismatch is
a warning, not an error: the surname on the form can differ from the PAN card.
"""

from __future__ import annotations

import re

from app.validators.result import ValidationResult

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")

HOLDER_TYPES = {
    "P": "person",
    "C": "company",
    "H": "hindu_undivided_family",
    "F": "firm",
    "A": "association_of_persons",
    "T": "trust",
    "B": "body_of_individuals",
    "L": "local_authority",
    "J": "artificial_juridical_person",
    "G": "government",
}


def normalize_pan(raw: str) -> str:
    return re.sub(r"[\s\-.]", "", raw).upper()


def validate_pan(raw: str, surname: str | None = None) -> ValidationResult:
    value = normalize_pan(raw)
    if not PAN_RE.match(value):
        return ValidationResult.bad("pan_format")
    if value[3] not in HOLDER_TYPES:
        return ValidationResult.bad("pan_holder_type")
    warning = None
    if surname and value[3] == "P":
        initial = surname.strip()[:1].upper()
        if initial.isascii() and initial.isalpha() and value[4] != initial:
            warning = "pan_surname_mismatch"
    return ValidationResult.good(value, warning)
