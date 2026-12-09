"""An answer given as a sentence, and a question that says its choices.

People answer a question the way they talk: "મારી અટક પટેલ છે", "મહિને દસ
હજાર મળે છે". The form wants PATEL and the amount for a year. And a box with
fixed choices was asked bare ("marital status?"), the choices said only after
a wrong answer.

Checked on the live application on 9 December 2026 with 22 such answers:
before, the surname sentence printed "MARI ATAK PATEL" and the monthly amount
went in as the yearly one.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from app.agent.assist import only_words_of
from app.agent.extract import clean_name_text, extract
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms.models import Language
from app.forms.pack import PACKS_DIR, load_all

ACCOUNT_FORM = json.loads(
    (Path(__file__).parent / "conversations" / "01_bob_savings_adult_explicit.json").read_text(encoding="utf-8")
)
YES = "હા"
TODAY = dt.date(2026, 12, 2)


@pytest.fixture(scope="module")
def registry() -> Any:
    return load_all(PACKS_DIR)


def _reach(registry: Any, box: str, assist: Any = None) -> tuple[Any, str, Any]:
    """The account opening form, answered until ``box`` is asked. Returns the question too."""
    engine = ConversationEngine(
        SessionStore(":memory:"), registry, today=lambda: TODAY, confirm_mode=ACCOUNT_FORM["confirm_mode"], assist=assist
    )
    sid = engine.create_session(ACCOUNT_FORM["form_id"], ACCOUNT_FORM["service_id"], Language.GU).session_id
    reply = engine.run_turn(sid, YES, None, "typed")
    for n in range(12):
        if reply.state.value == "FILLING":
            break
        reply = engine.run_turn(sid, "ગામ" if n == 0 else YES, None, "typed")
    for _ in range(160):
        if reply.current_field == box and not reply.needs_confirm:
            return engine, sid, reply
        answer = YES if reply.needs_confirm or not reply.current_field else str(ACCOUNT_FORM["answers"][reply.current_field])
        reply = engine.run_turn(sid, answer, None, "typed")
    raise AssertionError(f"the conversation never reached {box}")


def _held(engine: Any, sid: str, box: str) -> Any:
    session = engine.get(sid)
    return session.pending.value if session.pending is not None and session.pending.field_id == box else None


# --- whose name it is, is not the name -------------------------------------------------


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("મારી અટક પટેલ છે", "પટેલ"),
        ("અટક શાહ", "શાહ"),
        ("મારા પિતાનું નામ મહેશભાઈ છે", "મહેશભાઈ"),
        ("પિતાજીનું નામ મહેશ", "મહેશ"),
        ("મારી માતાનું નામ સીતાબેન છે", "સીતાબેન"),
        ("मेरे पिता का नाम महेश है", "महेश"),
        ("मेरा उपनाम पटेल है", "पटेल"),
        ("माझे आडनाव देशपांडे आहे", "देशपांडे"),
        ("my father's name is Mahesh", "mahesh"),
        ("surname Patel", "patel"),
        # what already worked must still work
        ("મારું નામ રમેશ પટેલ છે", "રમેશ પટેલ"),
        ("જી, મારું નામ રમેશ છે", "રમેશ"),
        ("રમેશભાઈ મહેશભાઈ પટેલ", "રમેશભાઈ મહેશભાઈ પટેલ"),
    ],
)
def test_the_name_is_what_follows_the_word_for_name(said: str, name: str) -> None:
    assert clean_name_text(said) == name


@pytest.mark.parametrize("said", ["નામ", "મારું નામ છે", "અટક"])
def test_a_sentence_with_no_name_after_the_label_is_not_emptied(said: str) -> None:
    """Nothing follows that could be a name: the words are left for the reader to refuse or ask about."""
    assert clean_name_text(said) != ""


def test_a_surname_said_as_a_sentence_prints_the_surname(registry: Any) -> None:
    engine, sid, _ = _reach(registry, "applicant_last_name")
    reply = engine.run_turn(sid, "મારી અટક પટેલ છે", None, "typed")
    assert _held(engine, sid, "applicant_last_name") == "PATEL"
    assert "PATEL" in reply.agent_text and "MARI" not in reply.agent_text


# --- an amount for a month where the form asks for a year -------------------------------


@pytest.mark.parametrize(
    ("said", "yearly"),
    [("મહિને દસ હજાર મળે છે", 120_000), ("દર મહિને પંદર હજાર", 180_000), ("ten thousand per month", 120_000), ("महीने के बीस हजार", 240_000)],
)
def test_a_monthly_amount_becomes_the_yearly_one_and_the_agent_says_so(registry: Any, said: str, yearly: int) -> None:
    engine, sid, _ = _reach(registry, "annual_income")
    reply = engine.run_turn(sid, said, None, "typed")
    assert _held(engine, sid, "annual_income") == yearly
    assert reply.needs_confirm  # never written without a yes
    # "... multiplied by twelve", in the language the customer answered in
    assert any(twelve in reply.agent_text for twelve in ("બાર", "बारह", "बारा", "twelve"))


def test_an_amount_for_the_year_is_left_as_it_is(registry: Any) -> None:
    engine, sid, _ = _reach(registry, "annual_income")
    reply = engine.run_turn(sid, "વર્ષે લગભગ દોઢ લાખ રૂપિયા કમાઉં છું", None, "typed")
    assert _held(engine, sid, "annual_income") == 150_000
    assert "બાર" not in reply.agent_text


def test_a_month_in_a_box_that_is_not_for_a_year_changes_nothing(registry: Any) -> None:
    """The transfer slip's amount is the money to send: "this month's ten thousand" is ten thousand."""
    amount = registry.get("bob_neft_rtgs_slip").fieldmap.get("amount")
    got = extract(amount, "આ મહિને દસ હજાર મોકલવા છે", values={}, today=TODAY)
    assert got.ok and got.value == 10_000 and got.warning is None


