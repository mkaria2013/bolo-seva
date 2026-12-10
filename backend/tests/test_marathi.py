"""Marathi (plan item N11): the fourth language, added on the Hindi pattern.

What this file pins:

* every sentence the agent says has a Marathi text, with the same slots;
* the parsers read Marathi answers: numbers, amounts ("दीड लाख"), dates, mobile
  numbers, yes and no, choices, names in a sentence, names in Latin capitals;
* the commands and the scam guard hear Marathi words;
* Hindi and Marathi share a script, and a conversation moves from one to the
  other only on clear evidence, in both directions;
* a whole conversation in Marathi never falls into English or Hindi, and ends
  in a PDF.

The tests marked ``xfail`` need a word table that lives in the conversation
engine (``app/agent/orchestrator.py`` and ``app/agent/handlers``), which this
change does not touch. Each reason names the table.
"""

from __future__ import annotations

import datetime as dt
import importlib
import io
import re
from typing import Any

import pytest
from pypdf import PdfReader

from app.agent.extract import clean_name_text, extract
from app.agent.intents import IntentKind, detect_intent, is_scam_signal, skip_intent
from app.agent.orchestrator import ConversationEngine
from app.agent.strings import S, loc, t
from app.agent.yesno import YesNo, read_yes_no
from app.config import ALL_LANGUAGES, Settings
from app.db.store import SessionStore
from app.forms import render, verify_qr
from app.forms.models import AgentState, FieldType, Language, LocalizedText
from app.forms.pack import PACKS_DIR, load_all, load_pack
from app.language import number_words
from app.language.address import normalize_address
from app.language.banks import match_bank
from app.language.codes import IFSC_FILLERS, PAN_FILLERS, read_code
from app.language.dates import format_date_spoken, parse_date
from app.language.detect import detect, marker_counts
from app.language.digits import localize_digits
from app.language.email_speech import parse_spoken_email
from app.language.mobile import collect_digits, parse_mobile
from app.language.normalize import fold
from app.language.numbers import parse_amount, word_value
from app.language.session_language import decide_language
from app.language.spelling import spell
from app.language.translit import to_latin_caps
from app.providers.router import ProviderRouter
from app.providers.tts.sarvam import DEFAULT_SPEAKERS

TODAY = dt.date(2026, 12, 2)
MR = Language.MR


@pytest.fixture(scope="module")
def mock():
    return load_pack(PACKS_DIR / "mock_demo_form")


@pytest.fixture(scope="module")
def bob():
    return load_pack(PACKS_DIR / "bob_aof_individual")


@pytest.fixture
def engine(mock_packs) -> ConversationEngine:
    """The specimen form only: the conversation starts at the consent question."""
    return ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)


@pytest.fixture
def all_engine() -> ConversationEngine:
    """Every bundled pack: the conversation goes through the bank and the service question."""
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def talk(engine: ConversationEngine, sid: str, *texts: str):
    reply = None
    for text in texts:
        reply = engine.run_turn(sid, text, None, "typed")
    return reply


# --- the contract ----------------------------------------------------------------------


def test_marathi_is_a_language_of_the_contract() -> None:
    assert Language("mr-IN") is MR
    assert "mr-IN" in ALL_LANGUAGES
    assert Settings.from_env({}).allowed_languages == ALL_LANGUAGES
    assert Settings.from_env({"ALLOWED_LANGUAGES": "mr-IN,gu-IN"}).allowed_languages == ("mr-IN", "gu-IN")
    # The default language of an installation does not change.
    assert Settings.from_env({}).primary_language == "gu-IN"


def test_a_text_without_marathi_reads_as_english() -> None:
    old = LocalizedText(en="Full Name", gu="પૂરું નામ", hi="पूरा नाम")
    assert old.mr is None
    assert loc(old, MR) == "Full Name"
    assert loc(LocalizedText(en="Full Name", mr="पूर्ण नाव"), MR) == "पूर्ण नाव"
    # The other languages read exactly what they read before.
    assert loc(old, Language.HI) == "पूरा नाम" and loc(old, Language.GU) == "પૂરું નામ"


def test_marathi_uses_the_devanagari_digits() -> None:
    assert localize_digits("9876543210", "mr-IN") == "९८७६५४३२१०"
    assert localize_digits("17/04/1991", "mr-IN") == localize_digits("17/04/1991", "hi-IN")
    assert t("requirements_no_skip", MR, required=4) == "या कामासाठी ४ रकाने भरायचे आहेत."


def _texts(pack) -> list[LocalizedText]:
    """Every text of a pack that a customer hears or reads."""
    found = [pack.source.title, pack.source.bank.name]
    for field in pack.fieldmap.fields:
        found.append(field.label)
        found.extend((field.options or {}).values())
    for service in pack.services.values():
        found.append(service.label)
        found.extend(getattr(service, "documents", None) or [])
    return found


@pytest.mark.parametrize("form_id", sorted(p.name for p in PACKS_DIR.iterdir() if (p / "fieldmap.json").exists()))
def test_every_pack_has_every_label_in_marathi(form_id: str) -> None:
    # A box without Marathi was asked half in English: "Their account number सांगा".
    pack = load_pack(PACKS_DIR / form_id)
    missing = [text.en for text in _texts(pack) if not text.mr]
    assert missing == []


