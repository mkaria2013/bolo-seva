"""run_turn end to end on the mock pack, by typed text (the Block 3 done test)."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.db.store import SessionStore
from app.forms.models import AgentState, Language
from app.forms.pack import load_all

TODAY = dt.date(2026, 11, 29)


@pytest.fixture
def engine(mock_packs) -> ConversationEngine:
    return ConversationEngine(
        SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY
    )


def talk(engine: ConversationEngine, sid: str, *texts: str):
    r = None
    for text in texts:
        r = engine.run_turn(sid, text, None, "typed")
    return r


ADULT_PATH = ["હા", "રમેશભાઈ પટેલ", "હા", "૧૭/૦૪/૧૯૯૧", "હા", "પુરુષ", "હા", "98765 43210", "હા"]


def test_full_adult_path_in_gujarati(engine):
    s = engine.create_session()
    assert s.state is AgentState.GREETING
    first = engine.run_turn(s.session_id, "હા", None, "typed")
    assert first.state is AgentState.FILLING and first.current_field == "full_name"
    assert first.progress.required == 4 and first.progress.skipped == 3
    assert "૪" in first.agent_text  # "4 boxes" in Gujarati digits

    r = talk(engine, s.session_id, *ADULT_PATH[1:])
    assert r.state is AgentState.SECTION_READ_BACK
    assert r.progress.filled == 4
    assert "RAMESHBHAI PATEL" in r.agent_text

    r = talk(engine, s.session_id, "હા", "હા, ફોર્મ બનાવો")
    assert r.state is AgentState.RENDER_PDF
    assert engine.is_confirmed(s.session_id)
    assert engine.session_values(s.session_id) == {
        "full_name": "RAMESHBHAI PATEL",
        "dob": "1991-04-17",
        "gender": "M",
        "mobile": "9876543210",
    }
    kinds = [e.kind for e in engine.get(s.session_id).audit]
    assert "consent" in kinds and "final_confirm" in kinds


def test_value_waits_for_yes_and_shows_as_update(engine):
    sid = engine.create_session().session_id
    r = talk(engine, sid, "હા", "રમેશભાઈ પટેલ")
    assert r.needs_confirm and r.current_field == "full_name"
    assert r.form_updates[0].field_id == "full_name" and r.form_updates[0].value == "RAMESHBHAI PATEL"
    assert r.progress.filled == 0  # not committed before the yes
    r = talk(engine, sid, "ના")
    assert r.current_field == "full_name" and r.form_updates[0].value is None


def test_minor_dob_adds_the_guardian_mid_conversation(engine):
    sid = engine.create_session().session_id
    r = talk(engine, sid, "હા", "Ramesh Patel", "હા", "01/06/2016", "હા")
    assert r.progress.required == 5
    assert "વાલી" in r.agent_text  # minor_account_explain
    r = talk(engine, sid, "સ્ત્રી", "હા", "9876543210", "હા")
    assert r.current_field == "guardian_name"


def test_digit_by_digit_and_retries(engine):
    sid = engine.create_session().session_id
    talk(engine, sid, "હા", "Ramesh Patel", "હા", "17/04/1991", "હા", "પુરુષ", "હા")
    r = talk(engine, sid, "12345")
    assert r.current_field == "mobile" and not r.needs_confirm
    assert "૧૦" in r.agent_text  # the specific hint: 10 digits
    r = talk(engine, sid, "98")
    assert "લખી" in r.agent_text  # after 2 failures: offer typing
    r = talk(engine, sid, "9876543210")
    assert "૯ ૮ ૭ ૬ ૫ ૪ ૩ ૨ ૧ ૦" in r.agent_text and r.needs_confirm


def test_correction_jumps_to_that_field_only(engine):
    sid = engine.create_session().session_id
    talk(engine, sid, *ADULT_PATH)
    r = talk(engine, sid, "ના, મોબાઇલ નંબર ખોટો છે")
    assert r.current_field == "mobile"
    values = engine.session_values(sid)
    assert "mobile" not in values and values["full_name"] == "RAMESHBHAI PATEL"
    r = talk(engine, sid, "9123456780", "હા")
    assert r.state is AgentState.SECTION_READ_BACK


def test_no_at_read_back_asks_which_field(engine):
    sid = engine.create_session().session_id
    talk(engine, sid, *ADULT_PATH)
    r = talk(engine, sid, "ના")
    assert r.state is AgentState.SECTION_READ_BACK
    r = talk(engine, sid, "જન્મ તારીખ")
    assert r.current_field == "dob"


def test_language_change_switches_and_stays(engine):
    sid = engine.create_session().session_id
    r = talk(engine, sid, "હા", "हिंदी में बोलो")
    assert r.language is Language.HI and r.current_field == "full_name"
    assert "नाम" in r.agent_text
    # A Gujarati sentence does not switch back: the language is locked.
    r = talk(engine, sid, "મારું નામ રમેશભાઈ પટેલ છે")
    assert r.language is Language.HI


def test_a_name_does_not_switch_the_language(engine):
    sid = engine.create_session().session_id
    r = talk(engine, sid, "હા", "Ramesh Kantilal Patel")
    assert r.language is Language.GU


def test_repeat_help_and_stop(engine):
    sid = engine.create_session().session_id
    first = talk(engine, sid, "હા")
    assert talk(engine, sid, "ફરી બોલો").agent_text == first.agent_text
    assert "પૂરું નામ" in talk(engine, sid, "મદદ").agent_text
    stopped = talk(engine, sid, "બંધ કરો")
    assert "અટકીએ" in stopped.agent_text
    resumed = talk(engine, sid, "હા")
    assert resumed.current_field == "full_name"  # "હા" resumed; it was not taken as a name


def test_consent_is_required(engine):
    sid = engine.create_session().session_id
    r = talk(engine, sid, "ના")
    assert r.state is AgentState.CONSENT
    r = talk(engine, sid, "કદાચ")
    assert r.state is AgentState.CONSENT and r.needs_confirm


def test_aadhaar_and_pan_never_reach_the_audit_trail(engine):
    sid = engine.create_session().session_id
    talk(engine, sid, "હા", "my number is 1234 5678 9012 ABCDE1234F")
    dump = engine.get(sid).model_dump_json()
    assert "5678" not in dump and "ABCDE1234F" not in dump


def test_unknown_session(engine):
    with pytest.raises(SessionNotFound):
        engine.run_turn("nope", "હા", None, "typed")


def test_session_survives_a_new_engine_on_the_same_store(engine):
    """B5.5 in miniature: the state is saved after each turn."""
    sid = engine.create_session().session_id
    talk(engine, sid, "હા", "રમેશભાઈ પટેલ", "હા")
    again = ConversationEngine(engine.store, engine.packs, today=lambda: TODAY)
    assert again.run_turn(sid, "17/04/1991", None, "typed").current_field == "dob"
