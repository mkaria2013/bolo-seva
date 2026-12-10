"""B4: a correction clears exactly the block that was copied. B5: the audit trail is bounded."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent import orchestrator
from app.agent.orchestrator import AUDIT_MAX_EVENTS, ConversationEngine, _Turn
from app.db.store import SessionStore
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all

TODAY = dt.date(2026, 11, 29)


@pytest.fixture
def engine() -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def _bob(engine: ConversationEngine):
    sid = engine.create_session("bob_aof_individual", "savings_regular", Language.EN).session_id
    return sid, engine.get(sid), engine.packs.get("bob_aof_individual")


# --- B4: the copied block is named, not guessed -------------------------------


def test_a_same_as_yes_records_the_block_it_filled(engine) -> None:
    sid, state, pack = _bob(engine)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.values = {
        "applicant_first_name": "RAMESH", "applicant_last_name": "PATEL",
        "father_first_name": "MAHESH", "father_last_name": "PATEL",
        "dob": "1991-04-17", "gender": "M", "marital_status": "married", "mobile": "9876543210",
        "address_line_1": "12 GANDHI ROAD", "city_state": "ANAND, GUJARAT", "address_pincode": "388001",
    }
    engine.store.save(state)
    r = engine.run_turn(sid, "same", None, "typed")  # The open box is the permanent address.
    assert r.current_field == "perm_line_1" and r.needs_confirm
    engine.run_turn(sid, "yes", None, "typed")
    after = engine.get(sid)
    assert after.copy_groups == {
        "perm_line_1": ["perm_line_1", "perm_city_state", "perm_country", "perm_pincode"]
    }
    assert after.values["perm_pincode"] == "388001"


def test_changing_the_source_clears_the_whole_copied_block_and_only_it(engine) -> None:
    """Two acts of copying whose ids start with the same word stay two blocks."""
    sid, state, pack = _bob(engine)
    state.values = {
        "address_line_1": "12 GANDHI ROAD", "address_pincode": "388001",
        "perm_line_1": "12 GANDHI ROAD", "perm_city_state": "ANAND, GUJARAT", "perm_pincode": "388001",
    }
    state.copied_from = {
        "perm_line_1": "address_line_1",
        "perm_city_state": "city_state",
        "perm_pincode": "address_pincode",
    }
    # The line and the city were copied together; the PIN code in another act.
    state.copy_groups = {"perm_line_1": ["perm_line_1", "perm_city_state"], "perm_pincode": ["perm_pincode"]}
    state.read_ok = ["perm_line_1", "perm_city_state", "perm_pincode"]

    turn = _Turn()
    engine._clear(state, pack, "address_line_1", turn)

    assert "perm_line_1" not in state.values and "perm_city_state" not in state.values
    assert state.values["perm_pincode"] == "388001"  # Not part of that block: it stays.
    assert state.copied_from == {"perm_pincode": "address_pincode"}
    assert state.copy_groups == {"perm_pincode": ["perm_pincode"]}
    assert state.read_ok == ["perm_pincode"]
    cleared = {u.field_id for u in turn.updates if u.value is None}
    assert cleared == {"address_line_1", "perm_line_1", "perm_city_state"}


def test_a_copy_answered_again_on_its_own_leaves_its_block(engine) -> None:
    sid, state, pack = _bob(engine)
    state.values = {"address_line_1": "12 GANDHI ROAD", "perm_line_1": "12 GANDHI ROAD", "perm_city_state": "ANAND"}
    state.copied_from = {"perm_line_1": "address_line_1", "perm_city_state": "city_state"}
    state.copy_groups = {"perm_line_1": ["perm_line_1", "perm_city_state"]}

    engine._clear(state, pack, "perm_city_state", _Turn())  # The customer corrects the city only.
    assert state.copy_groups == {"perm_line_1": ["perm_line_1"]}

    engine._clear(state, pack, "address_line_1", _Turn())
    assert "perm_line_1" not in state.values
    assert state.copy_groups == {}


def test_a_session_saved_before_this_change_still_clears_its_stale_copy(engine) -> None:
    """No groups recorded: the copy of the changed box is cleared, never left stale."""
    sid, state, pack = _bob(engine)
    state.values = {"address_line_1": "12 GANDHI ROAD", "perm_line_1": "12 GANDHI ROAD"}
    state.copied_from = {"perm_line_1": "address_line_1"}
    engine._clear(state, pack, "address_line_1", _Turn())
    assert "perm_line_1" not in state.values and state.copied_from == {}


# --- B5: the audit trail is bounded ----------------------------------------------


def test_a_thousand_turns_keep_the_trail_bounded_and_the_consent(engine) -> None:
    sid = engine.create_session("mock_demo_form", "demo", Language.EN).session_id
    engine.run_turn(sid, "yes", None, "typed")  # Consent.
    engine.run_turn(sid, "OTP", None, "typed")  # A scam warning: also kept for good.
    for _ in range(1000):
        r = engine.run_turn(sid, "zzz", None, "typed")
    state = engine.get(sid)
    kinds = [e.kind for e in state.audit]
    assert len(state.audit) <= AUDIT_MAX_EVENTS
    assert kinds.count("consent") == 1 and kinds.count("scam_guard") == 1
    assert state.turns == 1002
    assert r.state is AgentState.FILLING
    # The newest events are the ones that stay.
    assert kinds[-1] == "agent_turn"


def test_protected_events_are_never_dropped() -> None:
    assert orchestrator._audit_is_kept("consent")
    assert orchestrator._audit_is_kept("final_confirm")
    assert orchestrator._audit_is_kept("scam_guard")
    assert orchestrator._audit_is_kept("delivery_sent")
    assert not orchestrator._audit_is_kept("user_turn")
    assert not orchestrator._audit_is_kept("agent_turn")


def test_the_consent_time_survives_for_the_receipt(engine) -> None:
    sid = engine.create_session("mock_demo_form", "demo", Language.EN).session_id
    engine.run_turn(sid, "yes", None, "typed")
    for _ in range(400):
        engine.run_turn(sid, "zzz", None, "typed")
    state = engine.get(sid)
    assert next((e.at for e in state.audit if e.kind == "consent"), None) is not None


def _at_permanent_address(engine: ConversationEngine):
    sid, state, pack = _bob(engine)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.values = {
        "applicant_first_name": "RAMESH", "applicant_last_name": "PATEL",
        "father_first_name": "MAHESH", "father_last_name": "PATEL",
        "dob": "1991-04-17", "gender": "M", "marital_status": "married", "mobile": "9876543210",
        "address_line_1": "12 GANDHI ROAD", "city_state": "ANAND, GUJARAT", "address_pincode": "388001",
    }
    engine.store.save(state)
    return sid


def test_the_screen_shows_the_copied_boxes_with_a_same_as(engine) -> None:
    """The permanent city and PIN showed "—" on the screen while the form had them (10 December 2026)."""
    sid = _at_permanent_address(engine)
    r = engine.run_turn(sid, "same", None, "typed")
    shown = {u.field_id: u.value for u in r.form_updates}
    assert shown["perm_line_1"] == "12 GANDHI ROAD"
    assert shown["perm_city_state"] == "ANAND, GUJARAT" and shown["perm_pincode"] == "388001"


def test_a_no_to_same_as_takes_the_copies_off_the_screen(engine) -> None:
    sid = _at_permanent_address(engine)
    engine.run_turn(sid, "same", None, "typed")
    r = engine.run_turn(sid, "no", None, "typed")
    cleared = {u.field_id for u in r.form_updates if u.value is None}
    assert {"perm_line_1", "perm_city_state", "perm_pincode"} <= cleared
    assert "perm_pincode" not in engine.get(sid).values
