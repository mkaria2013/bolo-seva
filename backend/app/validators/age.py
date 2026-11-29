"""Age in whole years. ``today`` is a parameter, so tests do not depend on the date."""

from __future__ import annotations

import datetime as dt

ADULT_AGE = 18
MAX_AGE = 120


def age_on(dob: dt.date, today: dt.date) -> int:
    """Whole years. A 29 February birthday counts from 1 March in other years."""
    before_birthday = (today.month, today.day) < (dob.month, dob.day)
    return today.year - dob.year - int(before_birthday)


def is_minor(dob: dt.date, today: dt.date) -> bool:
    return age_on(dob, today) < ADULT_AGE
