"""An IFSC code said again, and a model that makes one up.

Both were met on the live application:

* After "this IFSC code does not look like the bank you named" the customer
  said the code again. The next box (the account number) was already being
  asked, so the new code was refused as a bad account number and the old one
  stayed on the form.
* With a model key set, "HDFC123" was read back as "HDFC0001234": a code the
  customer never said.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from app.agent.assist import invents
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms.models import Language
from app.forms.pack import PACKS_DIR, load_all

CONVERSATION = json.loads((Path(__file__).parent / "conversations" / "04_bob_neft_slip.json").read_text(encoding="utf-8"))
YES = "હા"


@pytest.fixture(scope="module")
def registry() -> Any:
    return load_all(PACKS_DIR)


@pytest.fixture
def at_ifsc(registry: Any) -> tuple[Any, str]:
    """The NEFT slip, filled as far as the beneficiary's IFSC code. No model: the rules alone."""
    today = dt.date.fromisoformat(CONVERSATION["today"])
    engine = ConversationEngine(
        SessionStore(":memory:"), registry, today=lambda: today, confirm_mode=CONVERSATION["confirm_mode"]
    )
    sid = engine.create_session(None, None, Language.GU).session_id
    reply = None
    for words in (YES, "બરોડા", "NEFT"):
        reply = engine.run_turn(sid, words, None, "typed")
    for _ in range(40):
        if reply.current_field == "beneficiary_ifsc" and not reply.needs_confirm:
            return engine, sid
        answer = YES if reply.needs_confirm or not reply.current_field else str(CONVERSATION["answers"][reply.current_field])
        reply = engine.run_turn(sid, answer, None, "typed")
    raise AssertionError("the conversation never reached the IFSC box")


def _ifsc(engine: Any, sid: str) -> Any:
    return engine.get(sid).values.get("beneficiary_ifsc")


def test_an_ifsc_said_again_after_the_warning_replaces_the_old_one(at_ifsc: tuple[Any, str]) -> None:
    engine, sid = at_ifsc
    engine.run_turn(sid, "HDFC0001234", None, "typed")
    warned = engine.run_turn(sid, YES, None, "typed")
    assert warned.current_field == "beneficiary_account_no"
    assert _ifsc(engine, sid) == "HDFC0001234"

    again = engine.run_turn(sid, "SBIN0005678", None, "typed")
    assert again.current_field == "beneficiary_ifsc" and again.needs_confirm
    assert "SBIN0005678" in again.agent_text

    back = engine.run_turn(sid, YES, None, "typed")
    assert _ifsc(engine, sid) == "SBIN0005678"
    assert back.current_field == "beneficiary_account_no"


def test_a_real_account_number_is_still_an_account_number(at_ifsc: tuple[Any, str]) -> None:
    engine, sid = at_ifsc
    engine.run_turn(sid, "HDFC0001234", None, "typed")
    engine.run_turn(sid, YES, None, "typed")
    reply = engine.run_turn(sid, "99887766554", None, "typed")
    assert reply.current_field == "beneficiary_account_no" and reply.needs_confirm
    assert _ifsc(engine, sid) == "HDFC0001234"


def test_a_model_may_not_make_up_an_ifsc_code(at_ifsc: tuple[Any, str]) -> None:
    engine, sid = at_ifsc
    engine.assist = lambda field, text, language: "HDFC0001234"
    reply = engine.run_turn(sid, "HDFC123", None, "typed")
    assert not reply.needs_confirm
    assert "HDFC0001234" not in reply.agent_text
    assert _ifsc(engine, sid) in (None, "")


def test_a_model_may_still_tidy_what_was_said(at_ifsc: tuple[Any, str]) -> None:
    """Dropping filler words adds no sign: that rewrite is used, and still waits for a yes."""
    engine, sid = at_ifsc
    engine.assist = lambda field, text, language: "SBIN0005678"
    reply = engine.run_turn(sid, "S B I N 0 0 0 5 6 7 8 wala code", None, "typed")
    assert reply.needs_confirm and "SBIN0005678" in reply.agent_text


@pytest.mark.parametrize(
    ("heard", "rewrite", "made_up"),
    [
        ("HDFC123", "HDFC0001234", True),  # four digits from nowhere
        ("HDFC1001234", "HDFC0001234", True),  # a 1 turned into a 0
        ("my code is SBIN0005678", "SBIN0005678", False),
        ("એસ બી આઈ એન શૂન્ય શૂન્ય શૂન્ય પાંચ છ સાત આઠ", "SBIN0005678", False),
    ],
)
def test_invents_compares_sign_by_sign(registry: Any, heard: str, rewrite: str, made_up: bool) -> None:
    field = registry.get("bob_neft_rtgs_slip").fieldmap.get("beneficiary_ifsc")
    assert invents(field, heard, rewrite) is made_up


# --- the same two faults in other boxes ------------------------------------------------

ACCOUNT_FORM = json.loads(
    (Path(__file__).parent / "conversations" / "01_bob_savings_adult_explicit.json").read_text(encoding="utf-8")
)


