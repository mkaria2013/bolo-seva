"""F-4: answers that do not agree with each other."""

from __future__ import annotations

import dataclasses
import datetime as dt

import pytest

from app.agent.orchestrator import ConversationEngine
from app.agent.strings import S, t
from app.db.store import SessionStore
from app.forms import crosscheck, preflight
from app.forms.models import AgentState, FieldMap, FieldType, Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)


@pytest.fixture(scope="module")
def bob():
    return load_pack(PACKS_DIR / "bob_aof_individual")


@pytest.fixture(scope="module")
def neft():
    return load_pack(PACKS_DIR / "bob_neft_rtgs_slip")


def _codes(pack, values, service_id=None) -> list[str]:
    return [f.code for f in crosscheck.run(pack, values, service_id=service_id, today=TODAY)]


# --- PIN code and state -----------------------------------------------------------


def test_a_gujarat_pin_under_a_gujarat_address_is_fine(bob) -> None:
    assert _codes(bob, {"address_pincode": "388001", "city_state": "ANAND, GUJARAT"}) == []


def test_a_gujarat_pin_under_a_maharashtra_address_is_a_warning(bob) -> None:
    found = crosscheck.run(bob, {"address_pincode": "388001", "city_state": "PUNE, MAHARASHTRA"}, today=TODAY)
    assert [f.code for f in found] == ["pin_state_mismatch"]
    assert found[0].severity == "warning"
    assert found[0].field_ids == ("address_pincode", "city_state")
    assert "388001" not in found[0].message and "PUNE" not in found[0].message  # No value in a message.


def test_each_address_block_is_checked_against_its_own_state(bob) -> None:
    values = {
        "address_pincode": "388001", "city_state": "ANAND, GUJARAT",
        "perm_pincode": "400001", "perm_city_state": "ANAND, GUJARAT",
    }
    found = crosscheck.run(bob, values, today=TODAY)
    assert [f.field_ids for f in found] == [("perm_pincode", "perm_city_state")]


@pytest.mark.parametrize(
    ("pin", "place"),
    [
        ("403001", "PANAJI, GOA"),  # Goa shares the 40 region with Maharashtra.
        ("396210", "DAMAN"),  # Daman is in the Gujarat region.
        ("388001", "ANAND"),  # No state named: nothing to compare.
        ("999999", "ANAND, GUJARAT"),  # A region we do not know: never judged.
        ("110001", "NEW DELHI, DELHI"),
    ],
)
def test_places_that_must_not_raise_a_warning(bob, pin: str, place: str) -> None:
    assert _codes(bob, {"address_pincode": pin, "city_state": place}) == []


# --- IFSC and bank ------------------------------------------------------------------


def test_an_ifsc_of_the_named_bank_is_fine(neft) -> None:
    assert _codes(neft, {"beneficiary_ifsc": "SBIN0001234", "beneficiary_bank": "STATE BANK OF INDIA"}) == []
    assert _codes(neft, {"beneficiary_ifsc": "BARB0ANANDX", "beneficiary_bank": "BANK OF BARODA"}) == []


def test_an_ifsc_of_another_bank_is_a_warning(neft) -> None:
    found = crosscheck.run(
        neft, {"beneficiary_ifsc": "HDFC0001234", "beneficiary_bank": "STATE BANK OF INDIA"}, today=TODAY
    )
    assert [(f.code, f.severity) for f in found] == [("ifsc_bank_mismatch", "warning")]


def test_an_unknown_bank_code_is_never_judged(neft) -> None:
    assert _codes(neft, {"beneficiary_ifsc": "ZZZZ0001234", "beneficiary_bank": "SOME CO-OP BANK"}) == []


# --- the same account twice ----------------------------------------------------------


def test_paying_into_the_account_the_money_leaves_is_a_blocker(neft) -> None:
    values = {"sender_account_no": "1234 5678 9012", "beneficiary_account_no": "123456789012"}
    found = crosscheck.run(neft, values, today=TODAY)
    assert [(f.code, f.severity) for f in found] == [("same_account", "blocker")]
    assert found[0].field_ids[0] == "beneficiary_account_no"  # The one that is asked again.


