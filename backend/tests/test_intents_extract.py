"""Yes/no, global intents, extraction by field type, masking (B3.2-B3.6)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.confirm import confirmation_text, mask_text
from app.agent.extract import extract
from app.agent.intents import IntentKind, detect_intent
from app.agent.yesno import YesNo, read_yes_no
from app.forms.models import FieldDef, Language
from app.forms.pack import PACKS_DIR, load_pack

TODAY = dt.date(2026, 11, 29)
MOCK = load_pack(PACKS_DIR / "mock_demo_form")
F = {f.id: f for f in MOCK.fieldmap.fields}
FIELDS = [F[i] for i in ("full_name", "dob", "gender", "mobile")]


@pytest.mark.parametrize("text", ["હા", "હાં", "हाँ", "हां जी", "yes", "OK", "બરાબર", "हाँ, फ़ॉर्म बनाओ"])
def test_yes(text):
    assert read_yes_no(text) is YesNo.YES


@pytest.mark.parametrize("text", ["ના", "नहीं", "no", "ખોટું", "गलत"])
def test_no(text):
    assert read_yes_no(text) is YesNo.NO


@pytest.mark.parametrize("text", ["ठीक नहीं", "કદાચ", "9876543210"])
def test_unclear(text):
    assert read_yes_no(text) is YesNo.UNCLEAR


# --- intents -------------------------------------------------------------------


@pytest.mark.parametrize(
    "text, lang",
    [
        ("हिंदी में बोलो", Language.HI),
        ("હિન્દીમાં બોલો", Language.HI),
        ("ગુજરાતીમાં વાત કરો", Language.GU),
        ("speak in English", Language.EN),
        ("English mein bolo", Language.EN),
    ],
)
def test_language_change(text, lang):
    intent = detect_intent(text, FIELDS)
    assert intent.kind is IntentKind.LANGUAGE_CHANGE and intent.language is lang


def test_language_name_alone_is_not_a_request():
    assert detect_intent("hindi", FIELDS).kind is IntentKind.NONE


def test_correction_names_the_field():
    intent = detect_intent("ના, મોબાઇલ નંબર ખોટો છે", FIELDS)
    assert intent.kind is IntentKind.CORRECTION and intent.field_id == "mobile"
    assert detect_intent("जन्म तिथि गलत है", FIELDS).field_id == "dob"
    assert detect_intent("change the mobile number", FIELDS).field_id == "mobile"


def test_plain_no_is_not_a_correction():
    assert detect_intent("ના", FIELDS).kind is IntentKind.NONE


def test_an_answer_that_names_its_field_is_not_a_correction():
    assert detect_intent("મોબાઇલ નંબર 9876543210", FIELDS).kind is IntentKind.NONE


@pytest.mark.parametrize(
    "text, kind",
    [
        ("ફરી બોલો", IntentKind.REPEAT),
        ("फिर से", IntentKind.REPEAT),
        ("repeat", IntentKind.REPEAT),
        ("મદદ", IntentKind.HELP),
        ("समझ नहीं आया", IntentKind.HELP),
        ("બંધ કરો", IntentKind.STOP),
        ("रुको", IntentKind.STOP),
    ],
)
def test_other_intents(text, kind):
    assert detect_intent(text, FIELDS).kind is kind


# --- extraction --------------------------------------------------------------


def test_name_in_gujarati_with_a_sentence_around_it():
    ex = extract(F["full_name"], "મારું નામ રમેશભાઈ પટેલ છે", today=TODAY)
    assert ex.ok and ex.value == "RAMESHBHAI PATEL" and ex.original == "રમેશભાઈ પટેલ"


def test_name_too_long_for_the_comb():
    ex = extract(F["full_name"], "Rameshbhai Kantilal Bhagwandas Patel", today=TODAY)
    assert ex.error == "name_too_long"


def test_name_with_digits_is_invalid():
    assert extract(F["full_name"], "Ramesh 123", today=TODAY).error == "name_invalid"


def test_date_fills_with_no_model_call():
    assert extract(F["dob"], "૧૭/૦૪/૧૯૯૧", today=TODAY).value == "1991-04-17"
    assert extract(F["dob"], "17/04/2030", today=TODAY).error == "date_future"


def test_enum_mobile_amount_and_pan():
    assert extract(F["gender"], "સ્ત્રી", today=TODAY).value == "F"
    assert extract(F["mobile"], "+91 98765 43210", today=TODAY).value == "9876543210"
    assert extract(F["mobile"], "12345", today=TODAY).error == "mobile_length"
    assert extract(F["amount"], "દોઢ લાખ", today=TODAY).value == 150000
    assert extract(F["pan"], "abcpe 1234 f", today=TODAY).value == "ABC" + "PE1234F"


def test_unknown_enum_answer():
    assert extract(F["gender"], "ખબર નહીં", today=TODAY).error == "enum_no_match"


# --- confirmation and masking ------------------------------------------------


def test_digit_by_digit_confirmation():
    text = confirmation_text(F["mobile"], "9876543210", Language.GU)
    assert "૯ ૮ ૭ ૬ ૫ ૪ ૩ ૨ ૧ ૦" in text


def test_aadhaar_field_masks_in_confirmation_of_other_views():
    aadhaar = FieldDef.model_validate({
        "id": "aadhaar", "page": 1, "type": "aadhaar", "label": {"en": "Aadhaar"},
        "placement": {"type": "comb", "x": 1, "y": 1, "cells": 12, "cell_width": 10, "height": 10},
        "render": {}, "verified": False,
    })
    from app.agent.confirm import display_value

    assert display_value(aadhaar, "1234" "5678" "9012", Language.EN) == "XXXXXXXX9012"


def test_mask_text_hides_aadhaar_and_pan_in_transcripts():
    masked = mask_text("my aadhaar is 1234 5678 9012 and pan ABCDE1234F")
    assert "5678" not in masked and "XXXXXXXX9012" in masked
    assert "ABCDE" not in masked