def test_every_scheme_explanation_has_marathi() -> None:
    import json

    folder = PACKS_DIR.parent / "products" / "scheme_packs"
    for path in sorted(folder.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        texts = [data["name"], data["disclaimer"], *(fact["say"] for fact in data["facts"])]
        assert all(text.get("mr") for text in texts), path.name


# --- every sentence of the agent --------------------------------------------------------

_SLOT = re.compile(r"\{(\w+)\}")


def test_every_string_has_marathi_with_the_same_slots() -> None:
    for key, entry in S.items():
        assert set(entry) == {"gu", "hi", "mr", "en"}, key
        assert bool(entry["mr"]) == bool(entry["en"]), key  # "send_rule_none" is empty in every language
        assert sorted(_SLOT.findall(entry["mr"])) == sorted(_SLOT.findall(entry["en"])), key


def test_no_marathi_string_is_a_copy_of_another_language() -> None:
    for key, entry in S.items():
        if entry["mr"]:
            assert entry["mr"] not in (entry["en"], entry["hi"], entry["gu"]), key


def test_marathi_strings_are_marathi() -> None:
    """No Hindi-only word, no English sentence, and the digits in a sentence are Devanagari."""
    for key, entry in S.items():
        text = entry["mr"]
        assert marker_counts(text)[1] == 0, key
        assert not re.search(r"[઀-૿]", text), key  # no Gujarati letter
        # English only as a name or a code the customer knows: OTP, PIN, WhatsApp, an example address.
        plain = _SLOT.sub("", text)
        if key not in ("err_email",):
            assert not re.search(r"\b[a-z]{2,} [a-z]{2,}\b", plain), key


def test_names_and_codes_are_never_translated() -> None:
    everything = " ".join(entry["mr"] for entry in S.values())
    for wrong in ("ओटीपी", "व्हॉट्सॲप", "व्हाट्सअप", "एक नऊ तीन शून्य"):
        assert wrong not in everything
    assert all(word in S["scam_guard"]["mr"] for word in ("OTP", "PIN", "1930"))
    assert "WhatsApp" in S["deliver_offer_whatsapp"]["mr"]
    assert "बोलो सेवा" in S["greeting"]["mr"]
    for key in ("deliver_sent_whatsapp", "phone_offer_caller", "send_caption"):
        assert ("WhatsApp" in S[key]["mr"]) == ("WhatsApp" in S[key]["en"]), key
        assert ("OTP" in S[key]["mr"]) == ("OTP" in S[key]["en"]), key


def test_the_words_the_agent_asks_for_are_words_it_understands() -> None:
    """A sentence that says "say 'X'" must be answered by X."""
    assert read_yes_no(t("yes", MR)) is YesNo.YES and read_yes_no(t("no", MR)) is YesNo.NO
    assert read_yes_no("हो, फॉर्म बनवा") is YesNo.YES  # final_confirm
    assert skip_intent("नाही आहे") is IntentKind.DONT_HAVE  # skip_hint
    assert detect_intent("फॉर्म बदला").kind is IntentKind.CHANGE_FORM  # not_eligible_stop
    assert detect_intent("पुन्हा सांगा").kind is IntentKind.REPEAT  # help_general
    assert detect_intent("थांबा").kind is IntentKind.STOP
    change = detect_intent("भाषा बदला, हिंदीत बोला")
    assert change.kind is IntentKind.LANGUAGE_CHANGE and change.language is Language.HI
    assert parse_amount("दीड लाख") == 150000  # err_amount, hint_inr_amount
    assert spell("झेड ए व्ही ई आर") == "ZAVER" and spell("आर ए एम") == "RAM"  # spell_ask, spell_again


# --- numbers and amounts ----------------------------------------------------------------


def test_the_number_table_covers_zero_to_ninety_nine() -> None:
    # 13 ("तेरा") is the Hindi "yours": it is a number only as the day of a date.
    assert set(number_words.MR_NUMBERS.values()) == set(range(100)) - {13}


def test_no_number_word_has_two_values_across_the_languages() -> None:
    seen: dict[str, tuple[str, int]] = {}
    for name in ("GU_NUMBERS", "HI_NUMBERS", "MR_NUMBERS", "EN_NUMBERS"):
        for word, value in getattr(number_words, name).items():
            key = fold(word)
            assert seen.setdefault(key, (name, value))[1] == value, f"{word}: {seen[key]} and {name} {value}"


@pytest.mark.parametrize(
    ("word", "value"),
    [
        ("शून्य", 0), ("झिरो", 0), ("एक", 1), ("दोन", 2), ("तीन", 3), ("चार", 4), ("पाच", 5), ("सहा", 6),
        ("सात", 7), ("आठ", 8), ("नऊ", 9), ("दहा", 10), ("अकरा", 11), ("बारा", 12), ("चौदा", 14),
        ("पंधरा", 15), ("सोळा", 16), ("सतरा", 17), ("अठरा", 18), ("एकोणीस", 19), ("वीस", 20),
        ("पंचवीस", 25), ("अठ्ठावीस", 28), ("एकोणतीस", 29), ("पस्तीस", 35), ("चाळीस", 40),
        ("सत्तेचाळीस", 47), ("पन्नास", 50), ("एक्कावन्न", 51), ("साठ", 60), ("पासष्ट", 65), ("सत्तर", 70),
        ("पंचाहत्तर", 75), ("ऐंशी", 80), ("पंच्याऐंशी", 85), ("नव्वद", 90), ("एक्क्याण्णव", 91), ("नव्व्याण्णव", 99),
        # spellings a recogniser also writes
        ("अठावीस", 28), ("एक्कावन", 51), ("पंच्याहत्तर", 75), ("नव्याण्णव", 99), ("चौर्याऐंशी", 84), ("ऐशी", 80),
    ],
)
def test_marathi_number_words(word: str, value: int) -> None:
    assert word_value(fold(word)) == value


@pytest.mark.parametrize("word", ["तेरा", "हो", "आहे", "नाही", "शे", "नाव", "माझे"])
def test_marathi_words_that_are_not_numbers(word: str) -> None:
    assert word_value(fold(word)) is None


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("दीड लाख", 150_000),
        ("अडीच लाख", 250_000),
        ("सव्वा लाख", 125_000),
        ("साडे तीन हजार", 3_500),
        ("साडेतीन हजार", 3_500),  # written as one word
        ("सव्वादोन लाख", 225_000),
        ("पावणे दोन लाख", 175_000),
        ("पाऊण लाख", 75_000),
        ("पंचवीस हजार", 25_000),
        ("दोन कोटी", 2_00_00_000),
        ("शंभर", 100),
        ("पाचशे", 500),
        ("एकशे दहा", 110),
        ("दीडशे रुपये", 150),
        ("अडीचशे", 250),
        ("एक हजार शंभर", 1_100),
        ("दोन हजार पाचशे पंचवीस", 2_525),
        ("तीन लाख चाळीस हजार पाचशे", 3_40_500),
        ("माझे उत्पन्न दोन लाख पन्नास हजार आहे", 2_50_000),
        ("१,५०,०००", 150_000),
        ("₹५०००", 5_000),
    ],
)
def test_marathi_amounts(text: str, amount: int) -> None:
    assert parse_amount(text) == amount


@pytest.mark.parametrize("text", ["साडे लाख", "दोन तीन लाख", "खूप पैसे", "माहीत नाही"])
def test_an_unclear_marathi_amount_is_refused(text: str) -> None:
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    ("text", "amount"),
    [("डेढ़ लाख", 150_000), ("ढाई लाख", 250_000), ("साढ़े तीन हजार", 3_500), ("દોઢ લાખ", 150_000), ("સવા લાખ", 125_000), ("one lakh fifty thousand", 150_000)],
)
def test_the_other_languages_read_amounts_as_before(text: str, amount: int) -> None:
    assert parse_amount(text) == amount