def test_the_amount_we_write_in_words_ourselves_is_not_checked(neft) -> None:
    """The slip's words lines are derived from the figure and shared across lines."""
    values = {"amount": 99999999, "amount_in_words": "RUPEES NINE CRORE NINETY NINE LAKH NINETY"}
    assert _codes(neft, values) == []


# --- dates and the kind of account ---------------------------------------------------


def test_a_birth_date_in_the_future_or_too_old_is_a_blocker(bob) -> None:
    assert _codes(bob, {"dob": "2030-01-01"}) == ["dob_impossible"]
    assert _codes(bob, {"dob": "1890-01-01"}) == ["dob_impossible"]
    assert _codes(bob, {"dob": "1991-04-17"}) == []


def test_a_childs_date_on_an_adults_account_is_a_blocker(bob) -> None:
    assert _codes(bob, {"dob": "2015-04-17"}, "savings_regular") == ["service_age_mismatch"]
    assert _codes(bob, {"dob": "2015-04-17"}, "savings_minor_guardian") == []
    assert _codes(bob, {"dob": "1991-04-17"}, "savings_minor_guardian") == ["service_age_mismatch"]
    assert _codes(bob, {"dob": "1991-04-17"}, "savings_regular") == []


def test_a_guardian_must_be_an_adult_and_a_nominee_another_person() -> None:
    """No bundled form maps these boxes yet, so the specimen gets them."""
    mock = load_pack(PACKS_DIR / "mock_demo_form")
    dob = mock.fieldmap.get("dob")
    name = mock.fieldmap.get("full_name")
    extra = [
        dob.model_copy(update={"id": "guardian_dob"}),
        name.model_copy(update={"id": "nominee_name"}),
    ]
    pack = dataclasses.replace(mock, fieldmap=FieldMap(fields=[*mock.fieldmap.fields, *extra]))
    assert _codes(pack, {"guardian_dob": "2012-01-01"}) == ["guardian_minor"]
    assert _codes(pack, {"guardian_dob": "1985-01-01"}) == []
    assert _codes(pack, {"full_name": "RAMESH PATEL", "nominee_name": "Ramesh  Patel"}) == ["nominee_is_applicant"]
    assert _codes(pack, {"full_name": "RAMESH PATEL", "nominee_name": "SITA PATEL"}) == []


def test_every_finding_has_a_spoken_sentence_in_three_languages() -> None:
    codes = [
        "pin_state_mismatch", "ifsc_bank_mismatch", "same_account", "amount_words_mismatch",
        "dob_impossible", "guardian_minor", "service_age_mismatch", "nominee_is_applicant",
    ]
    for code in codes:
        for lang in ("gu", "hi", "en"):
            assert S[f"cross_{code}"][lang]


# --- in the bank-ready check ------------------------------------------------------------


def test_a_warning_shows_on_the_checklist_and_does_not_stop_the_print(bob) -> None:
    values = {"address_pincode": "388001", "city_state": "PUNE, MAHARASHTRA"}
    report = preflight.run(bob, values, required_ids=[], confirmed=True, today=TODAY)
    assert report.ok
    checks = {c.id: c for c in preflight.checklist(report, bob, values, [], confirmed=True)}
    assert checks["answers_agree"].status == "warn"
    assert "do not agree" in checks["answers_agree"].label


def test_a_blocker_stops_the_print(neft) -> None:
    values = {"sender_account_no": "123456789012", "beneficiary_account_no": "123456789012"}
    report = preflight.run(neft, values, required_ids=[], confirmed=True, today=TODAY)
    assert not report.ok
    checks = {c.id: c for c in preflight.checklist(report, neft, values, [], confirmed=True)}
    assert checks["answers_agree"].status == "fail"


def test_answers_that_agree_pass_the_line(bob) -> None:
    values = {"address_pincode": "388001", "city_state": "ANAND, GUJARAT"}
    report = preflight.run(bob, values, required_ids=[], confirmed=True, today=TODAY)
    checks = {c.id: c for c in preflight.checklist(report, bob, values, [], confirmed=True)}
    assert checks["answers_agree"].status == "pass"


