"""The bank's other Gujarati forms, as ready packs: the customer request form,
Re-KYC and the nomination form (DA-1).

Each is the bank's own file, byte for byte; its Gujarati words are typed in an old
font and read back wrong, so nothing is found from the words. Every box is a
position measured from the page. These tests fill each form through the
conversation, print it, and read our letters back at the measured spots.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
from typing import Any

import pypdf
import pytest
from fastapi.testclient import TestClient

from app.agent.orchestrator import ConversationEngine
from app.api import upload_form
from app.db.store import SessionStore
from app.forms.models import AgentState, Language
from app.agent.extract import band_for, extract
from app.forms import filler
from app.forms.pack import PACKS_DIR, load_all
from app.main import create_app

TODAY = dt.date(2026, 12, 10)
# A made-up number that passes the Aadhaar check digit; not anyone's Aadhaar.
TEST_AADHAAR = "234567890124"
HEAD = {"branch": "રાજકોટ મુખ્ય શાખા", "applicant_name": "પ્રજ્ઞેશ બિપિનભાઈ બોરડ", "account_no": "૧૨૩૪૦૧૦૦૦૫૬૭૮", "mobile": "9876543210"}


@pytest.fixture(scope="module")
def registry() -> Any:
    return load_all(PACKS_DIR)


def _fill(registry: Any, form: str, service: str, answers: dict[str, str]) -> tuple[ConversationEngine, str, list[str]]:
    """The whole conversation, typed in Gujarati, to the end. Returns the boxes asked."""
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY, confirm_mode="tiered")
    sid = engine.create_session(form, service, Language.GU).session_id
    asked: list[str] = []
    text = "હા"
    for _ in range(90):
        reply = engine.run_turn(sid, text, None, "typed")
        if reply.state in (AgentState.DELIVER, AgentState.RENDER_PDF) or engine.get(sid).confirmed:
            break
        if reply.state is AgentState.OPTIONAL_PICK or "બીજાં ખાના" in reply.agent_text:
            text = "ના"
        elif reply.needs_confirm or not reply.current_field:
            text = "હા"
        else:
            asked.append(reply.current_field)
            text = answers.get(reply.current_field, "નથી")
    return engine, sid, asked


def _render(engine: ConversationEngine, sid: str) -> bytes:
    with TestClient(create_app(session_db=":memory:")) as client:
        client.app.state.engine = engine
        pdf = client.post(f"/api/sessions/{sid}/render")
    assert pdf.status_code == 200, pdf.text
    return pdf.content


def _form_page(pdf: bytes, form_pages: int, page: int) -> pypdf.PageObject:
    """The filled form comes just before the last (verify) page."""
    pages = pypdf.PdfReader(io.BytesIO(pdf)).pages
    return pages[len(pages) - 1 - form_pages + page - 1]


def _ours(page: pypdf.PageObject, font: str = "Courier") -> list[tuple[float, float, str]]:
    """Text we printed: our letters are Courier and our ticks Helvetica; the bank's own words are neither."""
    out: list[tuple[float, float, str]] = []

    def visit(text, cm, tm, fnt, size):  # noqa: ANN001 - pypdf's visitor
        name = str((fnt or {}).get("/BaseFont", ""))
        if text.strip() and font in name:
            out.append((tm[4], tm[5], text.strip()))

    page.extract_text(visitor_text=visit)
    return out


def _on_line(letters: list[tuple[float, float, str]], y: float, x0: float, x1: float) -> str:
    """The text on a line placed at y: the filler sets the baseline 2.4 points up from it."""
    return " ".join(t for x, yy, t in sorted(letters, key=lambda a: a[0]) if abs(yy - y - 2.4) < 1.5 and x0 <= x <= x1)


def _upload(data: bytes) -> dict[str, Any]:
    with TestClient(create_app(session_db=":memory:")) as client:
        client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
        return client.post("/api/forms/upload", files={"file": ("form.pdf", data, "application/pdf")}).json()


# --- every pack ---------------------------------------------------------------------------

PACKS = {"bob_customer_request_gu": 3, "bob_rekyc_individual_gu": 1, "bob_nomination_da1_gu": 2}