# --- dates -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("सतरा एप्रिल एकोणीसशे एक्क्याण्णव", dt.date(1991, 4, 17)),
        ("17 एप्रिल 1991", dt.date(1991, 4, 17)),
        ("१७ एप्रिल १९९१", dt.date(1991, 4, 17)),
        ("माझी जन्मतारीख सतरा एप्रिल एकोणीसशे एक्क्याण्णव आहे", dt.date(1991, 4, 17)),
        ("पाच मे दोन हजार चार", dt.date(2004, 5, 5)),
        ("पहिली जानेवारी दोन हजार", dt.date(2000, 1, 1)),
        ("दुसरी ऑक्टोबर एकोणीसशे सत्तर", dt.date(1970, 10, 2)),
        ("पाचवी सप्टेंबर 1990", dt.date(1990, 9, 5)),
        ("तेरा मार्च एकोणीसशे पंच्याऐंशी", dt.date(1985, 3, 13)),  # "तेरा" is a number in a date
        ("पंधरा ऑगस्ट एकोणीसशे सत्तेचाळीस", dt.date(1947, 8, 15)),
        ("२६ जानेवारी १९८५ रोजी", dt.date(1985, 1, 26)),
        ("१५ नोव्हेंबर २००१ ला", dt.date(2001, 11, 15)),
        ("एकतीस डिसेंबर एकोणीसशे नव्याण्णव", dt.date(1999, 12, 31)),
        ("28 फेब्रुवारी 1999", dt.date(1999, 2, 28)),
        ("4 जुलै 2010", dt.date(2010, 7, 4)),
        ("9 जून 1988", dt.date(1988, 6, 9)),
    ],
)
def test_marathi_dates(text: str, day: dt.date) -> None:
    assert parse_date(text, TODAY) == (day, None)


def test_an_impossible_marathi_date_is_refused() -> None:
    assert parse_date("तीस फेब्रुवारी 1990", TODAY) == (None, "date_invalid")
    assert parse_date("माझे नाव सुप्रिया आहे", TODAY)[0] is None


def test_a_date_is_said_back_with_marathi_month_names() -> None:
    assert format_date_spoken("1991-04-17", "mr-IN") == "१७ एप्रिल १९९१"
    assert format_date_spoken("2004-05-05", "mr-IN") == "५ मे २००४"
    assert format_date_spoken("1991-04-17", "hi-IN") == "१७ अप्रैल १९९१"  # unchanged


def test_hindi_month_names_still_read() -> None:
    assert parse_date("17 अप्रैल 1991", TODAY) == (dt.date(1991, 4, 17), None)
    assert parse_date("5 मई 2004", TODAY) == (dt.date(2004, 5, 5), None)


# --- digit strings ----------------------------------------------------------------------


def test_marathi_mobile_numbers() -> None:
    assert parse_mobile("नऊ आठ सात सहा पाच चार तीन दोन एक शून्य") == "9876543210"
    assert parse_mobile("अठ्ठ्याण्णव शहात्तर चोपन्न बत्तीस दहा") == "9876543210"  # said in pairs
    assert parse_mobile("डबल नऊ आठ सात सहा पाच चार तीन दोन एक") == "9987654321"
    assert parse_mobile("माझा मोबाईल नंबर ९८७६५ ४३२१० आहे") == "9876543210"
    assert parse_mobile("नऊ आठ सात") is None


def test_marathi_pin_code_and_codes() -> None:
    assert collect_digits("चार एक एक शून्य तीन शून्य") == "411030"
    assert collect_digits("चार एक एक झिरो झिरो एक") == "411001"
    assert read_code("ए बी सी पी डी एक दोन तीन चार ई", PAN_FILLERS) == "ABCPD1234E"
    assert read_code("माझा पॅन नंबर ए बी सी पी के एक दोन तीन चार एफ आहे", PAN_FILLERS) == "ABCPK1234F"
    assert read_code("एस बी आय एन शून्य शून्य शून्य एक दोन तीन चार", IFSC_FILLERS) == "SBIN0001234"
    assert read_code("बी ए आर बी शून्य व्ही जे पी यू एन ई", IFSC_FILLERS) == "BARB0VJPUNE"


def test_marathi_letter_names() -> None:
    assert spell("डी ई एस एच पी ए एन डी ई") == "DESHPANDE"
    assert spell("व्ही आय जे ए वाय") == "VIJAY"
    assert spell("पी ए डबल टी आय एल") is not None
    assert spell("सुप्रिया देशपांडे") is None  # a name, not a spelling: never guessed


# --- yes and no -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["हो", "होय", "हो हो", "हो, बरोबर आहे", "बरोबर आहे", "बरोबर", "ठीक आहे", "चालेल", "हो, फॉर्म बनवा", "हां", "हा नंबर बरोबर आहे"],
)
def test_marathi_yes(text: str) -> None:
    assert read_yes_no(text) is YesNo.YES


@pytest.mark.parametrize("text", ["नाही", "नको", "नाही नाही", "नाही, चुकीचे आहे", "चूक आहे", "चुकीचा आहे"])
def test_marathi_no(text: str) -> None:
    assert read_yes_no(text) is YesNo.NO


@pytest.mark.parametrize("text", ["चूक नाही", "बरोबर नाही", "माहीत नाही", "काय?", "सुप्रिया"])
def test_marathi_unclear_answers_are_asked_again(text: str) -> None:
    assert read_yes_no(text) is YesNo.UNCLEAR


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        # "हो" is the Marathi yes and a Hindi verb form. The Hindi sentences keep their old reading.
        ("ठीक हो गया", YesNo.YES), ("गलत हो गया", YesNo.NO), ("नहीं हो रहा", YesNo.NO),
        ("हो गया", YesNo.UNCLEAR), ("हो सकता है", YesNo.UNCLEAR), ("हाँ", YesNo.YES), ("नहीं", YesNo.NO),
        ("ठीक नहीं", YesNo.UNCLEAR), ("હા", YesNo.YES), ("ના", YesNo.NO), ("yes", YesNo.YES), ("not correct", YesNo.NO),
    ],
)
def test_the_other_languages_read_yes_and_no_as_before(text: str, answer: YesNo) -> None:
    assert read_yes_no(text) is answer


# --- choices -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "code"),
    [("पुरुष", "M"), ("स्त्री", "F"), ("महिला", "F"), ("मी स्त्री आहे", "F"), ("मुलगा", "M"), ("मुलगी", "F"), ("तृतीयपंथी", "T")],
)
def test_marathi_gender(mock, text: str, code: str) -> None:
    assert extract(mock.fieldmap.get("gender"), text).value == code


