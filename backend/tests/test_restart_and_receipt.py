"""B2: changing the form starts clean. N9: what to carry. N10: the consent receipt."""

from __future__ import annotations

import datetime as dt
import io

from pypdf import PdfReader

from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms import cover
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)


def _engine() -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def _bob_session(engine: ConversationEngine, language: Language = Language.EN) -> str:
    return engine.create_session(
        form_id="bob_aof_individual", service_id="savings_regular", language=language
    ).session_id


# --- B2: a new form starts clean -------------------------------------------------


def test_change_form_forgets_everything_that_belonged_to_the_old_form() -> None:
    engine = _engine()
    sid = _bob_session(engine)
    state = engine.get(sid)
    state.consent = True
    # What a half-done conversation on the first form leaves behind.
    state.product_stage = "done"
    state.area = "rural"
    state.optional_done = True
    state.extra_fields = ["email"]
    state.copied_from = {"perm_line_1": "address_line_1"}
    state.said = ["minor_account_explain"]
    state.name_noes = {"applicant_first_name": 2}
    state.last_heard = {"applicant_first_name": "RAMES"}
    state.spelling_for = "applicant_first_name"
    state.values = {"applicant_first_name": "RAMESH", "perm_line_1": "X"}
    state.read_ok = ["applicant_first_name"]
    state.explained = True
    engine.store.save(state)

    r = engine.run_turn(sid, "change form", None, "typed")
    after = engine.get(sid)
    assert r.state in {AgentState.BANK_PICK, AgentState.SERVICE_PICK}
    assert after.form_id is None and after.service_id is None
    assert after.product_stage is None and after.area is None
    assert after.optional_done is False and after.extra_fields == []
    assert after.copied_from == {} and after.said == []
    assert after.name_noes == {} and after.last_heard == {} and after.spelling_for is None
    assert after.values == {} and after.read_ok == [] and after.explained is False
    assert after.consent is True  # The consent belongs to the customer, not to the form.


def test_declining_the_explained_account_also_starts_clean() -> None:
    engine = _engine()
    sid = _bob_session(engine)
    state = engine.get(sid)
    state.consent = True
    state.product_stage = "decide"
    state.extra_fields = ["email"]
    state.optional_done = True
    state.copied_from = {"perm_line_1": "address_line_1"}
    engine.store.save(state)
    engine.run_turn(sid, "no", None, "typed")
    after = engine.get(sid)
    assert after.form_id is None and after.bank_code == "BARB"
    assert after.extra_fields == [] and after.optional_done is False and after.copied_from == {}


# --- N9: what to carry -------------------------------------------------------------


def test_the_savings_account_lists_what_to_carry_in_three_languages() -> None:
    bob = load_pack(PACKS_DIR / "bob_aof_individual")
    adult = bob.services["savings_regular"].documents
    minor = bob.services["savings_minor_guardian"].documents
    assert len(adult) == 3 and len(minor) == 4
    for doc in [*adult, *minor]:
        assert doc.en and doc.gu and doc.hi
    assert any("guardian" in d.en.lower() for d in minor)
    assert not any("guardian" in d.en.lower() for d in adult)


def test_the_agent_says_what_to_carry_after_the_final_yes() -> None:
    from app import demo_seed
    from app.agent.planner import plan

    engine = _engine()
    sid = _bob_session(engine, Language.GU)
    state = engine.get(sid)
    pack = engine.packs.get("bob_aof_individual")
    required = plan(pack, "savings_regular", {}, TODAY).required
    for field_id in required:
        state.values[field_id] = demo_seed.sample_value(pack.fieldmap.get(field_id))
    state.consent = state.explained = state.optional_done = True
    state.product_stage = "done"
    state.read_ok = list(required)
    state.read_back_ok = True
    engine.store.save(state)
    r = engine.run_turn(sid, "હા, ફોર્મ બનાવો", None, "typed")
    assert r.state is AgentState.RENDER_PDF
    assert "બેંકમાં સાથે લઈ જાઓ" in r.agent_text
    assert "આધાર કાર્ડ" in r.agent_text and "ફોટા" in r.agent_text


def test_a_form_with_no_list_says_nothing_about_documents(client) -> None:
    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    body = {}
    answers = ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes"]
    for text in [*answers, "yes, make the form"]:
        body = client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
    assert body["state"] == "RENDER_PDF"
    assert "Take these to the bank" not in body["agent_text"]


# --- N10: the consent receipt --------------------------------------------------------


def test_the_receipt_says_what_was_agreed_and_how_long_it_is_kept() -> None:
    at = dt.datetime(2026, 12, 2, 5, 0, tzinfo=dt.timezone.utc)  # 10:30 in India.
    text = " ".join(cover.consent_receipt("abc123", at, 21, 12.0))
    assert "02 December 2026 at 10:30 IST" in text
    assert "21 answer(s)" in text
    assert "at most 12 hours" in text
    assert "next customer" in text
    assert "DPDP Act 2023" in text and "not a certification" in text
    assert "abc123" not in text  # The receipt number is a hash, never the session id.


def test_the_receipt_number_is_stable_and_differs_between_sessions() -> None:
    at = dt.datetime(2026, 12, 2, 5, 0, tzinfo=dt.timezone.utc)
    one = cover.consent_receipt("abc", at, 1, 12.0)[-1]
    assert one == cover.consent_receipt("abc", at, 1, 12.0)[-1]
    assert one != cover.consent_receipt("abd", at, 1, 12.0)[-1]


def test_the_summary_sheet_carries_the_documents_and_the_receipt(keyless_settings) -> None:
    from app import demo_seed
    from app.main import create_app

    # An English customer: a Gujarati one gets the list in Gujarati where the machine has
    # the font, and in English where it has not, so the words below would depend on the machine.
    _, pdf = demo_seed.seed(create_app(settings=keyless_settings), language="en-IN")
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 1 + 20 + 1  # One summary sheet: the form keeps its page numbers.
    sheet = pages[0].extract_text()
    assert "Carry these documents to the branch" in sheet
    assert "Form 60" in sheet and "passport-size photos" in sheet
    assert "The branch may ask for more" in sheet
    last = pages[-1].extract_text()
    assert "BRANCH VERIFY" in last and "Checked before printing" in last
    assert "Your consent and your data" in last
    assert "Receipt no." in last and "at most 12 hours" in last


# --- deleting a session now -----------------------------------------------------------


def test_a_session_can_be_deleted_now_and_twice(client) -> None:
    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    client.post(f"/api/sessions/{sid}/turn", json={"text": "yes", "source": "typed"})
    assert client.get(f"/api/sessions/{sid}").status_code == 200
    assert client.delete(f"/api/sessions/{sid}").status_code == 204
    assert client.get(f"/api/sessions/{sid}").status_code == 404
    assert client.delete(f"/api/sessions/{sid}").status_code == 204  # Already gone: still fine.
