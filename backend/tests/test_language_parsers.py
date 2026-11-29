"""Digits, amounts, spoken digit strings, dates and enums (B1.3-B1.6)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.forms.models import LocalizedText
from app.language.dates import format_date_spoken, parse_date
from app.language.digits import localize_digits, to_ascii_digits
from app.language.enum_match import match_enum, synonyms_for
from app.language.mobile import collect_digits, parse_mobile
from app.language.numbers import format_inr, parse_amount

TODAY = dt.date(2026, 11, 29)


# --- B1.3 digits -----------------------------------------------------------


def test_gujarati_and_devanagari_digits():
    assert to_ascii_digits("૧૫૦૦૦૦") == "150000"
    assert to_ascii_digits("१५००००") == "150000"
    assert to_ascii_digits("PIN ૩૮૦૦૧૫") == "PIN 380015"


def test_localize_digits():
    assert localize_digits("2016", "gu-IN") == "૨૦૧૬"
    assert localize_digits("2016", "hi-IN") == "२०१६"
    assert localize_digits("2016", "en-IN") == "2016"


# --- B1.4 amounts ----------------------------------------------------------


@pytest.mark.parametrize(
    "text, value",
    [
        ("દોઢ લાખ", 150_000),
        ("ढाई लाख", 250_000),
        ("डेढ़ लाख", 150_000),
        ("સાડા ત્રણ હજાર", 3_500),
        ("સવા લાખ", 125_000),
        ("પોણા બે લાખ", 175_000),
        ("પચીસ હજાર", 25_000),
        ("બે હજાર પાંચસો", 2_500),
        ("1,50,000", 150_000),
        ("૧૫૦૦૦૦", 150_000),
        ("₹5000", 5_000),
        ("5લાખ", 500_000),
        ("1.5 lakh", 150_000),
        ("one lakh fifty thousand", 150_000),
        ("twenty five thousand", 25_000),
        ("આવક દોઢ લાખ છે", 150_000),
        ("दस हज़ार रुपये", 10_000),
        ("ઓગણીસો એકાણું", 1_991),
        ("उन्नीस सौ इक्यानवे", 1_991),
    ],
)
def test_parse_amount(text, value):
    assert parse_amount(text) == value


@pytest.mark.parametrize("text", ["hello", "બે ત્રણ", "સાડા લાખ", ""])
def test_parse_amount_refuses_nonsense_and_ambiguity(text):
    assert parse_amount(text) is None


def test_format_inr():
    assert format_inr(150000) == "1,50,000"
    assert format_inr(999) == "999"
    assert format_inr(12345678) == "1,23,45,678"


# --- B1.5 spoken digit strings ---------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "9876543210",
        "+91 98765 43210",
        "098765-43210",
        "૯૮૭૬૫ ૪૩૨૧૦",
        "nine eight seven six five four three two one zero",
        "નવ આઠ સાત છ પાંચ ચાર ત્રણ બે એક શૂન્ય",
        "नौ आठ सात छह पांच चार तीन दो एक शून्य",
        "અઠ્ઠાણું છોતેર ચોપન બત્રીસ દસ",
        "ninety eight seventy six fifty four thirty two ten",
    ],
)
def test_parse_mobile(text):
    assert parse_mobile(text) == "9876543210"


def test_double_and_triple():
    assert collect_digits("double nine triple eight") == "99888"
    assert collect_digits("ડબલ નવ") == "99"


def test_parse_mobile_wrong_length_is_none():
    assert parse_mobile("98765") is None


# --- dates -------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "17/04/1991",
        "17-4-91",
        "17.04.1991",
        "17041991",
        "1991-04-17",
        "૧૭/૦૪/૧૯૯૧",
        "17 એપ્રિલ 1991",
        "१७ अप्रैल १९९१",
        "April 17, 1991",
        "17 apr 1991",
        "સત્તર એપ્રિલ ઓગણીસો એકાણું",
    ],
)
def test_parse_date(text):
    assert parse_date(text, TODAY) == (dt.date(1991, 4, 17), None)


def test_two_digit_year_pivot():
    assert parse_date("01/06/16", TODAY)[0] == dt.date(2016, 6, 1)
    assert parse_date("01/06/45", TODAY)[0] == dt.date(1945, 6, 1)


def test_parse_date_errors():
    assert parse_date("30/02/1990", TODAY) == (None, "date_invalid")
    assert parse_date("hello", TODAY) == (None, "date_format")


def test_format_date_spoken():
    assert format_date_spoken("1991-04-17", "gu-IN") == "૧૭ એપ્રિલ ૧૯૯૧"
    assert format_date_spoken("1991-04-17", "en-IN") == "17 April 1991"


# --- B1.6 enums --------------------------------------------------------------

GENDER = {
    "M": LocalizedText(en="Male", gu="પુરુષ", hi="पुरुष"),
    "F": LocalizedText(en="Female", gu="સ્ત્રી", hi="महिला"),
    "T": LocalizedText(en="Third Gender", gu="તૃતીય લિંગ", hi="तृतीय लिंग"),
}
OCCUPATION = {
    "farmer": LocalizedText(en="Farmer"),
    "salaried": LocalizedText(en="Salaried"),
    "student": LocalizedText(en="Student"),
}


@pytest.mark.parametrize(
    "text, code",
    [("પુરુષ", "M"), ("महिला", "F"), ("male", "M"), ("Female", "F"), ("third gender", "T"), ("હું સ્ત્રી છું", "F")],
)
def test_match_gender(text, code):
    assert match_enum(text, GENDER, synonyms_for("gender", list(GENDER))) == code


@pytest.mark.parametrize("text", ["ખેડૂત", "किसान", "હું ખેડૂત છું", "farmer", "farmr"])
def test_match_farmer(text):
    assert match_enum(text, OCCUPATION, synonyms_for("occupation", list(OCCUPATION))) == "farmer"


def test_no_match_and_no_guess():
    assert match_enum("ડૉક્ટર", OCCUPATION, synonyms_for("occupation", list(OCCUPATION))) is None
    # Two options named in one answer: do not guess.
    assert match_enum("male or female", GENDER) is None