@pytest.mark.parametrize(
    ("field_id", "text", "code"),
    [
        ("marital_status", "विवाहित", "married"),
        ("marital_status", "अविवाहित", "single"),
        ("marital_status", "माझे लग्न झाले आहे", "married"),
        ("marital_status", "लग्न झालेले नाही", "single"),
        ("occupation", "शेतकरी", "self_employed"),
        ("occupation", "मी शेती करतो", "self_employed"),
        ("occupation", "नोकरी", "salaried"),
        ("occupation", "गृहिणी", "housewife"),
        ("occupation", "विद्यार्थी", "student"),
        ("occupation", "वकील", "professional"),
        ("occupation", "मजुरी", "others"),
        ("qualification", "पदवीधर", "graduate"),
        ("qualification", "दहावी पास", "under_graduate"),
        ("qualification", "पदव्युत्तर", "post_graduate"),
        ("residential_status", "भारतात राहतो", "resident"),
        ("title", "श्रीमती", "mrs"),
        ("internet_banking", "हो", "yes"),
        ("internet_banking", "नको", "no"),
        ("sms_alert", "हवे", "yes"),
        ("sms_alert", "नाही", "no"),
    ],
)
def test_marathi_choices_of_the_account_form(bob, field_id: str, text: str, code: str) -> None:
    result = extract(bob.fieldmap.get(field_id), text)
    assert result.ok and result.value == code


def test_a_choice_that_names_two_options_is_asked_again(bob) -> None:
    assert not extract(bob.fieldmap.get("marital_status"), "विवाहित की अविवाहित").ok
    assert not extract(bob.fieldmap.get("gender"), "नाही").ok


# --- names, addresses, banks, email --------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("माझे नाव सुप्रिया देशपांडे आहे", "सुप्रिया देशपांडे"),
        ("माझं नाव सुप्रिया देशपांडे", "सुप्रिया देशपांडे"),
        ("मी बाळासाहेब पाटील", "बाळासाहेब पाटील"),
        ("मी सुप्रिया देशपांडे आहे", "सुप्रिया देशपांडे"),
        ("हो, माझे नाव ज्ञानेश्वर कुलकर्णी आहे", "ज्ञानेश्वर कुलकर्णी"),
        ("नाव सचिन तेंडुलकर", "सचिन तेंडुलकर"),
        ("सुप्रिया देशपांडे", "सुप्रिया देशपांडे"),
    ],
)
def test_the_sentence_around_a_marathi_name_is_dropped(said: str, name: str) -> None:
    assert clean_name_text(said) == name


@pytest.mark.parametrize(
    ("marathi", "latin"),
    [
        ("ज्ञानेश्वर कुलकर्णी", "DNYANESHWAR KULKARNI"),
        ("सुप्रिया देशपांडे", "SUPRIYA DESHPANDE"),
        ("बाळासाहेब पाटील", "BALASAHEB PATIL"),
        ("सचिन तेंडुलकर", "SACHIN TENDULKAR"),
        ("शरद पवार", "SHARAD PAWAR"),
        ("उद्धव ठाकरे", "UDDHAV THAKARE"),
        ("देवेंद्र फडणवीस", "DEVENDRA FADNAVIS"),
        ("अजित जाधव", "AJIT JADHAV"),
        ("संतोष शिंदे", "SANTOSH SHINDE"),
        ("वैशाली जोशी", "VAISHALI JOSHI"),
        ("अमृता देशमुख", "AMRUTA DESHMUKH"),
        ("तृप्ती भोसले", "TRUPTI BHOSLE"),
        ("ऋतुजा कांबळे", "RUTUJA KAMBLE"),
        ("प्रज्ञा गायकवाड", "PRADNYA GAIKWAD"),
        ("विठ्ठल चव्हाण", "VITTHAL CHAVAN"),
        ("यशवंत सावंत", "YASHWANT SAWANT"),
        ("अश्विनी गोखले", "ASHWINI GOKHALE"),
        ("स्वाती रानडे", "SWATI RANADE"),
        ("बाजीराव भालेराव", "BAJIRAO BHALERAO"),
        ("चंद्रकांत वाघमारे", "CHANDRAKANT WAGHMARE"),
        ("सुनील गावस्कर", "SUNIL GAVASKAR"),
        ("एकनाथ साळुंखे", "EKNATH SALUNKHE"),
        ("लक्ष्मण माने", "LAKSHMAN MANE"),
        ("टिळक", "TILAK"),
        ("आंबेडकर", "AMBEDKAR"),
    ],
)
def test_marathi_names_in_latin_capitals(marathi: str, latin: str) -> None:
    assert to_latin_caps(marathi) == latin


@pytest.mark.parametrize(
    ("marathi", "latin"),
    [
        ("पुणे", "PUNE"), ("नागपूर", "NAGPUR"), ("नाशिक", "NASHIK"), ("कोल्हापूर", "KOLHAPUR"), ("जळगाव", "JALGAON"),
        ("मालेगाव", "MALEGAON"), ("अहमदनगर", "AHMEDNAGAR"), ("शिवाजीनगर", "SHIVAJINAGAR"), ("बीड", "BEED"),
        ("सदाशिव पेठ", "SADASHIV PETH"), ("बुधवार पेठ", "BUDHWAR PETH"), ("टिळक रोड", "TILAK ROAD"),
        ("शिवम सोसायटी", "SHIVAM SOCIETY"), ("फ्लॅट", "FLAT"), ("बँक ऑफ महाराष्ट्र", "BANK OF MAHARASHTRA"),
        ("ॲक्सिस बँक", "AXIS BANK"),
    ],
)
def test_marathi_places_and_address_words(marathi: str, latin: str) -> None:
    assert to_latin_caps(marathi) == latin


@pytest.mark.parametrize(
    ("other", "latin"),
    [
        ("રમેશભાઈ પટેલ", "RAMESHBHAI PATEL"), ("કમલેશ", "KAMLESH"), ("ચૌધરી", "CHAUDHARI"), ("राजेश कुमार", "RAJESH KUMAR"),
        ("नरेन्द्र", "NARENDRA"), ("सिंह", "SINGH"), ("जाडेजा", "JADEJA"), ("लगाव", "LAGAV"), ("बैंक", "BANK"),
    ],
)
def test_gujarati_and_hindi_names_are_written_as_before(other: str, latin: str) -> None:
    assert to_latin_caps(other) == latin


def test_a_marathi_name_is_extracted_for_the_form(mock) -> None:
    result = extract(mock.fieldmap.get("full_name"), "माझे नाव ज्ञानेश्वर कुलकर्णी आहे")
    assert result.ok and result.value == "DNYANESHWAR KULKARNI" and result.original == "ज्ञानेश्वर कुलकर्णी"
    assert not extract(mock.fieldmap.get("full_name"), "हो").ok  # a yes is not a name
    assert not extract(mock.fieldmap.get("full_name"), "मला बँकेत खाते पाहिजे").ok  # a request is not a name


