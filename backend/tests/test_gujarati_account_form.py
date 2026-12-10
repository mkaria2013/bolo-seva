"""The Bank of Baroda account form in its Gujarati print (F-401), as a ready pack.

The bank's file has no text layer, so every box is an absolute position that was
measured from the page pictures. These tests fill the form through the
conversation, print it, and read each printed letter's position back: a letter
outside its measured cell fails.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from typing import Any

import pypdf
import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import ConversationEngine
from app.api import upload_form
from app.db.store import SessionStore
from app.forms import filler
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all
from app.main import create_app

FORM = "bob_aof_individual_gu"
TODAY = dt.date(2026, 12, 10)
ANSWERS = {
    "applicant_first_name": "પ્રજ્ઞેશ", "applicant_last_name": "બોરડ",
    "father_first_name": "બિપિનભાઈ", "father_last_name": "બોરડ",
    "dob": "02/08/2003", "gender": "પુરુષ", "marital_status": "અપરિણીત", "mobile": "9876543210",
    "address_line_1": "બ્લોક નંબર બી 204, શ્રીજી રેસિડેન્સી, યુનિવર્સિટી રોડ, સરદાર નગર", "address_pincode": "360311",
    "comm_line_1": "હનુમાન મંદિર પાછળ, સ્ટેશન રોડ", "comm_pincode": "364001",
    "occupation": "કોમ્પ્યુટર એન્જિનિયર", "annual_income": "પાંચ લાખ",
}
# Page 1 of the form: the name row has 34 cells from x 149.8, pitch 10.88.
NAME_ROW = (149.8, 10.88, 9.8)


@pytest.fixture(scope="module")
def registry() -> Any:
    return load_all(PACKS_DIR)


def _fill(registry: Any, answers: dict[str, str] | None = None) -> tuple[ConversationEngine, str, list[str]]:
    """The whole conversation, typed in Gujarati, to the end. Returns the boxes asked."""
    answers = ANSWERS if answers is None else answers
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY, confirm_mode="tiered")
    sid = engine.create_session(FORM, "savings_regular", Language.GU).session_id
    reply, asked, text = None, [], "હા"
    for _ in range(90):
        reply = engine.run_turn(sid, text, None, "typed")
        if reply.state in (AgentState.DELIVER, AgentState.RENDER_PDF) or engine.get(sid).confirmed:
            break
        if "શાખા ક્યાં" in reply.agent_text:
            text = "શહેર"
        elif reply.state is AgentState.OPTIONAL_PICK or "બીજાં ખાના" in reply.agent_text:
            text = "ના"
        elif reply.needs_confirm or not reply.current_field:
            text = "હા"
        else:
            asked.append(reply.current_field)
            text = answers.get(reply.current_field, "નથી")
    return engine, sid, asked


def _letters(pdf: bytes, page: int) -> list[tuple[float, float, str]]:
    out: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, font, size):  # noqa: ANN001 - pypdf's visitor
        if text.strip():
            out.append((tm[4], tm[5], text.strip()))

    pypdf.PdfReader(__import__("io").BytesIO(pdf)).pages[page].extract_text(visitor_text=visit)
    return out


def _in_cell(x: float, row: tuple[float, float, float], cell: int) -> bool:
    start, pitch, width = row
    left = start + cell * pitch
    return left <= x <= left + width


# --- the pack ---------------------------------------------------------------------------


def test_the_pack_is_the_banks_own_gujarati_file(registry: Any) -> None:
    pack = registry.get(FORM)
    assert pack is not None and list(pack.services) == ["savings_regular"]
    assert hashlib.sha256(pack.pdf_path.read_bytes()).hexdigest() == pack.source.sha256
    assert pack.source.pages == 9 and not pack.source.verified


def test_the_gujarati_print_is_not_a_second_choice_in_the_spoken_menu(registry: Any) -> None:
    """Same bank, same service name: the menu would offer "બચત ખાતું, એક ધારક" twice."""
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY)
    offered = [pk.form_id for pks in engine._banks().values() for pk in pks]  # noqa: SLF001
    assert FORM not in offered and "bob_aof_individual" in offered


def test_a_value_can_print_one_piece_of_itself(registry: Any) -> None:
    pack = registry.get(FORM)
    city, state = pack.fieldmap.get("city_state"), pack.fieldmap.get("address_state")
    assert filler.format_value(city, "RAJKOT, GUJARAT")[0] == "RAJKOT"
    assert filler.format_value(state, "RAJKOT, GUJARAT")[0] == "GUJARAT"
    assert filler.format_value(state, "RAJKOT")[0] is None  # no second piece: the box stays empty


# --- the conversation and the print -----------------------------------------------------


def test_the_conversation_asks_what_the_form_has_room_for(registry: Any) -> None:
    engine, sid, asked = _fill(registry)
    assert set(asked) == set(ANSWERS)
    assert not any(a.startswith("perm_") for a in asked)  # this print has no third address
    v = engine.get(sid).values
    assert (v["applicant_first_name"], v["applicant_last_name"], v["father_first_name"]) == ("PRAGNESH", "BORAD", "BIPINBHAI")
    assert v["city_state"] == "RAJKOT, GUJARAT" and v["comm_city_state"] == "BHAVNAGAR, GUJARAT"
    assert v["relation_kind"] == "father" and v["address_kind"] == "current" and v["comm_kind"] == "letters"


def test_every_letter_lands_in_its_measured_cell(registry: Any) -> None:
    engine, sid, _ = _fill(registry)
    with TestClient(create_app(session_db=":memory:")) as client:
        client.app.state.engine = engine
        pdf = client.post(f"/api/sessions/{sid}/render")
    assert pdf.status_code == 200
    form_page_1 = next(
        i for i, page in enumerate(pypdf.PdfReader(__import__("io").BytesIO(pdf.content)).pages) if i and _letters(pdf.content, i)
    )
    letters = _letters(pdf.content, form_page_1)
    row = sorted((x, ch) for x, y, ch in letters if abs(y - 621.8) < 3)
    assert "".join(ch for _, ch in row) == "PRAGNESHBORAD"
    for i, (x, _) in enumerate(row[:8]):
        assert _in_cell(x, NAME_ROW, i), ("first name", i, x)
    for i, (x, _) in enumerate(row[8:]):
        assert _in_cell(x, NAME_ROW, 23 + i), ("surname", i, x)
    dob = sorted((x, ch) for x, y, ch in letters if abs(y - 583.8) < 3 and x < 190)
    assert "".join(ch for _, ch in dob) == "02082003"
    mobile = sorted((x, ch) for x, y, ch in letters if abs(y - 222.5) < 3 and 119 <= x <= 230)
    assert "".join(ch for _, ch in mobile) == "9876543210"
    page_2 = _letters(pdf.content, form_page_1 + 1)
    pin = sorted((x, ch) for x, y, ch in page_2 if abs(y - 709) < 3 and 300 <= x <= 400)
    assert "".join(ch for _, ch in pin) == "360311"
    state = sorted((x, ch) for x, y, ch in page_2 if abs(y - 709) < 3 and x < 260)
    assert "".join(ch for _, ch in state) == "GUJARAT"


def test_an_upload_of_the_banks_gujarati_file_is_this_form(registry: Any) -> None:
    data = registry.get(FORM).pdf_path.read_bytes()
    with TestClient(create_app(session_db=":memory:")) as client:
        client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
        up = client.post("/api/forms/upload", files={"file": ("f401.pdf", data, "application/pdf")}).json()
    assert up["matched_pack"] == FORM and up["form_id"] == FORM


def test_a_child_is_sent_to_the_form_that_has_the_guardian_boxes(registry: Any) -> None:
    child = dict(ANSWERS, dob="01/01/2015")
    engine, sid, asked = _fill(registry, child)
    s = engine.get(sid)
    assert "address_line_1" not in asked
    assert "વ્યક્તિગત ખાતું ખોલવાનું ફોર્મ" in s.last_agent_text or s.state is not AgentState.FILLING