@pytest.mark.parametrize("form", sorted(PACKS))
def test_the_pack_is_the_banks_own_file_and_an_upload_finds_it(registry: Any, form: str) -> None:
    pack = registry.get(form)
    assert pack is not None and pack.source.pages == PACKS[form] and not pack.source.verified
    data = pack.pdf_path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == pack.source.sha256
    up = _upload(data)
    assert up["matched_pack"] == form and up["form_id"] == form


@pytest.mark.parametrize("form", sorted(PACKS))
def test_a_gujarati_print_is_not_added_to_the_spoken_menu(registry: Any, form: str) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY)
    assert form not in [pk.form_id for pks in engine._banks().values() for pk in pks]  # noqa: SLF001


# --- the customer request form --------------------------------------------------------------

CRF = "bob_customer_request_gu"


def test_an_address_change_ticks_its_boxes_and_writes_the_new_address(registry: Any) -> None:
    answers = dict(HEAD, addr_kind="બંને", new_address_line_1="બાવન, ગાંધી રોડ, સરદાર નગર", new_address_pincode="360311", address_proof="આધાર")
    engine, sid, asked = _fill(registry, CRF, "address_change", answers)
    assert set(asked) == set(answers)
    v = engine.get(sid).values
    assert v["new_address_city_state"] == "RAJKOT, GUJARAT" and v["addr_kind"] == "both" and v["address_proof"] == "aadhaar"
    page = _form_page(_render(engine, sid), 3, 1)
    ours = _ours(page)
    assert _on_line(ours, 659, 60, 230) == "BANK OF BARODA"
    assert _on_line(ours, 659, 470, 545) == "10/12/2026"
    assert _on_line(ours, 628.5, 130, 550) == "PRAGNESH BIPINBHAI BORAD"
    assert _on_line(ours, 596.5, 100, 295) == "1234010005678"
    assert _on_line(ours, 596.5, 350, 510) == "9876543210"
    assert _on_line(ours, 470.5, 100, 292) == "52, GANDHI ROAD, SARDAR NAGAR"
    assert _on_line(ours, 440.7, 100, 246) == "RAJKOT, GUJARAT"
    assert _on_line(ours, 440.7, 248, 292) == "360311"
    # The ticks: change of address, "both", and Aadhaar as the proof. Nothing else.
    ticks = sorted((round(x), round(y)) for x, y, t in _ours(page, "Helvetica") if t == "X")
    assert ticks == [(53, 492), (198, 430), (333, 492)]


def test_an_aadhaar_link_prints_the_whole_number_on_the_form_only(registry: Any) -> None:
    engine, sid, asked = _fill(registry, CRF, "aadhaar_seeding", dict(HEAD, aadhaar_no=TEST_AADHAAR))
    assert asked == ["branch", "applicant_name", "account_no", "mobile", "aadhaar_no"]
    pdf = _render(engine, sid)
    assert _on_line(_ours(_form_page(pdf, 3, 1)), 316, 390, 565) == TEST_AADHAAR
    count = _ours(_form_page(pdf, 3, 3))
    assert [t for x, y, t in count if 405 < x < 425 and 190 < y < 205]  # the count of requests == ["1"]


def test_a_pan_and_an_email_land_on_their_own_lines(registry: Any) -> None:
    engine, sid, _ = _fill(registry, CRF, "pan_update", dict(HEAD, pan_no="ABCPB1234K"))
    assert _on_line(_ours(_form_page(_render(engine, sid), 3, 1)), 284, 90, 300) == "ABCPB1234K"
    engine, sid, _ = _fill(registry, CRF, "email_update", dict(HEAD, email="pragnesh.borad12@gmail.com"))
    assert _on_line(_ours(_form_page(_render(engine, sid), 3, 1)), 268, 120, 565) == "PRAGNESH.BORAD12@GMAIL.COM"


# --- Re-KYC ----------------------------------------------------------------------------------

REKYC = "bob_rekyc_individual_gu"
PERSON = {
    "applicant_first_name": "પ્રજ્ઞેશ", "applicant_last_name": "બોરડ", "father_first_name": "બિપિનભાઈ", "father_last_name": "બોરડ",
    "dob": "02/08/2003", "gender": "પુરુષ", "occupation": "નોકરી", "income_band": "પાંચ લાખ", "mobile": "9876543210",
}