def test_marathi_answers_for_the_other_box_types(mock, bob) -> None:
    assert extract(mock.fieldmap.get("dob"), "माझी जन्मतारीख सतरा एप्रिल एकोणीसशे एक्क्याण्णव आहे", today=TODAY).value == "1991-04-17"
    assert extract(mock.fieldmap.get("mobile"), "नऊ आठ सात सहा पाच चार तीन दोन एक शून्य").value == "9876543210"
    assert extract(mock.fieldmap.get("amount"), "अडीच लाख").value == 250_000
    assert extract(mock.fieldmap.get("pan"), "ए बी सी पी डी एक दोन तीन चार ई").value == "ABCPD1234E"
    assert extract(bob.fieldmap.get("address_pincode"), "चार एक एक शून्य तीन शून्य").value == "411030"
    assert extract(bob.fieldmap.get("annual_income"), "दीड लाख रुपये").value == 150_000
    address = extract(bob.fieldmap.get("address_line_1"), "माझा पत्ता बारा टिळक रोड, सदाशिव पेठ आहे")
    assert address.ok and address.value == "12 TILAK ROAD, SADASHIV PETH"


@pytest.mark.parametrize(
    ("said", "address"),
    [
        ("माझा पत्ता बारा टिळक रोड, पुणे आहे", "12 टिळक रोड, पुणे"),
        ("फ्लॅट नंबर तीनशे दोन, शिवम सोसायटी", "फ्लॅट नंबर 302, शिवम सोसायटी"),
        ("घर क्रमांक पंचेचाळीस, शिवाजीनगर", "घर क्रमांक 45, शिवाजीनगर"),
        ("बी एकशे एक, गोकुळधाम", "B 101, गोकुळधाम"),
        # A place name that starts with a number is not a house number.
        ("तीन हात नाका, ठाणे", "तीन हात नाका, ठाणे"),
        ("सात रस्ता, सोलापूर", "सात रस्ता, सोलापूर"),
    ],
)
def test_marathi_addresses(said: str, address: str) -> None:
    assert normalize_address(said) == address


@pytest.mark.parametrize(
    ("said", "bank"),
    [
        ("स्टेट बँक ऑफ इंडिया", "STATE BANK OF INDIA"),
        ("एसबीआय", "STATE BANK OF INDIA"),
        ("एस बी आय", "STATE BANK OF INDIA"),
        ("बँक ऑफ बडोदा", "BANK OF BARODA"),
        ("बँक ऑफ महाराष्ट्र", "BANK OF MAHARASHTRA"),
        ("महाराष्ट्र बँक", "BANK OF MAHARASHTRA"),
        ("माझी बँक बँक ऑफ इंडिया आहे", "BANK OF INDIA"),
        ("पंजाब नॅशनल बँक", "PUNJAB NATIONAL BANK"),
        ("युनियन बँक", "UNION BANK OF INDIA"),
        ("आयसीआयसीआय बँक", "ICICI BANK"),
        ("एचडीएफसी बँक", "HDFC BANK"),
        ("ॲक्सिस बँक", "AXIS BANK"),
        ("कॅनरा बँक", "CANARA BANK"),
    ],
)
def test_banks_named_in_marathi(said: str, bank: str) -> None:
    assert match_bank(said) == bank


def test_an_unknown_bank_is_not_guessed() -> None:
    assert match_bank("सारस्वत बँक") is None
    assert match_bank("हो") is None


def test_a_spoken_email_with_marathi_sign_words() -> None:
    assert parse_spoken_email("supriya ॲट द रेट gmail डॉट com") == "supriya@gmail.com"
    assert parse_spoken_email("supriya डॉट deshpande ॲट जीमेल डॉट कॉम") == "supriya.deshpande@gmail.com"
    assert parse_spoken_email("supriya अॅट yahoo डॉट in") == "supriya@yahoo.in"


# --- commands and the scam guard ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("मराठीत बोला", MR), ("मराठी मध्ये बोला", MR), ("मराठी", MR), ("marathi please", MR), ("મરાઠીમાં બોલો", MR),
        ("हिंदीत बोला", Language.HI), ("इंग्रजीत बोला", Language.EN), ("गुजरातीत बोला", Language.GU),
        ("हिंदी में बोलो", Language.HI), ("ગુજરાતીમાં વાત કરો", Language.GU), ("speak in English", Language.EN),
    ],
)
def test_a_language_is_chosen_by_asking_for_it(text: str, language: Language) -> None:
    intent = detect_intent(text)
    assert intent.kind is IntentKind.LANGUAGE_CHANGE and intent.language is language


def test_a_language_name_inside_an_answer_is_not_a_request() -> None:
    assert detect_intent("मराठा कॉलनी, पुणे", answering=True).kind is IntentKind.NONE
    assert detect_intent("मराठी", answering=True).kind is IntentKind.NONE  # may be the answer to a box
    assert detect_intent("मराठी शाळेजवळ, सदाशिव पेठ, पुणे चार एक एक शून्य तीन शून्य", answering=True).kind is IntentKind.NONE
    # The name alone switches for Marathi only: the other languages keep their rule.
    assert detect_intent("हिंदी").kind is IntentKind.NONE
    assert detect_intent("ગુજરાતી").kind is IntentKind.NONE


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("थांबा", IntentKind.STOP), ("बंद करा", IntentKind.STOP),
        ("पुन्हा सांगा", IntentKind.REPEAT), ("परत सांगा", IntentKind.REPEAT), ("काय म्हणालात", IntentKind.REPEAT),
        ("मदत", IntentKind.HELP), ("समजले नाही", IntentKind.HELP), ("मला कळले नाही", IntentKind.HELP),
        ("फॉर्म बदला", IntentKind.CHANGE_FORM), ("दुसरा फॉर्म", IntentKind.CHANGE_FORM), ("बँक बदला", IntentKind.CHANGE_FORM),
    ],
)
def test_marathi_commands(text: str, kind: IntentKind) -> None:
    assert detect_intent(text).kind is kind
    assert detect_intent(text, answering=True).kind is kind  # short and explicit: also while a box is open


def test_a_marathi_correction_names_the_box(mock) -> None:
    fields = mock.fieldmap.fields
    wrong = detect_intent("नाही, मोबाईल नंबर चुकीचा आहे", fields)
    assert wrong.kind is IntentKind.CORRECTION and wrong.field_id == "mobile"
    change = detect_intent("जन्मतारीख बदला", fields, answering=True)
    assert change.kind is IntentKind.CORRECTION and change.field_id == "dob"
    assert detect_intent("नाही", fields).kind is IntentKind.NONE  # a plain no, not a correction


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("नाही आहे", IntentKind.DONT_HAVE), ("माझ्याकडे नाही", IntentKind.DONT_HAVE), ("माझ्याकडे नाही आहे", IntentKind.DONT_HAVE),
        ("आठवत नाही", IntentKind.DONT_HAVE), ("नाहीये", IntentKind.DONT_HAVE),
        ("नंतर", IntentKind.LATER), ("नंतर सांगतो", IntentKind.LATER), ("नंतर विचारा", IntentKind.LATER), ("पुढे चला", IntentKind.LATER),
    ],
)
def test_marathi_words_that_leave_a_box(text: str, kind: IntentKind) -> None:
    assert skip_intent(text) is kind