# --- in the conversation ------------------------------------------------------------------


def _engine(mode: str = "all_explicit") -> ConversationEngine:
    return ConversationEngine(
        SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY, confirm_mode=mode
    )


def _at(engine: ConversationEngine, form: str, service: str, values: dict) -> str:
    sid = engine.create_session(form, service, Language.EN).session_id
    state = engine.get(sid)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.values = dict(values)
    engine.store.save(state)
    return sid


BOB_SO_FAR = {
    "applicant_first_name": "RAMESH", "applicant_last_name": "PATEL",
    "father_first_name": "MAHESH", "father_last_name": "PATEL",
    "dob": "1991-04-17", "gender": "M", "marital_status": "married", "mobile": "9876543210",
    "address_line_1": "12 GANDHI ROAD", "city_state": "PUNE, MAHARASHTRA",
}


def test_the_agent_says_a_pin_that_does_not_match_and_goes_on() -> None:
    engine = _engine("tiered")
    sid = _at(engine, "bob_aof_individual", "savings_regular", BOB_SO_FAR)
    r = engine.run_turn(sid, "388001", None, "typed")  # A PIN code is written at once.
    assert t("cross_pin_state_mismatch", Language.EN) in r.agent_text
    assert engine.get(sid).values["address_pincode"] == "388001"  # A warning: the value stays.
    assert r.current_field == "perm_line_1"  # And the conversation goes on.
    assert "cross_check" in [e.kind for e in engine.get(sid).audit]


def test_a_matching_pin_says_nothing_extra() -> None:
    engine = _engine("tiered")
    sid = _at(engine, "bob_aof_individual", "savings_regular", {**BOB_SO_FAR, "city_state": "ANAND, GUJARAT"})
    r = engine.run_turn(sid, "388001", None, "typed")
    assert t("cross_pin_state_mismatch", Language.EN) not in r.agent_text


def test_the_same_account_number_is_asked_again_at_once() -> None:
    engine = _engine()
    sid = _at(
        engine,
        "bob_neft_rtgs_slip",
        "neft_transfer",
        {
            "sender_name": "RAMESH PATEL", "sender_account_no": "123456789012",
            "beneficiary_name": "SITA PATEL", "beneficiary_bank": "STATE BANK OF INDIA",
            "beneficiary_branch": "ANAND", "beneficiary_ifsc": "SBIN0001234",
        },
    )
    r = engine.run_turn(sid, "123456789012", None, "typed")
    assert r.current_field == "beneficiary_account_no" and r.needs_confirm
    r = engine.run_turn(sid, "yes", None, "typed")
    assert t("cross_same_account", Language.EN) in r.agent_text
    assert r.state is AgentState.FILLING and r.current_field == "beneficiary_account_no"
    assert "beneficiary_account_no" not in engine.get(sid).values
    assert any(u.field_id == "beneficiary_account_no" and u.value is None for u in r.form_updates)


def test_a_wrong_ifsc_for_the_bank_is_said_after_its_yes() -> None:
    engine = _engine()
    sid = _at(
        engine,
        "bob_neft_rtgs_slip",
        "neft_transfer",
        {
            "sender_name": "RAMESH PATEL", "sender_account_no": "123456789012",
            "beneficiary_name": "SITA PATEL", "beneficiary_bank": "STATE BANK OF INDIA",
            "beneficiary_branch": "ANAND",
        },
    )
    engine.run_turn(sid, "HDFC0001234", None, "typed")
    r = engine.run_turn(sid, "yes", None, "typed")
    assert t("cross_ifsc_bank_mismatch", Language.EN) in r.agent_text
    assert engine.get(sid).values["beneficiary_ifsc"] == "HDFC0001234"


def test_the_types_the_checks_rely_on_exist_in_the_bundled_forms(bob, neft) -> None:
    assert bob.fieldmap.get("address_pincode").type is FieldType.PINCODE
    assert bob.fieldmap.get("city_state") is not None and bob.fieldmap.get("perm_city_state") is not None
    assert neft.fieldmap.get("beneficiary_ifsc").type is FieldType.IFSC
    assert neft.fieldmap.get("beneficiary_bank") is not None