def _cells(letters: list[tuple[float, float, str]], y: float, x0: float, x1: float) -> str:
    return "".join(t for x, yy, t in sorted(letters) if abs(yy - y) < 2.5 and x0 <= x <= x1)


def test_an_income_said_as_an_amount_ticks_its_range(registry: Any) -> None:
    band = registry.get(REKYC).fieldmap.get("income_band")
    assert extract(band, "પાંચ લાખ").value == "band_300001_500000"
    assert extract(band, "સાડા છ લાખ").value == "band_500001_1000000"
    assert extract(band, "વીસ લાખ").value == "band_1500001_"
    assert extract(band, "મહિને દસ હજાર").value == "band_100001_300000"  # 1,20,000 a year
    assert band_for(["band_0_49999", "band_50000_100000"], 50_000) == "band_50000_100000"
    assert band_for(["band_0_49999"], 50_000) is None


def test_a_copy_of_a_date_prints_its_own_piece(registry: Any) -> None:
    fm = registry.get(REKYC).fieldmap
    assert filler.format_value(fm.get("dob_day"), "2003-08-02")[0] == "02"
    assert filler.format_value(fm.get("dob_month"), "2003-08-02")[0] == "08"
    assert filler.format_value(fm.get("dob"), "2003-08-02")[0] == "2003"


def test_a_rekyc_with_no_change_ticks_no_change_and_writes_no_address(registry: Any) -> None:
    engine, sid, asked = _fill(registry, REKYC, "rekyc_no_change", PERSON)
    assert set(asked) == set(PERSON)
    page = _form_page(_render(engine, sid), 1, 1)
    ours = _ours(page)
    assert _cells(ours, 689.4, 165, 450) == "PRAGNESH" and _cells(ours, 689.4, 470, 590) == "BORAD"
    assert _cells(ours, 673.9, 165, 450) == "BIPINBHAI"
    assert _cells(ours, 658.9, 115, 170) == "0208" and _cells(ours, 658.9, 175, 230) == "2003"
    assert _cells(ours, 434.4, 270, 420) == "9876543210"
    assert not [t for x, y, t in ours if 430 < y < 482 and x < 270]  # the address grid stays empty
    ticks = sorted((round(x), round(y)) for x, y, t in _ours(page, "Helvetica") if t == "X")
    # salaried (box at x 79.5), no change (104.2), male (285), normal account (299.5), 3 to 5 lakh (302.8)
    assert ticks == [(85, 601), (110, 500), (289, 658), (303, 698), (309, 513)]


def test_a_rekyc_with_a_new_address_writes_it_on_the_grid(registry: Any) -> None:
    answers = dict(PERSON, income_band="સાડા છ લાખ", address_line_1="બ્લોક નંબર બી 204, શ્રીજી રેસિડેન્સી, યુનિવર્સિટી રોડ, સરદાર નગર", address_pincode="360311")
    engine, sid, asked = _fill(registry, REKYC, "rekyc_address_change", answers)
    assert set(asked) == set(answers)
    assert engine.get(sid).values["city_state"] == "RAJKOT, GUJARAT"
    ours = _ours(_form_page(_render(engine, sid), 1, 1))
    lines = [_on_line_at(ours, y) for y in (478.4, 472.2)]
    assert " ".join(lines) == "BLOCK NUMBER B 204, SHRIJI RESIDENCY, UNIVERSITY ROAD, SARDAR NAGAR"
    assert _cells(ours, 461.5, 400, 500) == "360311"
    assert _on_line_at(ours, 459.7, 300) == "RAJKOT" and _on_line_at(ours, 452.2, 300) == "GUJARAT"


def _on_line_at(letters: list[tuple[float, float, str]], bottom: float, x1: float = 600) -> str:
    """The text written in a grid row whose white inside starts at this height."""
    return " ".join(t for x, y, t in sorted(letters) if bottom < y < bottom + 4.5 and x <= x1)


def test_a_child_does_rekyc_at_the_branch(registry: Any) -> None:
    engine, sid, asked = _fill(registry, REKYC, "rekyc_no_change", dict(PERSON, dob="01/01/2015"))
    assert "mobile" not in asked and "occupation" not in asked


# --- nomination (DA-1) -------------------------------------------------------------------------