@pytest.mark.parametrize("text", ["नाही", "हो", "सुप्रिया देशपांडे", "बारा टिळक रोड, सदाशिव पेठ, पुणे, माझ्याकडे नाही दुसरा पत्ता"])
def test_a_marathi_answer_is_not_a_skip(text: str) -> None:
    assert skip_intent(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "मला ओटीपी आला आहे", "ओ टी पी सांगू का", "पासवर्ड काय टाकू", "एटीएमचा पिन सांगू का", "यूपीआय पिन हवा आहे का",
        "सीव्हीव्ही नंबर देऊ का", "OTP सांगू का",
    ],
)
def test_strong_scam_words_in_marathi_are_caught_even_while_answering(text: str) -> None:
    assert is_scam_signal(text, answering=True)
    assert detect_intent(text, answering=True).kind is IntentKind.SCAM_SIGNAL


@pytest.mark.parametrize("text", ["कोणीतरी फोन केला आणि पैसे मागितले", "तुमचे खाते बंद होईल असे सांगितले", "लॉटरी लागली आहे"])
def test_weak_scam_words_in_marathi_count_only_outside_an_answer(text: str) -> None:
    assert is_scam_signal(text)
    assert not is_scam_signal(text, answering=True)


@pytest.mark.parametrize(
    "text",
    ["पिन कोड चार एक एक शून्य शून्य एक", "पिन कोड ४११००१", "पिंपरी चिंचवड, पुणे", "माझे नाव सुप्रिया देशपांडे आहे", "पासबुक नाही आहे"],
)
def test_ordinary_marathi_answers_are_not_scam_signals(text: str) -> None:
    assert not is_scam_signal(text)
    assert not is_scam_signal(text, answering=True)


# --- Hindi or Marathi: the same script ----------------------------------------------------


def test_devanagari_text_is_told_apart_by_its_words() -> None:
    assert detect("मला खाते उघडायचे आहे").language is MR
    assert detect("माझे नाव सुप्रिया आहे").language is MR
    assert detect("मला बँकेमध्ये खाते पाहिजे").language is MR
    assert detect("मुझे खाता खोलना है").language is Language.HI
    # No marker word: Hindi, as before Marathi was added. A name or a number says nothing.
    assert detect("तीन लाख रुपये").language is Language.HI
    assert detect("पुणे महाराष्ट्र भारत").language is Language.HI
    # A mixed sentence goes to the language with more of its own words.
    assert detect("मेरा नाव रमेश है").language is Language.HI
    assert detect("મારે ખાતું ખોલવું છે").language is Language.GU
    assert detect("I want to open an account").language is Language.EN


def test_marker_words_are_counted_for_each_language() -> None:
    assert marker_counts("मला खाते उघडायचे आहे") == (3, 0)
    assert marker_counts("मुझे खाता खोलना है") == (0, 3)
    assert marker_counts("बँक ऑफ बडोदा") == (0, 0)
    # The app's own name is no evidence for Hindi.
    assert marker_counts("बोलो सेवा") == (0, 0)


def test_a_marathi_sentence_moves_a_gujarati_or_english_conversation_to_marathi() -> None:
    assert decide_language(Language.GU, "मला खाते उघडायचे आहे") is MR
    assert decide_language(Language.EN, "मला खाते उघडायचे आहे") is MR
    # ... and a Hindi sentence still moves it to Hindi.
    assert decide_language(Language.GU, "मुझे खाता खोलना है") is Language.HI
    assert decide_language(Language.GU, "मुझे हिंदी में बात करनी है") is Language.HI


def test_a_hindi_conversation_moves_to_marathi_only_on_a_marathi_sentence() -> None:
    assert decide_language(Language.HI, "मला खाते उघडायचे आहे") is MR
    assert decide_language(Language.HI, "माझी जन्मतारीख सतरा एप्रिल आहे") is MR


@pytest.mark.parametrize(
    "text",
    [
        "बैंक ऑफ बड़ौदा आहे",  # one Marathi word
        "मेरा नाव रमेश आहे ना",  # Marathi words inside a Hindi sentence
        "तीन लाख पचास हजार रुपये",  # no marker at all
        "पुणे महाराष्ट्र भारत देश",
        "मुझे खाता खोलना है",
        "नाही",  # a short answer
        "आहे नाही माझे",  # locked below
    ],
)
def test_a_hindi_conversation_does_not_flip_on_a_shared_or_single_word(text: str) -> None:
    locked = text == "आहे नाही माझे"
    assert decide_language(Language.HI, text, locked=locked) is Language.HI


def test_a_marathi_conversation_moves_to_hindi_only_on_a_hindi_sentence() -> None:
    assert decide_language(MR, "मुझे हिंदी में बात करनी है") is Language.HI
    assert decide_language(MR, "मुझे खाता खोलना है") is Language.HI


@pytest.mark.parametrize(
    "text",
    [
        "बँक ऑफ बडोदा है ना",  # one Hindi word
        "माझा नाम सुप्रिया है ना",  # Hindi words inside a Marathi sentence
        "तीन लाख पन्नास हजार रुपये",  # no marker: Devanagari alone never means Hindi
        "पुणे महाराष्ट्र भारत देश",
        "सदाशिव पेठ पुणे चार एक एक शून्य तीन शून्य",
        "मला खाते उघडायचे आहे",
        "हाँ",
    ],
)
def test_a_marathi_conversation_does_not_flip_on_a_shared_or_single_word(text: str) -> None:
    assert decide_language(MR, text) is MR


def test_a_marathi_conversation_still_follows_another_script() -> None:
    assert decide_language(MR, "I want to open an account") is Language.EN
    assert decide_language(MR, "મારે ખાતું ખોલવું છે") is Language.GU


def test_names_addresses_and_yes_no_answers_never_switch() -> None:
    sentence = "माझे नाव सुप्रिया देशपांडे आहे"
    assert decide_language(Language.HI, sentence, field_type=FieldType.NAME) is Language.HI
    assert decide_language(Language.HI, sentence, field_type=FieldType.TEXT) is Language.HI
    assert decide_language(Language.HI, sentence, expecting_yes_no=True) is Language.HI
    assert decide_language(Language.GU, sentence, locked=True) is Language.GU


# --- the conversation ---------------------------------------------------------------------


def _pieces(template: str, at_least: int = 8) -> list[str]:
    """The fixed words of a sentence, without its slots: what makes it that language."""
    return [piece.strip() for piece in re.split(r"\{\w+\}", template) if len(piece.strip()) >= at_least]


