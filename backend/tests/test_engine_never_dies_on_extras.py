"""Counters, the checklist and sending are extras: when one of them breaks, the turn must still be answered.

These paths swallow the error and log its type. They once referred to a
logger that was never defined, so the first real failure would have killed the
turn with a NameError. Each test breaks one extra on purpose.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms.models import AgentState, Language
from app.forms.pack import load_all

TODAY = dt.date(2026, 11, 29)
ANSWERS = ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes"]


@pytest.fixture
def engine(mock_packs) -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)


def _boom(*args, **kwargs):
    raise RuntimeError("broken on purpose")


def test_a_broken_box_counter_does_not_stop_an_answer(engine, monkeypatch) -> None:
    monkeypatch.setattr(engine.store, "bump_field", _boom)
    sid = engine.create_session(language=Language.EN).session_id
    engine.run_turn(sid, "yes", None, "typed")
    reply = engine.run_turn(sid, "Ramesh Patel", None, "typed")
    assert reply.needs_confirm and reply.current_field == "full_name"


def test_a_broken_impact_counter_does_not_stop_the_final_yes(engine, monkeypatch) -> None:
    monkeypatch.setattr(engine.store, "record_stat", _boom)
    sid = engine.create_session(language=Language.EN).session_id
    for text in ANSWERS:
        engine.run_turn(sid, text, None, "typed")
    reply = engine.run_turn(sid, "yes, make the form", None, "typed")
    assert reply.state is AgentState.RENDER_PDF and engine.get(sid).confirmed
    # And a scam warning is still given when its counter is broken.
    other = engine.create_session(language=Language.EN).session_id
    engine.run_turn(other, "yes", None, "typed")
    assert "1930" in engine.run_turn(other, "OTP", None, "typed").agent_text


def test_a_broken_checklist_only_drops_its_sentence(engine, monkeypatch) -> None:
    from app.forms import preflight

    monkeypatch.setattr(preflight, "run", _boom)
    sid = engine.create_session(language=Language.EN).session_id
    reply = None
    for text in ANSWERS:
        reply = engine.run_turn(sid, text, None, "typed")
    assert reply.state is AgentState.FINAL_CONFIRM
    assert "Shall I make the form now?" in reply.agent_text and "checks" not in reply.agent_text


def test_a_notifier_that_raises_leaves_the_download(engine) -> None:
    class Broken:
        def any_ready(self) -> bool:
            return True

        def channels(self) -> dict[str, bool]:
            return {"whatsapp": True, "email": False}

        def send(self, *args, **kwargs):
            raise RuntimeError("broken on purpose")

    engine.notifier = Broken()
    sid = engine.create_session(language=Language.EN).session_id
    for text in [*ANSWERS, "yes, make the form"]:
        reply = engine.run_turn(sid, text, None, "typed")
    assert reply.state is AgentState.DELIVER
    reply = engine.run_turn(sid, "yes", None, "typed")
    assert reply.state is AgentState.RENDER_PDF
    assert "could not be sent" in reply.agent_text


def test_a_second_form_in_one_session_is_counted_on_its_own(engine) -> None:
    sid = engine.create_session(language=Language.EN).session_id
    for text in [*ANSWERS, "yes, make the form"]:
        engine.run_turn(sid, text, None, "typed")
    assert engine.get(sid).counted is True
    engine.run_turn(sid, "change form", None, "typed")
    assert engine.get(sid).counted is False
    for text in ANSWERS[1:]:  # The consent stays; the form is filled again.
        engine.run_turn(sid, text, None, "typed")
    engine.run_turn(sid, "yes, make the form", None, "typed")
    done = [row for row in engine.store.stat_rows() if row[1] == "form_completed"]
    assert len(done) == 2
