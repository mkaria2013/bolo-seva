"""A rule may refuse a form: a person outside a scheme's limits gets no form, and a way back."""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent import planner
from app.agent.orchestrator import ConversationEngine
from app.agent.strings import t
from app.db.store import SessionStore
from app.forms import render
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, RULE_VERBS, load_all, load_pack

TODAY = dt.date(2026, 12, 2)
PACK = "bob_pmjjby_consent"


@pytest.fixture(scope="module")
def pack():
    return load_pack(PACKS_DIR / PACK)


@pytest.fixture
def engine() -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def _service(pack) -> str:
    return next(iter(pack.services))


def test_refuse_is_a_known_rule_verb() -> None:
    assert "refuse" in RULE_VERBS


def test_inside_the_age_limits_the_plan_is_not_refused(pack) -> None:
    p = planner.plan(pack, _service(pack), {"dob": "1991-04-17"}, TODAY)
    assert p.refused is False and len(p.required) > 5


def test_outside_the_age_limits_the_plan_is_refused_and_offers_nothing_more(pack) -> None:
    p = planner.plan(pack, _service(pack), {"dob": "1950-01-01"}, TODAY)
    assert p.refused is True
    assert p.required == ["dob"]
    # A blocked box is not offered as an extra either ("anything else to add?").
    assert not set(p.optional) & set(p.blocked)
    assert p.optional == []


def test_a_person_outside_the_limits_gets_no_form_and_can_correct_the_date(engine, pack) -> None:
    sid = engine.create_session(PACK, _service(pack), Language.EN).session_id
    r = engine.run_turn(sid, "yes", None, "typed")
    # First the scheme's facts, with their own question: an insurance is joined, not "opened".
    assert r.state is AgentState.EXPLAIN_PRODUCT
    assert t("scheme_decide_ask", Language.EN) in r.agent_text and "open this account" not in r.agent_text
    engine.run_turn(sid, "yes", None, "typed")
    engine.run_turn(sid, "01/01/1950", None, "typed")
    r = engine.run_turn(sid, "yes", None, "typed")
    assert r.state is AgentState.EXPLAIN_REQUIREMENTS and not r.needs_confirm
    assert t("scheme_age_outside", Language.EN) in r.agent_text
    assert t("not_eligible_stop", Language.EN) in r.agent_text

    # Saying yes, or anything else, never produces a form.
    for words in ("yes", "yes, make the form", "hmm"):
        r = engine.run_turn(sid, words, None, "typed")
        assert r.state is AgentState.EXPLAIN_REQUIREMENTS
    state = engine.get(sid)
    assert not state.confirmed and not state.read_back_ok
    from app.config import Settings

    with pytest.raises(render.RenderRefused):
        render.build_filled_pdf(engine, engine.packs, Settings.from_env({}), sid)

    # "No": only one answer was given, so that is the one to correct.
    r = engine.run_turn(sid, "no", None, "typed")
    assert r.state is AgentState.FILLING and r.current_field == "dob"
    engine.run_turn(sid, "17/04/1991", None, "typed")
    r = engine.run_turn(sid, "yes", None, "typed")
    assert r.state is AgentState.FILLING and r.current_field != "dob"
    assert engine.session_plan(sid).refused is False


def test_another_form_can_be_chosen_from_the_refusal(engine, pack) -> None:
    sid = engine.create_session(PACK, _service(pack), Language.EN).session_id
    for words in ("yes", "yes", "01/01/1950", "yes"):  # consent, "fill this scheme's form?", the date, its yes
        engine.run_turn(sid, words, None, "typed")
    r = engine.run_turn(sid, "change form", None, "typed")
    assert r.state in {AgentState.BANK_PICK, AgentState.SERVICE_PICK}
    assert engine.get(sid).values == {}


def test_forms_without_such_a_rule_are_unchanged() -> None:
    bob = load_pack(PACKS_DIR / "bob_aof_individual")
    for dob in ("1991-04-17", "2015-04-17", "1930-01-01"):
        assert planner.plan(bob, "savings_regular", {"dob": dob}, TODAY).refused is False