# Fixed words of the Gujarati, Hindi and English text of every key, unless the Marathi
# text of the same key has them too ("OTP, PIN" and the like).
FOREIGN = [
    (key, lang, piece)
    for key, entry in S.items()
    for lang in ("en", "hi", "gu")
    for piece in _pieces(entry[lang])
    if piece not in entry["mr"]
]
# "{label} सांगा." is a short sentence: its fixed part is one word.
MARATHI_PIECES = [piece for entry in S.values() for piece in _pieces(entry["mr"], at_least=5)]


def assert_marathi(text: str) -> None:
    """The agent's words are Marathi: none of them is the other text of a key it has."""
    assert text
    assert [(key, lang) for key, lang, piece in FOREIGN if piece in text] == []
    assert any(piece in text for piece in MARATHI_PIECES), text
    assert marker_counts(text)[1] == 0, text  # no Hindi-only word
    assert not re.search(r"[઀-૿]", text), text  # no Gujarati letter
    # Latin letters only as what prints on the form (capitals) or a code: never an English sentence.
    assert not re.search(r"[a-z]{2,} [a-z]{2,}", text), text


SPOKEN = [
    "हो",
    "माझे नाव सुप्रिया देशपांडे आहे",
    "हो",
    "सतरा एप्रिल एकोणीसशे एक्क्याण्णव",
    "हो",
    "स्त्री",
    "हो",
    "नऊ आठ सात सहा पाच चार तीन दोन एक शून्य",
    "हो",
    "हो",
    "हो, फॉर्म बनवा",
]


def test_a_whole_conversation_in_marathi_ends_in_a_pdf(client) -> None:
    created = client.post("/api/sessions", json={"language": "mr-IN"}).json()
    sid = created["session_id"]
    assert created["language"] == "mr-IN"
    said = [created["agent_text"]]
    for text in SPOKEN:
        reply = client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
        assert reply["language"] == "mr-IN", text
        said.append(reply["agent_text"])
    for line in said:
        assert_marathi(line)

    # What the customer heard on the way.
    assert said[0].startswith(t("greeting", MR))
    assert said[2] == "फॉर्ममध्ये असे लिहिले जाईल: SUPRIYA DESHPANDE (सुप्रिया देशपांडे). बरोबर आहे का?"
    assert said[4] == "१७ एप्रिल १९९१. बरोबर आहे का?"
    assert said[8] == "एक-एक अंक: ९ ८ ७ ६ ५ ४ ३ २ १ ०. बरोबर आहे का?"
    assert said[-1] == t("confirmed", MR)

    view = client.get(f"/api/sessions/{sid}").json()
    assert view["state"] == AgentState.RENDER_PDF.value and view["language"] == "mr-IN"
    assert view["values"] == {"full_name": "SUPRIYA DESHPANDE", "dob": "1991-04-17", "gender": "F", "mobile": "9876543210"}

    app = client.app
    built = render.build_filled_pdf(
        app.state.engine, app.state.packs, app.state.settings, sid, signing_key=verify_qr.load_key(None)
    )
    assert built.form_id == "mock_demo_form"
    assert built.values["full_name"] == "SUPRIYA DESHPANDE" and built.values["dob"] == "1991-04-17"
    assert len(PdfReader(io.BytesIO(built.data)).pages) == 3  # cover sheet, the form, the verify page
    downloaded = client.post(f"/api/sessions/{sid}/render", json={})
    assert downloaded.status_code == 200 and downloaded.content[:5] == b"%PDF-"


def test_help_repeat_stop_scam_and_a_correction_all_answer_in_marathi(engine) -> None:
    sid = engine.create_session(language=MR).session_id
    lines = []
    for text in [
        "हो", "मदत", "पुन्हा सांगा", "मला ओटीपी आला आहे", "थांबा", "माझे नाव ज्ञानेश्वर कुलकर्णी आहे", "नाही",
        "बाळासाहेब पाटील", "हो", "नंतर", "पुरुष", "हो", "९८७६५४३२१०", "हो", "पंधरा ऑगस्ट एकोणीसशे पंच्याऐंशी", "हो",
        "नाही, मोबाईल नंबर चुकीचा आहे", "9123456780", "हो", "हो", "हो, फॉर्म बनवा",
    ]:
        reply = talk(engine, sid, text)
        assert reply.language is MR, text
        lines.append(reply.agent_text)
    for line in lines:
        assert_marathi(line)
    assert lines[1].startswith("मी आत्ता पूर्ण नाव विचारत आहे.")  # help
    assert lines[3].startswith(t("scam_guard", MR))  # the warning, then the open question again
    assert lines[4] == t("stopped", MR)
    assert lines[5].startswith(t("resumed", MR)) and "DNYANESHWAR KULKARNI" in lines[5]
    assert lines[9].startswith("ठीक आहे, जन्मतारीख नंतर विचारेन.")  # "नंतर": the box comes back later
    assert lines[16].startswith("ठीक आहे, मोबाईल नंबर पुन्हा घेऊया.")  # the correction
    state = engine.get(sid)
    assert state.state is AgentState.RENDER_PDF
    assert state.values == {"full_name": "BALASAHEB PATIL", "dob": "1985-08-15", "gender": "M", "mobile": "9123456780"}


def test_asking_for_marathi_switches_a_gujarati_conversation_and_back(engine) -> None:
    sid = engine.create_session(language=Language.GU).session_id
    talk(engine, sid, "હા")
    switched = talk(engine, sid, "मराठीत बोला")
    assert switched.language is MR
    assert switched.agent_text.startswith("आता आपण मराठीत बोलूया.")
    assert "पूर्ण नाव सांगा." in switched.agent_text and switched.current_field == "full_name"
    assert_marathi(talk(engine, sid, "सुप्रिया देशपांडे").agent_text)
    hindi = talk(engine, sid, "हो", "हिंदी में बोलो")
    assert hindi.language is Language.HI and hindi.agent_text.startswith(t("language_changed", Language.HI))


def test_the_language_button_sets_marathi(client) -> None:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    assert client.post(f"/api/sessions/{sid}/language", json={"language": "mr-IN"}).status_code == 200
    reply = client.post(f"/api/sessions/{sid}/turn", json={"text": "हो", "source": "typed"}).json()
    assert reply["language"] == "mr-IN"
    assert_marathi(reply["agent_text"])


def test_a_hindi_conversation_stays_hindi_through_shared_words(engine) -> None:
    sid = engine.create_session(language=Language.HI).session_id
    for text in ["हाँ", "रमेश कुमार", "हाँ", "17 अप्रैल 1991", "हाँ", "पुरुष", "हाँ", "9876543210", "हाँ"]:
        assert talk(engine, sid, text).language is Language.HI, text
    # One Marathi word in the read-back answer changes nothing.
    assert talk(engine, sid, "नाही").language is Language.HI


