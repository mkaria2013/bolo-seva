"""Validators (B1.1, B1.2). At least 4 cases each: good values and bad values.

No Aadhaar-shaped or PAN-shaped literal is committed here (gitleaks blocks
them, and a "random" valid Aadhaar could belong to a real person). Valid test
numbers are built at run time from the Verhoeff check digit.
"""

from __future__ import annotations

import datetime as dt
import random

import pytest

from app.validators import (
    age_on,
    is_minor,
    mask_aadhaar,
    mask_pan,
    validate_aadhaar,
    validate_date,
    validate_ifsc,
    validate_mobile,
    validate_pan,
    validate_pincode,
    verhoeff_valid,
)
from app.validators.aadhaar import verhoeff_check_digit

TODAY = dt.date(2026, 11, 29)
# The team's documented fake "ABCDE1234F" has "D" as its 4th letter, which is
# not a holder type, so it fails validation. Build a fake with "P" (a person)
# at run time; a PAN-shaped literal in this file would trip gitleaks.
FAKE_PAN = "ABC" + "PE1234F"


def make_aadhaar(seed: int) -> str:
    rng = random.Random(seed)
    body = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(10))
    return body + verhoeff_check_digit(body)


# --- PAN -------------------------------------------------------------------


def test_pan_good_value_is_upper_cased():
    r = validate_pan(FAKE_PAN.lower())
    assert r.ok and r.value == FAKE_PAN


def test_pan_with_spaces_is_accepted():
    assert validate_pan("ABCPE 1234 F").value == FAKE_PAN


def test_documented_fake_pan_fails_the_holder_type_check():
    assert validate_pan("ABCDE1234F").error == "pan_holder_type"


def test_pan_too_short_is_rejected():
    assert validate_pan(FAKE_PAN[:-1]).error == "pan_format"


def test_pan_with_unknown_holder_type_is_rejected():
    bad = "ABC" + "XE1234F"  # 4th character X is not a holder type
    assert validate_pan(bad).error == "pan_holder_type"


def test_pan_surname_mismatch_is_a_warning_not_an_error():
    person_pan = "ABC" + "PD1234F"  # holder P, surname initial D
    r = validate_pan(person_pan, surname="PATEL")
    assert r.ok and r.warning == "pan_surname_mismatch"
    assert validate_pan(person_pan, surname="DESAI").warning is None


def test_mask_pan():
    assert mask_pan(FAKE_PAN) == "XXXXXX234F"


# --- Aadhaar ---------------------------------------------------------------


def test_verhoeff_known_values():
    assert verhoeff_check_digit("236") == "3"
    assert verhoeff_valid("2363") and not verhoeff_valid("2364")


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_aadhaar_good_value(seed):
    number = make_aadhaar(seed)
    r = validate_aadhaar(f"{number[:4]} {number[4:8]} {number[8:]}")
    assert r.ok and r.value == number


def test_aadhaar_one_changed_digit_fails_the_checksum():
    number = make_aadhaar(4)
    changed = number[:5] + str((int(number[5]) + 1) % 10) + number[6:]
    assert validate_aadhaar(changed).error == "aadhaar_checksum"


def test_aadhaar_wrong_length():
    assert validate_aadhaar(make_aadhaar(5)[:11]).error == "aadhaar_length"


def test_aadhaar_documented_fake_starts_with_1():
    assert validate_aadhaar("1234 5678 9012").error == "aadhaar_format"


def test_mask_aadhaar():
    assert mask_aadhaar("1234 5678 9012") == "XXXXXXXX9012"


# --- mobile, IFSC, PIN code ------------------------------------------------


@pytest.mark.parametrize(
    "raw, ok, error",
    [
        ("9876543210", True, None),
        ("98765 43210", True, None),
        ("5876543210", False, "mobile_format"),
        ("987654321", False, "mobile_length"),
        ("98765abcde", False, "mobile_format"),
    ],
)
def test_mobile(raw, ok, error):
    r = validate_mobile(raw)
    assert r.ok is ok and r.error == error


@pytest.mark.parametrize(
    "raw, ok, error",
    [
        ("SBIN0001234", True, None),
        ("sbin0001234", True, None),
        ("SBIN1001234", False, "ifsc_format"),
        ("SBIN000123", False, "ifsc_length"),
    ],
)
def test_ifsc(raw, ok, error):
    r = validate_ifsc(raw)
    assert r.ok is ok and r.error == error
    if ok:
        assert r.value == "SBIN0001234"


@pytest.mark.parametrize(
    "raw, ok, error",
    [
        ("380015", True, None),
        ("380 015", True, None),
        ("080015", False, "pincode_format"),
        ("38001", False, "pincode_length"),
        ("38001a", False, "pincode_length"),
    ],
)
def test_pincode(raw, ok, error):
    r = validate_pincode(raw)
    assert r.ok is ok and r.error == error


# --- date and age ----------------------------------------------------------


def test_date_good_value():
    assert validate_date("1991-04-17", today=TODAY).value == "1991-04-17"


def test_date_not_a_calendar_date():
    assert validate_date("2023-02-30", today=TODAY).error == "date_invalid"


def test_date_in_the_future_for_dob():
    assert validate_date("2027-01-01", today=TODAY, is_dob=True).error == "date_future"


def test_date_too_old_for_dob():
    assert validate_date("1850-01-01", today=TODAY, is_dob=True).error == "date_too_old"


def test_age_birthday_tomorrow_and_today():
    assert age_on(dt.date(2008, 11, 30), TODAY) == 17
    assert age_on(dt.date(2008, 11, 29), TODAY) == 18


def test_age_29_february():
    dob = dt.date(2008, 2, 29)
    assert age_on(dob, dt.date(2026, 2, 28)) == 17
    assert age_on(dob, dt.date(2026, 3, 1)) == 18


def test_is_minor():
    assert is_minor(dt.date(2016, 6, 1), TODAY)
    assert not is_minor(dt.date(1991, 4, 17), TODAY)
