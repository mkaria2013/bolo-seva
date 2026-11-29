"""Conditions, the planner and the state machine (B2.5, B2.6), on the mock pack."""

from __future__ import annotations

import datetime as dt
import shutil
import json
from pathlib import Path

import pytest

from app.agent.conditions import ConditionError, check_syntax, evaluate, field_names
from app.agent.planner import plan
from app.agent.state_machine import next_step
from app.db.models import PendingValue, SessionState
from app.forms.models import AgentState
from app.forms.pack import PACKS_DIR, load_pack

TODAY = dt.date(2026, 11, 29)
MOCK = load_pack(PACKS_DIR / "mock_demo_form")
ADULT = {"full_name": "RAMESHBHAI PATEL", "dob": "1991-04-17"}
MINOR = {"full_name": "RAMESHBHAI PATEL", "dob": "2016-06-01"}


# --- conditions --------------------------------------------------------------


@pytest.mark.parametrize(
    "expr, values, result",
    [
        ("age(dob) < 18", {"dob": "2016-06-01"}, True),
        ("age(dob) < 18", {"dob": "1991-04-17"}, False),
        ("age(dob) < 18", {}, False),  # unknown yet: the rule does not fire
        ("has_pan == true", {"has_pan": True}, True),
        ("has_pan == true", {"has_pan": False}, False),
        ("holders > 1", {"holders": 2}, True),
        ("account_type == 'minor_savings'", {"account_type": "minor_savings"}, True),
        ("holders > 1 and has_pan == false", {"holders": 2, "has_pan": False}, True),
        ("holders > 1 or has_pan == true", {"holders": 1, "has_pan": True}, True),
        ("has_pan == 1", {"has_pan": True}, False),  # a bool is not the number 1
    ],
)
def test_evaluate(expr, values, result):
    assert evaluate(expr, values, TODAY) is result


@pytest.mark.parametrize("bad", ["age(applicant.dob) < 18", "dob <", "import os", "holders >> 1"])
def test_bad_syntax_raises(bad):
    with pytest.raises(ConditionError):
        check_syntax(bad)


def test_field_names():
    assert field_names("age(dob) < 18 and has_pan == true") == {"dob", "has_pan"}


# --- planner -------------------------------------------------------------------


def test_demo_service_needs_4_of_7_fillable_fields():
    p = plan(MOCK, "demo", ADULT, TODAY)
    assert p.required == ["full_name", "dob", "gender", "mobile"]
    assert p.skipped == ["pan", "amount", "guardian_name"]
    assert "applicant_signature" not in p.required + p.skipped  # never asked, never printed


def test_minor_rule_adds_the_guardian_in_field_map_order():
    p = plan(MOCK, "demo", MINOR, TODAY)
    assert p.required == ["full_name", "dob", "gender", "mobile", "guardian_name"]
    assert p.says == ["minor_account_explain"]
    assert p.fired_rules == ["minor"]


def test_rule_does_not_fire_before_the_dob_is_known():
    assert "guardian_name" not in plan(MOCK, "demo", {}, TODAY).required


def test_next_empty_follows_plan_order():
    p = plan(MOCK, "demo", ADULT, TODAY)
    assert p.next_empty(ADULT) == "gender"
    assert p.filled_count(ADULT) == 2


def _pack_with(tmp_path: Path, services=None, rules=None):
    target = tmp_path / "pack"
    shutil.copytree(PACKS_DIR / "mock_demo_form", target)
    if services is not None:
        (target / "services.json").write_text(json.dumps(services), encoding="utf-8")
    if rules is not None:
        (target / "rules.json").write_text(json.dumps(rules), encoding="utf-8")
    return load_pack(target)


def test_ask_only_if_force_block_and_section(tmp_path: Path):
    label = {"en": "x"}
    pack = _pack_with(
        tmp_path,
        services={
            "s": {
                "label": label,
                "require": ["full_name", "dob", "pan"],
                "ask_only_if": {"pan": "age(dob) >= 18"},
                "force": {"gender": "F"},
            },
            "minor": {"label": label, "require": ["full_name", "dob", "guardian_name"]},
        },
        rules={
            "minor": {"trigger": "age(dob) < 18", "effects": ["switch_service:minor", "block:[pan, amount]"]},
            "loud": {"trigger": "age(dob) < 5", "effects": ["require_section:guardian", "note:ignored"]},
        },
    )
    adult = plan(pack, "s", ADULT, TODAY)
    assert adult.required == ["full_name", "dob", "pan"]
    assert adult.forced == {"gender": "F"}
    assert "gender" not in adult.skipped

    child = plan(pack, "s", MINOR, TODAY)
    assert child.service_id == "minor"
    assert child.required == ["full_name", "dob", "guardian_name"]
    assert "pan" in child.blocked


# --- state machine -------------------------------------------------------------


def _session(**kw) -> SessionState:
    now = dt.datetime(2026, 11, 29, tzinfo=dt.timezone.utc)
    return SessionState(session_id="s", created_at=now, updated_at=now, **kw)


def test_state_sequence():
    s = _session()
    assert next_step(s, None).state is AgentState.CONSENT
    s.consent = True
    assert next_step(s, None).state is AgentState.BANK_PICK
    s.form_id = "mock_demo_form"
    assert next_step(s, None).state is AgentState.SERVICE_PICK
    s.service_id = "demo"
    p = plan(MOCK, "demo", s.values, TODAY)
    assert (next_step(s, p).state, next_step(s, p).field_id) == (AgentState.FILLING, "full_name")
    s.values.update(ADULT | {"gender": "M", "mobile": "9876543210"})
    p = plan(MOCK, "demo", s.values, TODAY)
    assert next_step(s, p).state is AgentState.SECTION_READ_BACK
    s.read_back_ok = True
    assert next_step(s, p).state is AgentState.FINAL_CONFIRM
    s.confirmed = True
    assert next_step(s, p).state is AgentState.RENDER_PDF


def test_pending_value_keeps_its_field():
    s = _session(consent=True, form_id="mock_demo_form", service_id="demo")
    s.pending = PendingValue(field_id="dob", value="1991-04-17")
    p = plan(MOCK, "demo", s.values, TODAY)
    assert next_step(s, p).field_id == "dob"


def test_same_answers_give_the_same_field_order():
    """B6.2 in miniature: the order comes from the plan alone."""
    orders = []
    for _ in range(3):
        s = _session(consent=True, form_id="mock_demo_form", service_id="demo")
        seen = []
        answers = MINOR | {"gender": "F", "mobile": "9876543210", "guardian_name": "KANTIBHAI PATEL"}
        while True:
            step = next_step(s, plan(MOCK, "demo", s.values, TODAY))
            if step.state is not AgentState.FILLING:
                break
            seen.append(step.field_id)
            s.values[step.field_id] = answers[step.field_id]
        orders.append(seen)
    assert orders[0] == orders[1] == orders[2]
    assert orders[0] == ["full_name", "dob", "gender", "mobile", "guardian_name"]