def test_a_marathi_conversation_stays_marathi_through_shared_words(engine) -> None:
    sid = engine.create_session(language=MR).session_id
    for text in ["हो", "रमेश कुमार", "हाँ", "17 अप्रैल 1991", "हो", "पुरुष", "हो", "9876543210", "हो", "सही है"]:
        assert talk(engine, sid, text).language is MR, text


def test_the_account_form_explains_the_account_in_marathi(all_engine) -> None:
    sid = all_engine.create_session("bob_aof_individual", "savings_regular", MR).session_id
    area = talk(all_engine, sid, "हो")
    assert area.state is AgentState.EXPLAIN_PRODUCT and area.agent_text == t("product_area_ask", MR)
    facts = talk(all_engine, sid, "गाव")
    assert all_engine.get(sid).area == "rural"
    assert "₹५००" in facts.agent_text and "bob ॲडव्हान्टेज बचत खाते" in facts.agent_text
    assert_marathi(facts.agent_text.replace("bob LITE", "").replace("bob BRO", "").replace("bob Champ", ""))
    first = talk(all_engine, sid, "हो")
    assert first.state is AgentState.FILLING and first.agent_text.endswith("पहिले नाव सांगा.")
    for text in ["सुप्रिया", "हो", "देशपांडे", "हो", "रमेश", "हो", "देशपांडे", "हो", "17 एप्रिल 1991", "हो", "स्त्री", "हो", "विवाहित", "हो"]:
        reply = talk(all_engine, sid, text)
        assert reply.language is MR
        assert_marathi(reply.agent_text)
    assert all_engine.get(sid).values["marital_status"] == "married"


def test_the_bank_is_chosen_by_its_marathi_name(all_engine) -> None:
    sid = all_engine.create_session(language=MR).session_id
    asked = talk(all_engine, sid, "हो")
    assert asked.state is AgentState.BANK_PICK and "बँक ऑफ बडोदा" in asked.agent_text
    services = talk(all_engine, sid, "बँक ऑफ बडोदा")
    assert services.state is AgentState.SERVICE_PICK and "बचत खाते, एका व्यक्तीचे" in services.agent_text
    opened = talk(all_engine, sid, "बचत खाते, एका व्यक्तीचे")
    state = all_engine.get(sid)
    assert (state.form_id, state.service_id) == ("bob_aof_individual", "savings_regular")
    assert opened.state is AgentState.EXPLAIN_PRODUCT


# --- word tables of the conversation engine (not part of this change) ------------------------


def _engine_name(name: str) -> Any:
    """A table or a helper of the conversation engine, wherever its module is now."""
    for module in ("app.agent.orchestrator", "app.agent.handlers.common", "app.agent.handlers.product", "app.agent.handlers.choice", "app.agent.handlers.optional"):
        try:
            found = getattr(importlib.import_module(module), name, None)
        except ImportError:
            continue
        if found is not None:
            return found
    raise LookupError(name)


def test_two_savings_accounts_are_asked_again_not_answered_with_another_form(all_engine) -> None:
    sid = all_engine.create_session(language=MR).session_id
    talk(all_engine, sid, "हो", "बँक ऑफ बडोदा")
    talk(all_engine, sid, "बचत खाते")  # two services have these words: ask again, never guess
    assert all_engine.get(sid).form_id != "bob_ckyc_declaration"


def test_the_same_address_word_the_agent_asks_for_is_understood() -> None:
    says_same = _engine_name("_says_same")
    assert says_same("तोच") and says_same("तोच पत्ता") and says_same("सारखाच आहे")


def test_a_marathi_yes_already_means_the_same_address() -> None:
    assert _engine_name("_says_same")("हो, तोच")


def test_a_marathi_resume_word_only_resumes(engine) -> None:
    sid = engine.create_session(language=MR).session_id
    talk(engine, sid, "हो", "थांबा")
    resumed = talk(engine, sid, "पुढे चला")
    assert resumed.current_field == "full_name"  # today the words are also read as "ask me later"
    assert engine.get(sid).deferred == []


def test_a_small_town_is_understood_in_marathi(all_engine) -> None:
    for words in ("छोटे शहर", "तालुका"):
        sid = all_engine.create_session("bob_aof_individual", "savings_regular", MR).session_id
        talk(all_engine, sid, "हो", words)
        assert all_engine.get(sid).area == "semi_urban", words


def test_optional_boxes_are_named_in_marathi() -> None:
    synonyms = _engine_name("_OPTIONAL_SYNONYMS")
    assert "पॅन" in synonyms["pan_no"] and "शिक्षण" in synonyms["qualification"]
    assert fold("जोडा") in _engine_name("_ADD_WORDS")


# --- speech providers ----------------------------------------------------------------------

OFFLINE = {"HOSTED_SPEECH_URL": "off"}


def test_sarvam_serves_marathi_speech() -> None:
    router = ProviderRouter({**OFFLINE, "SARVAM_API_KEY": "test-sarvam"})
    for capability in ("stt", "tts"):
        resolved = router.resolve(capability, "mr-IN").provider
        assert resolved is not None and resolved.name == "sarvam", capability
    assert DEFAULT_SPEAKERS["mr-IN"].split("_")[1] == "mr"  # a Marathi voice, not the Gujarati default


def test_a_provider_that_is_not_known_to_serve_marathi_is_skipped() -> None:
    router = ProviderRouter({**OFFLINE, "OPENAI_API_KEY": "test-openai"})
    for capability in ("stt", "tts"):
        resolution = router.resolve(capability, "mr-IN")
        assert resolution.provider is not None and resolution.provider.client_side, capability
        skipped = {skip.provider: skip.detail for skip in resolution.skipped}
        assert skipped.get("openai") == "language_unsupported"
        # The same provider still serves the first three languages.
        assert router.resolve(capability, "gu-IN").provider.name == "openai"


def test_the_hosted_server_is_not_asked_for_marathi() -> None:
    # The public deployment may run a release that does not know "mr-IN" yet.
    router = ProviderRouter({"HOSTED_SPEECH_URL": "https://hosted.invalid"})
    assert router.resolve("stt", "gu-IN").provider.name == "hosted"
    assert router.resolve("stt", "mr-IN").provider.client_side
    assert router.resolve("tts", "mr-IN").provider.client_side


def test_without_a_key_the_browser_speaks_marathi() -> None:
    router = ProviderRouter(OFFLINE)
    for capability in ("stt", "tts"):
        resolved = router.resolve(capability, "mr-IN").provider
        assert resolved is not None and resolved.name == "browser" and resolved.client_side


def test_a_provider_list_can_be_set_by_hand() -> None:
    env = {**OFFLINE, "OPENAI_API_KEY": "test-openai", "OPENAI_STT_LANGUAGES": "gu-IN,hi-IN,en-IN,mr-IN"}
    assert ProviderRouter(env).resolve("stt", "mr-IN").provider.name == "openai"