# --- the choices are said with the question --------------------------------------------


def test_a_question_with_fixed_choices_says_them(registry: Any) -> None:
    _, _, question = _reach(registry, "marital_status")
    assert "અપરિણીત" in question.agent_text and "પરિણીત" in question.agent_text
    _, _, question = _reach(registry, "gender")
    assert "પુરુષ" in question.agent_text and "સ્ત્રી" in question.agent_text


def test_a_question_without_choices_is_asked_as_before(registry: Any) -> None:
    _, _, question = _reach(registry, "mobile")
    assert ":" not in question.agent_text


# --- the model picks a name out of a sentence, and may not put one in --------------------


def test_the_model_picks_the_name_out_of_a_sentence_the_rules_took_whole(registry: Any) -> None:
    engine, sid, _ = _reach(registry, "father_first_name", assist=lambda field, text, language: "મહેશભાઈ")
    engine.run_turn(sid, "મારા પિતા મહેશભાઈ છે", None, "typed")
    assert _held(engine, sid, "father_first_name") == "MAHESHBHAI"


def test_the_model_may_not_give_a_name_the_customer_did_not_say(registry: Any) -> None:
    engine, sid, _ = _reach(registry, "father_first_name", assist=lambda field, text, language: "સુરેશભાઈ")
    engine.run_turn(sid, "મારા પિતા મહેશભાઈ છે", None, "typed")
    assert _held(engine, sid, "father_first_name") != "SURESHBHAI"


def test_a_plain_name_never_goes_to_the_model(registry: Any) -> None:
    asked: list[str] = []

    def assist(field: Any, text: str, language: Any) -> str | None:
        asked.append(text)
        return None

    engine, sid, _ = _reach(registry, "father_first_name", assist=assist)
    asked.clear()
    engine.run_turn(sid, "મહેશભાઈ", None, "typed")
    assert asked == [] and _held(engine, sid, "father_first_name") == "MAHESHBHAI"


def test_only_words_of_lets_words_out_and_none_in() -> None:
    assert only_words_of("મહેશભાઈ", "મારા પિતા મહેશભાઈ છે")
    assert only_words_of("રમેશ પટેલ", "હું રમેશ, અટક પટેલ")
    assert not only_words_of("મહેશભાઈ પટેલ", "મારા પિતા મહેશભાઈ છે")
    assert not only_words_of("", "મારા પિતા મહેશભાઈ છે")


# --- "go back", on every channel ---------------------------------------------------------------


def test_go_back_is_understood_in_the_customers_own_words() -> None:
    from app.agent.intents import IntentKind, detect_intent

    for said in ("પાછા", "પાછા જાઓ", "આની પહેલા શું પૂછ્યું તું", "આની પહેલાનો પ્રશ્ન શું હતો", "પાછળનો સવાલ પાછો પૂછો",
                 "પહેલો સવાલ શું હતો", "पिछला सवाल", "go back", "what was the previous question"):
        assert detect_intent(said, [], answering=True).kind is IntentKind.GO_BACK, said
    for said in ("હનુમાન મંદિર પાછળ સ્ટેશન રોડ રાજકોટ", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991"):
        assert detect_intent(said, [], answering=True).kind is not IntentKind.GO_BACK, said
    for said in ("પાછું બોલો", "રિપીટ કરો", "ફરીથી કહો"):
        assert detect_intent(said, [], answering=True).kind is IntentKind.REPEAT, said

