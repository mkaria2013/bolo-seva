"""Dates. The canonical value is an ISO 8601 string, for example "1991-04-17".

The spoken-form parser is ``app/language/dates.py``. This validator checks a
real calendar date and, for a date of birth, a possible age.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today

from app.validators.age import MAX_AGE, age_on
from app.validators.result import ValidationResult


def validate_date(
    value: str | dt.date,
    *,
    today: dt.date | None = None,
    is_dob: bool = False,
    allow_future: bool = False,
) -> ValidationResult:
    today = today or india_today()
    if isinstance(value, dt.date):
        day = value
    else:
        try:
            day = dt.date.fromisoformat(value.strip())
        except ValueError:
            return ValidationResult.bad("date_invalid")
    if (is_dob or not allow_future) and day > today:
        return ValidationResult.bad("date_future")
    if is_dob and age_on(day, today) > MAX_AGE:
        return ValidationResult.bad("date_too_old")
    if day.year < 1900:
        return ValidationResult.bad("date_too_old")
    return ValidationResult.good(day.isoformat())
