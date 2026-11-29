"""Transliteration, language detection and the session language policy (B2.1-B2.4)."""

from __future__ import annotations

import pytest

from app.forms.models import FieldType, Language
from app.language.detect import detect
from app.language.session_language import decide_language
from app.language.translit import to_latin_caps


@pytest.mark.parametrize(
    "gujarati, latin",
    [
        ("રમેશભાઈ પટેલ", "RAMESHBHAI PATEL"),
        ("કાંતિભાઈ પટેલ", "KANTIBHAI PATEL"),
        ("કમલેશ", "KAMLESH"),
        ("હસમુખ", "HASMUKH"),
        ("ભરત", "BHARAT"),
        ("પ્રકાશ", "PRAKASH"),
        ("અરવિંદ", "ARVIND"),
        ("ધવલ", "DHAVAL"),
        ("સંજય", "SANJAY"),
        ("જશવંત", "JASHVANT"),
        ("ભાવના", "BHAVNA"),
        ("હેતલ", "HETAL"),
        ("પરમાર", "PARMAR"),
        ("મકવાણા", "MAKVANA"),
        ("નરેન્દ્ર", "NARENDRA"),
        ("આદિત્ય", "ADITYA"),
        ("પાર્થ", "PARTH"),
        ("લક્ષ્મી", "LAKSHMI"),
        ("અંબાલાલ", "AMBALAL"),
        ("ફાલ્ગુની", "FALGUNI"),
        ("શાહ", "SHAH"),
        ("દેસાઈ", "DESAI"),
        ("ગીતાબેન", "GITABEN"),
        ("ચૌધરી", "CHAUDHARI"),
    ],
)
def test_gujarati_names(gujarati, latin):
    assert to_latin_caps(gujarati) == latin


@pytest.mark.parametrize(
    "hindi, latin",
    [("राजेश कुमार", "RAJESH KUMAR"), ("नरेन्द्र", "NARENDRA"), ("सिंह", "SINGH"), ("जाडेजा", "JADEJA")],
)
def test_hindi_names(hindi, latin):
    assert to_latin_caps(hindi) == latin


def test_latin_name_is_upper_cased_and_spaces_collapsed():
    assert to_latin_caps("  ramesh   patel ") == "RAMESH PATEL"


def test_detect_scripts():
    assert detect("મારે ખાતું ખોલવું છે").language is Language.GU
    assert detect("मुझे खाता खोलना है").language is Language.HI
    assert detect("I want to open an account").language is Language.EN
    assert detect("9876543210").language is None


def test_full_hindi_sentence_switches():
    assert decide_language(Language.GU, "मुझे हिंदी में बात करनी है") is Language.HI


def test_full_english_sentence_switches():
    assert decide_language(Language.GU, "I want to open an account") is Language.EN


@pytest.mark.parametrize("text", ["RAMESH PATEL", "ok", "9876543210", "हाँ", "मोबाइल नंबर"])
def test_short_answers_do_not_switch(text):
    assert decide_language(Language.GU, text) is Language.GU


def test_name_field_never_switches():
    assert decide_language(Language.GU, "Ramesh Kantilal Patel", field_type=FieldType.NAME) is Language.GU
    assert decide_language(Language.GU, "राजेश कुमार सिंह जी", field_type=FieldType.NAME) is Language.GU


def test_locked_and_yes_no_do_not_switch():
    sentence = "मुझे हिंदी में बात करनी है"
    assert decide_language(Language.GU, sentence, locked=True) is Language.GU
    assert decide_language(Language.GU, sentence, expecting_yes_no=True) is Language.GU
