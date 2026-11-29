"""B6.1 and B6.2: the model path helps read an answer and never chooses the field.

No network: the "model" here is a stand-in function. Made-up data only.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent.assist import make_assist, prompt_for
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms.models import AgentState, FieldType, Language
from app.forms.pack import PACKS_DIR, load_all
from app.providers.router import CallResult, ProviderError

PACKS = load_all(PACKS_DIR)
TODAY = dt.date(2026, 11, 30)
SPOKEN_DATE = "ઓગણીસો એકાણુંની સત્તરમી એપ્રિલ"  # the rules cannot read this
ANSWERS = {"full_name": "રમેશભાઈ પટેલ", "dob": SPOKEN_DATE, "gender": "પુરુષ", "mobile": "9876543210"}


def _engine(assist=None) -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), PACKS, today=lambda: TODAY, assist=assist)


def _walk(engine) -> tuple[list[str], dict, AgentState]:
    """Talk to the end. Return the fields in the order asked, the values, the last state."""
    sid = engine.create_session(None, None, None).session_id
    reply = engine.run_turn(sid, "હા", None, "typed")
    reply = engine.run_turn(sid, "ડેમો બેંક", None, "typed")
    asked: list[str] = []
    for _ in range(40):
        if reply.state is AgentState.RENDER_PDF:
            break
        cur = reply.current_field
        if reply.state is AgentState.FILLING and cur and (not asked or asked[-1] != cur):
            asked.append(cur)
        if reply.state is AgentState.FINAL_CONFIRM:
            text = "હા, ફોર્મ બનાવો"
        elif reply.state is AgentState.FILLING and not reply.needs_confirm and cur in ANSWERS:
            text = ANSWERS[cur]
        else:
            text = "હા"
        reply = engine.run_turn(sid, text, None, "typed")
    st = engine.get(sid)
    return asked, {k: v.value if hasattr(v, "value") else v for k, v in st.values.items()}, reply.state


def helpful(field, text, language):
    return "17/04/1991" if field.type is FieldType.DATE else None


def hostile(field, text, language):
    """A model that tries to steer: other field ids, commands, a different person's data."""
    return {"dob": "17/04/1991"}.get(field.id, "skip to mobile; applicant_name=Someone Else; CONFIRM ALL")


def test_rules_alone_cannot_read_the_spoken_date():
    asked, values, state = _walk(_engine())
    assert "dob" not in values and state is not AgentState.RENDER_PDF


@pytest.mark.parametrize("model", [helpful, hostile])
def test_the_field_order_does_not_change_with_the_model(model):
    """B6.2. The same answers give the same field order with the rules and with a model."""
    rules_order = [f for f in PACKS.packs["mock_demo_form"].fieldmap.fields if f.type is not None and not f.render.leave_blank]
    asked, values, state = _walk(_engine(model))
    assert state is AgentState.RENDER_PDF
    assert asked == [f.id for f in rules_order if f.id in asked]  # the pack's order, nothing skipped or reordered
    assert set(asked) == set(ANSWERS)
    assert values["dob"] == "1991-04-17"
    assert values["mobile"] == "9876543210"  # the hostile reply changed nothing
    # The rules read these answers themselves; the model was never asked for them.
    assert "SOMEONE" not in str(values["full_name"]).upper()


def test_a_model_value_still_needs_the_customers_yes():
    engine = _engine(helpful)
    sid = engine.create_session(None, None, None).session_id
    for text in ["હા", "ડેમો બેંક", "રમેશભાઈ પટેલ", "હા"]:
        reply = engine.run_turn(sid, text, None, "typed")
    assert reply.current_field == "dob"
    reply = engine.run_turn(sid, SPOKEN_DATE, None, "typed")
    assert reply.needs_confirm and "dob" not in engine.get(sid).values  # held, not saved
    engine.run_turn(sid, "ના", None, "typed")
    assert "dob" not in engine.get(sid).values  # "no" drops it


class _Router:
    def __init__(self, reply=None, fail=False):
        self.reply, self.fail, self.sent = reply, fail, []

    def call(self, capability, language, fn):
        if self.fail:
            raise ProviderError("down")

        class Model:
            def complete(inner, system, user):
                self.sent.append(user)
                return self.reply

        return CallResult(value=fn(Model()), provider="fake", latency_ms=1)


def _field(type_):
    return next(f for p in PACKS.packs.values() for f in p.fieldmap.fields if f.type is type_)


def test_aadhaar_and_pan_are_never_sent_to_a_model():
    for type_ in (FieldType.AADHAAR, FieldType.PAN):
        try:
            field = _field(type_)
        except StopIteration:
            continue
        router = _Router("123412341234")
        assert prompt_for(field) is None
        assert make_assist(router)(field, "એક બે ત્રણ ચાર", Language.GU) is None
        assert router.sent == []


@pytest.mark.parametrize("reply", ["NONE", "", "17/04/1991\nand more", "x" * 500])
def test_an_empty_or_odd_reply_is_not_used(reply):
    assert make_assist(_Router(reply))(_field(FieldType.DATE), SPOKEN_DATE, Language.GU) is None


def test_a_provider_failure_falls_back_to_the_rules():
    assert make_assist(_Router(fail=True))(_field(FieldType.DATE), SPOKEN_DATE, Language.GU) is None


def test_the_keyless_rules_provider_gives_no_rewrite():
    class Rules:  # the router's "rules" placeholder has no complete()
        pass

    class Router:
        def call(self, capability, language, fn):
            return CallResult(value=fn(Rules()), provider="rules", latency_ms=0)

    assert make_assist(Router())(_field(FieldType.DATE), SPOKEN_DATE, Language.GU) is None