NOMINATION = "bob_nomination_da1_gu"
NOMINEE = {
    "branch": "રાજકોટ મુખ્ય શાખા", "applicant_name": "પ્રજ્ઞેશ બિપિનભાઈ બોરડ", "account_no": "૧૨૩૪૦૧૦૦૦૫૬૭૮",
    "nominee_name": "હેતલ પ્રજ્ઞેશ બોરડ", "nominee_place": "સરદાર નગર, રાજકોટ", "nominee_relationship": "પત્ની", "nominee_dob": "15/06/2004",
}


def test_an_adult_nominee_fills_the_first_row_of_the_table(registry: Any) -> None:
    engine, sid, asked = _fill(registry, NOMINATION, "nominate_savings", NOMINEE)
    assert set(asked) == set(NOMINEE)
    pdf = _render(engine, sid)
    ours = _ours(_form_page(pdf, 2, 1))
    text = {t for x, y, t in ours}
    assert {"BANK OF BARODA", "RAJKOT MUKHYA SHAKHA", "PRAGNESH BIPINBHAI BORAD", "SAVINGS ACCOUNT", "PATNI", "15/06/2004", "100%"} <= text
    assert [t for x, y, t in ours if t == "1234010005678"] and len([t for x, y, t in ours if t == "1234010005678"]) == 3
    # The name column is narrow: the name goes down the cell, one word to a line, inside the row.
    name = [(y, t) for x, y, t in ours if 93 <= x <= 128 and 418 <= y <= 448]
    assert [t for _, t in sorted(name, reverse=True)] == ["HETAL", "PRAGNESH", "BORAD"]
    assert not [t for x, y, t in _ours(_form_page(pdf, 2, 2)) if 780 < y < 810]  # no guardian for an adult


def test_a_child_nominee_brings_the_guardian(registry: Any) -> None:
    child = dict(NOMINEE, nominee_name="ધ્રુવ પ્રજ્ઞેશ બોરડ", nominee_relationship="દીકરો", nominee_dob="10/01/2020",
                 guardian_name="હેતલ પ્રજ્ઞેશ બોરડ", guardian_relationship="માતા", guardian_place="સરદાર નગર, રાજકોટ")
    engine, sid, asked = _fill(registry, NOMINATION, "nominate_fixed_deposit", child)
    assert asked[-3:] == ["guardian_name", "guardian_relationship", "guardian_place"]
    page_2 = _ours(_form_page(_render(engine, sid), 2, 2))
    assert {"HETAL PRAGNESH BORAD", "MATA", "SARDAR NAGAR, RAJKOT"} <= {t for x, y, t in page_2 if 780 < y < 810}
    assert [t for x, y, t in page_2 if abs(y - 594.1) < 1] == ["PRAGNESH BIPINBHAI BORAD"]


def test_a_nominee_name_too_long_for_the_column_is_refused_with_its_limit(registry: Any) -> None:
    long = dict(NOMINEE, nominee_name="હેતલકુમારીબેન પ્રજ્ઞેશકુમાર બિપિનચંદ્ર બોરડ")  # 47 letters; the cell holds 4 lines of 10
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY, confirm_mode="tiered")
    sid = engine.create_session(NOMINATION, "nominate_savings", Language.GU).session_id
    text, said = "હા", ""
    for _ in range(12):
        reply = engine.run_turn(sid, text, None, "typed")
        if reply.current_field == "nominee_name" and text == long["nominee_name"]:
            said = reply.agent_text
            break
        text = long.get(reply.current_field or "", "હા") if not reply.needs_confirm else "હા"
    assert "નહીં સમાય" in said


def test_the_full_stop_speech_to_text_adds_is_not_part_of_an_answer(registry: Any) -> None:
    """Heard on the website: "રાજકોટ મુખ્ય શાખા।" was 21 letters for a 20-letter branch box."""
    branch = registry.get(CRF).fieldmap.get("branch")
    assert extract(branch, "રાજકોટ મુખ્ય શાખા।").value == "RAJKOT MUKHYA SHAKHA"
    assert extract(branch, "રાજકોટ મુખ્ય શાખા.").value == "RAJKOT MUKHYA SHAKHA"
    assert extract(branch, "M.G. ROAD.").value == "M.G. ROAD."  # Latin typed as is: its stops are the user's
