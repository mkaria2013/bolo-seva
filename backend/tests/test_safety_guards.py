"""Two safety rules of the conversation.

B1: an Aadhaar number is never said in full. The agent's words go to a
speech provider and out of a loudspeaker in a bank branch.

N3: the scam guard. Bolo Seva never needs an OTP, a PIN or a password, so a
customer who mentions one may be in the middle of a fraud. The agent warns,
keeps nothing, and goes on with its question.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path

import pytest

from app.agent import intents
from app.agent.confirm import confirmation_text, redact_aadhaar
from app.agent.orchestrator import ConversationEngine
from app.agent.strings import S, t
from app.db.store import SessionStore
from app.forms.models import AgentState, FieldType, Language
from app.forms.pack import PACKS_DIR, load_all

TODAY = dt.date(2026, 11, 29)
AADHAAR = "234567890124"  # Passes the Verhoeff checksum. Not a real person's number.
TWELVE_DIGITS = re.compile(r"(?<!\d)(?:\d[\s\-.,]{0,3}){11}\d(?!\d)")
SCAM_EN = t("scam_guard", Language.EN)
SCAM_GU = t("scam_guard", Language.GU)


def _to_ascii(text: str) -> str:
    from app.language.digits import to_ascii_digits

    return to_ascii_digits(text)


@pytest.fixture
def engine(mock_packs) -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)


@pytest.fixture
def aadhaar_engine(tmp_path: Path) -> ConversationEngine:
    """The specimen form with an Aadhaar box asked first. No bundled pack maps one yet."""
    root = tmp_path / "packs"
    pack = root / "mock_demo_form"
    shutil.copytree(PACKS_DIR / "mock_demo_form", pack)
    fieldmap = json.loads((pack / "fieldmap.json").read_text(encoding="utf-8"))
    fieldmap["fields"].insert(
        0,
        {
            "id": "aadhaar",
            "page": 1,
            "type": "aadhaar",
            "label": {"en": "Aadhaar number", "gu": "આધાર નંબર", "hi": "आधार नंबर"},
            "placement": {"type": "comb", "x": 200, "y": 90, "cells": 12, "cell_width": 16, "height": 18},
            "render": {"font": "mono", "size": 10},
            "max_chars": 12,
            "verified": False,
        },
    )
    (pack / "fieldmap.json").write_text(json.dumps(fieldmap, ensure_ascii=False), encoding="utf-8")
    services = json.loads((pack / "services.json").read_text(encoding="utf-8"))
    services["demo"]["require"].insert(0, "aadhaar")
    (pack / "services.json").write_text(json.dumps(services, ensure_ascii=False), encoding="utf-8")
    registry = load_all(root)
    assert not registry.errors
    return ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY)


def talk(engine: ConversationEngine, sid: str, *texts: str):
    r = None
    for text in texts:
        r = engine.run_turn(sid, text, None, "typed")
    return r


# --- B1: Aadhaar is never said in full -------------------------------------


def test_aadhaar_is_confirmed_by_its_last_four_digits(aadhaar_engine) -> None:
    sid = aadhaar_engine.create_session(language=Language.EN).session_id
    r = talk(aadhaar_engine, sid, "yes", AADHAAR)
    assert r.current_field == "aadhaar" and r.needs_confirm
    assert "0 1 2 4" in r.agent_text
    assert "2 3 4 5" not in r.agent_text
    assert not TWELVE_DIGITS.search(r.agent_text)


def test_no_agent_sentence_of_a_whole_session_carries_the_aadhaar(aadhaar_engine) -> None:
    """Gujarati, to the final yes, with a wrong try, a repeat and a correction on the way."""
    eng = aadhaar_engine
    sid = eng.create_session(language=Language.GU).session_id
    said = [eng.get(sid).last_agent_text or ""]
    for text in [
        "હા",
        "2345 6789 0125",  # Fails the checksum.
        "2345 6789 0124",
        "ફરી બોલો",  # Repeat the confirmation.
        "હા",
        "રમેશભાઈ પટેલ", "હા", "૧૭/૦૪/૧૯૯૧", "હા", "પુરુષ", "હા", "98765 43210", "હા",
        "હા",  # Read-back.
        "હા, ફોર્મ બનાવો",
    ]:
        said.append(eng.run_turn(sid, text, None, "typed").agent_text)
    assert eng.get(sid).confirmed
    assert eng.session_values(sid)["aadhaar"] == AADHAAR  # The form itself still gets the number.
    for sentence in said:
        plain = _to_ascii(sentence)
        assert not TWELVE_DIGITS.search(plain)
        assert AADHAAR not in re.sub(r"\D", "", plain)


def test_the_session_record_never_holds_the_aadhaar_outside_its_value(aadhaar_engine) -> None:
    eng = aadhaar_engine
    sid = eng.create_session(language=Language.EN).session_id
    talk(eng, sid, "yes", AADHAAR, "yes")
    state = eng.get(sid)
    trail = " ".join(_to_ascii(e.transcript or "") for e in state.audit)
    assert AADHAAR not in re.sub(r"[\s\-.,]", "", trail)
    assert AADHAAR not in re.sub(r"\D", "", _to_ascii(state.last_agent_text or ""))


def test_redact_finds_the_number_in_any_script_and_spacing() -> None:
    for text in [
        f"Number {AADHAAR} noted.",
        "એક એક અંક: ૨ ૩ ૪ ૫ ૬ ૭ ૮ ૯ ૦ ૧ ૨ ૪. બરાબર?",
        "२३४५ ६७८९ ०१२४",
        "2345-6789-0124",
    ]:
        out = redact_aadhaar(text, [AADHAAR])
        assert "XXXXXXXX0124" in out
        assert not TWELVE_DIGITS.search(_to_ascii(out).replace("XXXXXXXX0124", ""))


def test_redact_leaves_other_long_numbers_alone() -> None:
    account = "123456789012"  # A 12-digit account number the agent must read back.
    text = f"Account {account}, mobile 9876543210."
    assert redact_aadhaar(text, [AADHAAR]) == text
    assert redact_aadhaar(text, []) == text
    assert redact_aadhaar(text, ["123"]) == text  # Not an Aadhaar: ignored.


def test_mobile_and_pan_are_still_read_character_by_character(engine) -> None:
    pack = next(iter(engine.packs.packs.values()))
    mobile = pack.fieldmap.get("mobile")
    assert "9 8 7 6 5 4 3 2 1 0" in confirmation_text(mobile, "9876543210", Language.EN)
    pan = pack.fieldmap.get("pan")
    assert pan.type is FieldType.PAN
    assert "A B C D E 1 2 3 4 F" in confirmation_text(pan, "ABCDE1234F", Language.EN)


# --- N3: the scam guard ------------------------------------------------------


def test_scam_guard_text_exists_in_three_languages_with_the_helpline() -> None:
    for lang in ("gu", "hi", "en"):
        assert "1930" in S["scam_guard"][lang]
        assert "OTP" in S["scam_guard"][lang]


@pytest.mark.parametrize(
    "text",
    [
        "OTP", "my otp is 4 5 1 2 9 8", "ઓટીપી આપું?", "ઓ ટી પી", "ओटीपी बताऊँ?", "o.t.p",
        "CVV number", "ATM PIN", "યુપીઆઈ પિન", "password", "પાસવર્ડ", "पासवर्ड", "mpin",
    ],
)
def test_strong_scam_words_are_caught_even_while_answering(text: str) -> None:
    assert intents.is_scam_signal(text, answering=True)
    assert intents.detect_intent(text, answering=True).kind is intents.IntentKind.SCAM_SIGNAL


@pytest.mark.parametrize(
    "text",
    ["કોઈએ ફોન કર્યો અને કહ્યું ખાતું બંધ થઈ જશે", "किसी ने फोन किया", "I won a lottery", "લોટરી લાગી"],
)
def test_weak_scam_words_count_only_outside_an_answer(text: str) -> None:
    assert intents.is_scam_signal(text)
    assert not intents.is_scam_signal(text, answering=True)


@pytest.mark.parametrize(
    "text",
    [
        "PIN code 380001", "પિન કોડ ૩૮૦૦૦૧", "Lottery Bazaar, Ring Road", "હા", "રમેશભાઈ પટેલ",
        "NEFT થી પૈસા મોકલવા છે", "9876543210", "opposite police station",
    ],
)
def test_ordinary_answers_are_not_scam_signals(text: str) -> None:
    assert not intents.is_scam_signal(text, answering=True)


def test_six_bare_digits_look_like_an_otp() -> None:
    assert intents.looks_like_otp("451298")
    assert intents.looks_like_otp("4 5 1 2 9 8")
    assert intents.looks_like_otp("૪૫૧૨૯૮")
    assert not intents.looks_like_otp("9876543210")
    assert not intents.looks_like_otp("45129")
    assert not intents.looks_like_otp("my number 451298")


def test_an_otp_mention_while_filling_warns_and_keeps_the_question(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    before = talk(engine, sid, "yes")
    assert before.state is AgentState.FILLING and before.current_field == "full_name"
    r = talk(engine, sid, "someone called and asked for my OTP")
    assert r.agent_text.startswith(SCAM_EN)
    assert r.state is AgentState.FILLING and r.current_field == "full_name"
    assert r.form_updates == []
    assert len(r.agent_text) > len(SCAM_EN)  # The open question follows the warning.
    assert engine.get(sid).values == {}


def test_an_otp_read_out_is_not_stored_and_not_kept_in_the_record(engine) -> None:
    sid = engine.create_session(language=Language.GU).session_id
    talk(engine, sid, "હા")
    r = talk(engine, sid, "451298")  # The name box: six digits cannot be a name.
    assert r.agent_text.startswith(SCAM_GU)
    assert r.current_field == "full_name"
    state = engine.get(sid)
    assert state.values == {} and state.pending is None
    assert "451298" not in state.model_dump_json()
    assert [e.kind for e in state.audit].count("scam_guard") == 1


def test_an_otp_during_a_confirmation_keeps_the_value_waiting(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    talk(engine, sid, "yes", "Ramesh Patel")
    r = talk(engine, sid, "my OTP is 451298")
    assert r.agent_text.startswith(SCAM_EN)
    assert r.needs_confirm and r.current_field == "full_name"
    assert engine.get(sid).pending is not None
    assert talk(engine, sid, "yes").current_field == "dob"  # The conversation goes on.


def test_six_digits_are_still_a_date_or_an_amount_where_they_fit(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    r = talk(engine, sid, "yes", "Ramesh Patel", "yes", "170491")
    assert SCAM_EN not in r.agent_text
    assert r.current_field == "dob"


def test_six_digits_at_a_yes_or_no_question_are_refused(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    r = talk(engine, sid, "451298")  # The consent question.
    assert r.agent_text.startswith(SCAM_EN)
    assert r.state is AgentState.CONSENT
    assert not engine.get(sid).consent


def test_repeated_scam_words_do_not_loop_or_change_state(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    talk(engine, sid, "yes")
    for _ in range(3):
        r = talk(engine, sid, "OTP")
        assert r.current_field == "full_name" and r.state is AgentState.FILLING
    r = talk(engine, sid, "Ramesh Patel")
    assert r.needs_confirm and SCAM_EN not in r.agent_text
    assert [e.kind for e in engine.get(sid).audit].count("scam_guard") == 3