def _reach(registry: Any, scenario: dict[str, Any], box: str) -> tuple[Any, str]:
    """A fresh conversation on ``scenario``'s form, answered until ``box`` is asked."""
    today = dt.date.fromisoformat(scenario["today"])
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: today, confirm_mode=scenario["confirm_mode"])
    sid = engine.create_session(scenario.get("form_id"), scenario.get("service_id"), Language(scenario["language"])).session_id
    reply = engine.run_turn(sid, YES, None, "typed")
    for n in range(12):
        if reply.state.value == "FILLING":
            break
        # "where is your branch: city, town or village?" comes before the yes
        reply = engine.run_turn(sid, "ગામ" if n == 0 else YES, None, "typed")
    for _ in range(160):
        if reply.current_field == box and not reply.needs_confirm:
            return engine, sid
        answer = YES if reply.needs_confirm or not reply.current_field else str(scenario["answers"][reply.current_field])
        reply = engine.run_turn(sid, answer, None, "typed")
    raise AssertionError(f"the conversation never reached {box}")


@pytest.mark.parametrize(
    ("asked", "earlier", "said", "stored"),
    [
        ("address_line_1", "mobile", "9876501234", "9876501234"),  # a mobile number is no address
        ("perm_line_1", "address_pincode", "380001", "380001"),  # nor is a PIN code
        ("perm_line_1", "address_pincode", "પિન કોડ 380001", "380001"),
        ("gender", "dob", "05/05/1990", "1990-05-05"),  # a date is not one of the choices
    ],
)
def test_a_number_said_again_at_the_next_box_corrects_the_box_it_belongs_to(
    registry: Any, asked: str, earlier: str, said: str, stored: str
) -> None:
    engine, sid = _reach(registry, ACCOUNT_FORM, asked)
    before = engine.get(sid).values.get(earlier)
    reply = engine.run_turn(sid, said, None, "typed")
    assert reply.current_field == earlier and reply.needs_confirm, reply.agent_text
    assert engine.get(sid).values.get(asked) in (None, "")
    back = engine.run_turn(sid, YES, None, "typed")
    assert engine.get(sid).values.get(earlier) == stored != before
    if earlier == "address_pincode":
        # The city taken from the old PIN code is not kept with the new one: it is offered
        # again from the new PIN code, for a yes (10 December 2026).
        assert back.current_field == "city_state" and back.needs_confirm, back.agent_text
        back = engine.run_turn(sid, YES, None, "typed")
    assert back.current_field == asked


def test_an_address_with_its_pin_code_is_still_an_address(registry: Any) -> None:
    engine, sid = _reach(registry, ACCOUNT_FORM, "perm_line_1")
    pin = engine.get(sid).values.get("address_pincode")
    reply = engine.run_turn(sid, "14 Station Road Anand 388001", None, "typed")
    assert reply.current_field == "perm_line_1" and reply.needs_confirm
    assert engine.get(sid).values.get("address_pincode") == pin


@pytest.mark.parametrize(
    ("form", "box", "said", "made_up"),
    [
        (CONVERSATION, "sender_account_no", "hmm umm", "12345678901"),  # an account number from nothing
        (CONVERSATION, "amount", "abc", "5000"),  # an amount from nothing
        (ACCOUNT_FORM, "dob", "45/13/1991", "15/03/1991"),  # an impossible date made possible
        (ACCOUNT_FORM, "mobile", "98765", "9876512345"),  # five digits made ten
        (ACCOUNT_FORM, "address_pincode", "3880", "388001"),
    ],
)
def test_a_model_may_not_make_up_a_number(registry: Any, form: dict[str, Any], box: str, said: str, made_up: str) -> None:
    engine, sid = _reach(registry, form, box) if form is ACCOUNT_FORM else _reach_slip(registry, box)
    engine.assist = lambda field, text, language: made_up
    reply = engine.run_turn(sid, said, None, "typed")
    assert not reply.needs_confirm, reply.agent_text
    assert engine.get(sid).pending is None
    assert engine.get(sid).values.get(box) in (None, "")


def _reach_slip(registry: Any, box: str) -> tuple[Any, str]:
    today = dt.date.fromisoformat(CONVERSATION["today"])
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: today, confirm_mode=CONVERSATION["confirm_mode"])
    sid = engine.create_session(None, None, Language.GU).session_id
    reply = None
    for words in (YES, "બરોડા", "NEFT"):
        reply = engine.run_turn(sid, words, None, "typed")
    for _ in range(60):
        if reply.current_field == box and not reply.needs_confirm:
            return engine, sid
        answer = YES if reply.needs_confirm or not reply.current_field else str(CONVERSATION["answers"][reply.current_field])
        reply = engine.run_turn(sid, answer, None, "typed")
    raise AssertionError(f"the conversation never reached {box}")


def test_a_model_may_still_read_an_amount_said_in_words(registry: Any) -> None:
    """The model's own job stays: words the rules do not know, turned into the number they mean."""
    engine, sid = _reach_slip(registry, "amount")
    engine.assist = lambda field, text, language: "19000"
    reply = engine.run_turn(sid, "ઓગણીસ હજાર જેટલા", None, "typed")
    assert reply.needs_confirm
