"""F-7: two answers in one sentence, such as an address that ends with its PIN code."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent import multi
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)


@pytest.fixture(scope="module")
def bob():
    return load_pack(PACKS_DIR / "bob_aof_individual")


@pytest.fixture(scope="module")
def mock():
    return load_pack(PACKS_DIR / "mock_demo_form")


def _f(pack, *ids):
    return [pack.fieldmap.get(i) for i in ids]


# --- the splitter -------------------------------------------------------------------


def test_a_pin_code_at_the_end_of_an_address_goes_to_its_own_box(bob) -> None:
    line, city, pin = _f(bob, "address_line_1", "city_state", "address_pincode")
    rest, found = multi.split_extra("12 Gandhi Road, Anand 388001", line, [city, pin])
    assert rest == "12 Gandhi Road, Anand"
    assert found == [("address_pincode", "388001")]


def test_the_words_that_announce_the_value_are_dropped(bob) -> None:
    line, city, pin = _f(bob, "address_line_1", "city_state", "address_pincode")
    rest, found = multi.split_extra("12 ગાંધી રોડ, આણંદ, પિન કોડ ૩૮૮૦૦૧", line, [city, pin])
    assert found == [("address_pincode", "388001")]
    assert rest == "12 ગાંધી રોડ, આણંદ"


def test_a_mobile_number_after_a_name(mock) -> None:
    name, dob, gender, mobile = _f(mock, "full_name", "dob", "gender", "mobile")
    rest, found = multi.split_extra("Ramesh Patel, mobile 98765 43210", name, [mobile, gender])
    assert rest == "Ramesh Patel" and found == [("mobile", "98765 43210")]


def test_only_the_next_two_boxes_are_looked_at(mock) -> None:
    name, dob, gender, mobile = _f(mock, "full_name", "dob", "gender", "mobile")
    text = "Ramesh Patel 9876543210"
    assert multi.split_extra(text, name, [dob, gender, mobile]) == (text, [])  # The mobile is third.
    assert multi.split_extra(text, name, [dob, mobile])[1] == [("mobile", "9876543210")]


def test_two_candidates_are_never_guessed_between(bob) -> None:
    line, city, pin = _f(bob, "address_line_1", "city_state", "address_pincode")
    text = "Plot 400001, Anand 388001"
    assert multi.split_extra(text, line, [city, pin]) == (text, [])


def test_a_number_inside_a_longer_number_is_not_a_pin_code(bob) -> None:
    line, city, pin = _f(bob, "address_line_1", "city_state", "address_pincode")
    text = "Account 123456789012 lane"
    assert multi.split_extra(text, line, [city, pin]) == (text, [])


def test_an_answer_that_is_only_the_other_value_is_left_alone(bob) -> None:
    line, city, pin = _f(bob, "address_line_1", "city_state", "address_pincode")
    assert multi.split_extra("388001", line, [city, pin]) == ("388001", [])


def test_names_dates_and_text_are_never_taken_from_an_answer(mock) -> None:
    name, dob, gender, mobile = _f(mock, "full_name", "dob", "gender", "mobile")
    text = "Ramesh Patel born 17 April 1991 male"
    assert multi.split_extra(text, name, [dob, gender]) == (text, [])


def test_an_amount_or_a_choice_is_never_split(bob) -> None:
    income, occupation, pin = _f(bob, "annual_income", "occupation", "address_pincode")
    assert multi.split_extra("150000 388001", income, [pin]) == ("150000 388001", [])
    assert multi.split_extra("salaried 388001", occupation, [pin]) == ("salaried 388001", [])


# --- in the conversation -------------------------------------------------------------


def _bob_engine(mode: str) -> tuple[ConversationEngine, str]:
    engine = ConversationEngine(
        SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY, confirm_mode=mode
    )
    sid = engine.create_session("bob_aof_individual", "savings_regular", Language.EN).session_id
    state = engine.get(sid)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.values = {
        "applicant_first_name": "RAMESH", "applicant_last_name": "PATEL",
        "father_first_name": "MAHESH", "father_last_name": "PATEL",
        "dob": "1991-04-17", "gender": "M", "marital_status": "married", "mobile": "9876543210",
    }
    engine.store.save(state)
    return engine, sid


def test_an_address_with_its_pin_code_fills_both_boxes_and_never_asks_the_pin(engine_mode="all_explicit") -> None:
    engine, sid = _bob_engine("all_explicit")
    r = engine.run_turn(sid, "12 Gandhi Road, Anand 388001", None, "typed")
    assert r.current_field == "address_line_1" and r.needs_confirm
    assert "388001" not in r.agent_text  # The PIN code is not part of the address read back.
    r = engine.run_turn(sid, "yes", None, "typed")
    # The PIN code that came along is confirmed next, out of turn: no second question for it.
    assert r.current_field == "address_pincode" and r.needs_confirm
    r = engine.run_turn(sid, "yes", None, "typed")
    values = engine.get(sid).values
    assert values["address_pincode"] == "388001"
    assert "388001" not in values["address_line_1"]
    # Then the city and state, offered from that PIN code: one yes, nothing to say.
    assert r.current_field == "city_state" and r.needs_confirm
    assert "ANAND, GUJARAT" in r.agent_text
    r = engine.run_turn(sid, "yes", None, "typed")
    assert r.current_field == "perm_line_1"  # The PIN code was never asked.
    assert engine.get(sid).values["city_state"] == "ANAND, GUJARAT"


def test_in_tiered_mode_both_are_written_at_once_and_echoed() -> None:
    engine, sid = _bob_engine("tiered")
    r = engine.run_turn(sid, "12 Gandhi Road, Anand 388001", None, "typed")
    values = engine.get(sid).values
    assert values["address_pincode"] == "388001" and values["address_line_1"]
    assert "388001" in r.agent_text  # Echoed, so a wrong split is heard at once.
    # The city and state come from the PIN code and wait for one yes.
    assert r.current_field == "city_state" and r.needs_confirm and "ANAND, GUJARAT" in r.agent_text
    assert sorted(u.field_id for u in r.form_updates) == ["address_line_1", "address_pincode", "city_state"]


def test_a_rejected_answer_takes_its_extra_value_down_with_it() -> None:
    engine, sid = _bob_engine("all_explicit")
    engine.run_turn(sid, "12 Gandhi Road, Anand 388001", None, "typed")
    r = engine.run_turn(sid, "no", None, "typed")
    state = engine.get(sid)
    assert state.pending_queue == [] and "address_pincode" not in state.values
    assert r.current_field == "address_line_1"


def test_an_extra_value_that_fails_its_check_is_dropped_and_asked_normally() -> None:
    engine, sid = _bob_engine("tiered")
    # 000001 is not a PIN code: the shape does not even match, so the text stays whole.
    engine.run_turn(sid, "12 Gandhi Road, Anand 000001", None, "typed")
    assert "address_pincode" not in engine.get(sid).values


def test_the_queue_does_not_survive_a_change_of_form() -> None:
    engine, sid = _bob_engine("all_explicit")
    engine.run_turn(sid, "12 Gandhi Road, Anand 388001", None, "typed")
    assert engine.get(sid).pending_queue  # Waiting for the address's yes.
    r = engine.run_turn(sid, "change form", None, "typed")
    assert engine.get(sid).pending_queue == []
    assert r.state in {AgentState.BANK_PICK, AgentState.SERVICE_PICK}


def test_an_ordinary_answer_is_unchanged() -> None:
    engine, sid = _bob_engine("all_explicit")
    r = engine.run_turn(sid, "12 Gandhi Road", None, "typed")
    assert r.current_field == "address_line_1" and r.needs_confirm
    assert engine.get(sid).pending_queue == []
