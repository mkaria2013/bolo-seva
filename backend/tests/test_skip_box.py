"""F-5: "I don't have it" and "ask me later". A customer is never stuck on one box."""

from __future__ import annotations

import datetime as dt
import io

import pytest
from pypdf import PdfReader

from app.agent import intents
from app.agent.intents import IntentKind
from app.agent.orchestrator import ConversationEngine
from app.agent.strings import t
from app.db.store import SessionStore
from app.forms import preflight, render, verify_qr
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all

TODAY = dt.date(2026, 11, 29)


@pytest.fixture
def engine(mock_packs) -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)


def talk(engine: ConversationEngine, sid: str, *texts: str):
    r = None
    for text in texts:
        r = engine.run_turn(sid, text, None, "typed")
    return r


def start(engine: ConversationEngine) -> str:
    sid = engine.create_session(language=Language.EN).session_id
    talk(engine, sid, "yes", "Ramesh Patel", "yes")
    return sid


# --- the words ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["નથી", "મારી પાસે નથી", "યાદ નથી", "नहीं है", "मेरे पास नहीं", "याद नहीं", "don't have", "I don't have it", "dont remember"],
)
def test_words_for_i_do_not_have_it(text: str) -> None:
    assert intents.skip_intent(text) is IntentKind.DONT_HAVE


@pytest.mark.parametrize("text", ["પછી", "પછી પૂછો", "बाद में", "later", "ask me later", "skip this", "not now"])
def test_words_for_ask_me_later(text: str) -> None:
    assert intents.skip_intent(text) is IntentKind.LATER


@pytest.mark.parametrize(
    "text",
    [
        "12 Gandhi Road, Anand", "Ramesh Patel", "9876543210", "17/04/1991", "હા",
        "Next to the temple, later lane, house 4",  # "later" inside an address
        "ગામ નથી મોટું, રસ્તા પછી મંદિર પાસે ઘર",  # a long answer that happens to hold the words
    ],
)
def test_real_answers_are_not_taken_for_a_skip(text: str) -> None:
    assert intents.skip_intent(text) is None


# --- later ---------------------------------------------------------------------------


def test_later_moves_the_box_to_the_end(engine) -> None:
    sid = start(engine)
    r = talk(engine, sid, "later")
    assert r.current_field == "gender"  # The date of birth waits.
    assert t("skip_later", Language.EN, label="Date of birth") in r.agent_text or "later" in r.agent_text
    assert engine.get(sid).deferred == ["dob"]
    r = talk(engine, sid, "male", "yes", "9876543210", "yes")
    assert r.state is AgentState.FILLING and r.current_field == "dob"  # Asked again once the rest is done.
    r = talk(engine, sid, "17/04/1991", "yes")
    assert r.state is AgentState.SECTION_READ_BACK
    assert engine.get(sid).deferred == []


# --- no value at all -------------------------------------------------------------------


def test_a_box_with_no_answer_the_second_time_is_left_empty_and_the_form_still_prints(client) -> None:
    def say(sid: str, text: str) -> dict:
        return client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()

    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    for text in ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes"]:
        body = say(sid, text)
    assert body["current_field"] == "mobile"
    body = say(sid, "I don't have it")  # The last box: "later" would ask it again at once.
    assert body["state"] == "SECTION_READ_BACK"
    assert "Write it by hand at the bank" in body["agent_text"]
    assert "Mobile" not in body["agent_text"].split("The form says:")[1]  # Not read back: it has no value.
    state = client.app.state.engine.get(sid)
    assert state.blank_by_choice == ["mobile"] and "mobile" not in state.values

    for text in ["yes", "yes, make the form"]:
        body = say(sid, text)
    assert body["state"] == "RENDER_PDF"
    pdf = client.post(f"/api/sessions/{sid}/render", json={})
    assert pdf.status_code == 200
    sheet = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert "You left 1 box(es) empty" in sheet and "Write them by hand at the bank" in sheet

    check = client.get(f"/api/sessions/{sid}/render/preflight").json()
    by_id = {c["id"]: c for c in check["checks"]}
    assert by_id["left_blank"]["status"] == "warn" and by_id["left_blank"]["count"] == 1
    assert by_id["required_filled"]["status"] == "pass" and by_id["required_filled"]["count"] == 3


def test_later_twice_also_leaves_the_box_empty(engine) -> None:
    sid = start(engine)
    talk(engine, sid, "later", "male", "yes", "9876543210", "yes")
    r = talk(engine, sid, "later")
    assert r.state is AgentState.SECTION_READ_BACK
    assert engine.get(sid).blank_by_choice == ["dob"]


def test_a_box_left_empty_can_still_be_filled_by_naming_it(engine) -> None:
    sid = start(engine)
    talk(engine, sid, "later", "male", "yes", "9876543210", "yes", "don't have")
    r = talk(engine, sid, "change the date of birth")
    assert r.current_field == "dob" and r.state is AgentState.FILLING
    assert engine.get(sid).blank_by_choice == []
    talk(engine, sid, "17/04/1991", "yes")
    assert engine.get(sid).values["dob"] == "1991-04-17"


def test_an_optional_box_the_customer_added_is_simply_dropped(mock_packs) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)
    sid = engine.create_session("bob_aof_individual", "savings_regular", Language.EN).session_id
    state = engine.get(sid)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.extra_fields = ["email"]
    from app import demo_seed
    from app.agent.planner import plan

    pack = engine.packs.get("bob_aof_individual")
    for field_id in plan(pack, "savings_regular", {}, TODAY).required:
        state.values[field_id] = demo_seed.sample_value(pack.fieldmap.get(field_id))
    engine.store.save(state)
    r = engine.run_turn(sid, "hmm", None, "typed")
    assert r.current_field == "email"
    r = engine.run_turn(sid, "I don't have it", None, "typed")
    after = engine.get(sid)
    assert "email" not in after.extra_fields and after.blank_by_choice == [] and after.deferred == []
    assert r.current_field != "email"


def test_a_yes_or_no_box_takes_no_as_its_answer(engine) -> None:
    """The gender question is a choice: "skip" words there are an answer or an error, never a skip."""
    sid = start(engine)
    talk(engine, sid, "17/04/1991", "yes")
    r = talk(engine, sid, "later")
    assert r.current_field == "gender"
    assert engine.get(sid).deferred == []


def test_a_new_form_forgets_what_was_put_off(engine) -> None:
    sid = start(engine)
    talk(engine, sid, "later")
    state = engine.get(sid)
    state.blank_by_choice = ["mobile"]
    engine._reset_form_progress(state)
    assert state.deferred == [] and state.blank_by_choice == []


def test_the_builder_and_the_qr_agree_with_the_conversation_about_what_is_required(client) -> None:
    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    for text in ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "don't have", "yes", "yes, make the form"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    app = client.app
    built = render.build_filled_pdf(
        app.state.engine, app.state.packs, app.state.settings, sid, signing_key=verify_qr.load_key(None)
    )
    assert "mobile" not in built.values or not built.values["mobile"]
    assert built.warnings >= 1


def test_the_warning_names_the_boxes_by_their_labels_only() -> None:
    from app.forms.pack import load_pack

    pack = load_pack(PACKS_DIR / "mock_demo_form")
    values = {"full_name": "RAMESH PATEL", "dob": "1991-04-17", "gender": "M"}
    report = preflight.run(pack, values, required_ids=["full_name", "dob", "gender"], confirmed=True, left_blank=["mobile"])
    assert report.ok
    message = next(f.message for f in report.warnings if f.code == "left_blank")
    assert "1 box(es)" in message and "RAMESH" not in message
