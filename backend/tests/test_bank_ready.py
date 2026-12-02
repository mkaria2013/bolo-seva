"""The bank-ready checklist (N2) and the demo seed (DM).

The checklist says what was checked, line by line: on the screen beside the
download button, on the summary sheet, and as one short sentence before the
final yes.
"""

from __future__ import annotations

import datetime as dt
import io

import pytest
from pypdf import PdfReader

from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms import preflight
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)
GOOD = {"full_name": "RAMESH PATEL", "dob": "1991-04-17", "gender": "M", "mobile": "9876543210"}
REQUIRED = ["full_name", "dob", "gender", "mobile"]


@pytest.fixture(scope="module")
def pack():
    return load_pack(PACKS_DIR / "mock_demo_form")


def _checks(pack, values, *, confirmed=True) -> dict[str, preflight.Check]:
    report = preflight.run(pack, values, required_ids=REQUIRED, confirmed=confirmed)
    return {c.id: c for c in preflight.checklist(report, pack, values, REQUIRED, confirmed=confirmed)}


def test_a_real_bank_form_admits_nobody_checked_it_at_a_branch() -> None:
    bob = load_pack(PACKS_DIR / "bob_neft_rtgs_slip")
    values = {"sender_name": "RAMESH PATEL"}
    report = preflight.run(bob, values, required_ids=["sender_name"], confirmed=True)
    checks = {c.id: c for c in preflight.checklist(report, bob, values, ["sender_name"], confirmed=True)}
    assert checks["map_verified"].status == "warn"  # Honest: every field is "verified": false.


def test_a_good_form_passes_every_check(pack) -> None:
    checks = _checks(pack, GOOD)
    assert checks["required_filled"].status == "pass" and checks["required_filled"].count == 4
    assert checks["numbers_valid"].status == "pass" and checks["numbers_valid"].count == 1
    assert checks["values_fit"].status == "pass"
    assert checks["signature_blank"].status == "pass" and checks["signature_blank"].count == 1
    assert checks["customer_confirmed"].status == "pass"
    assert checks["map_verified"].status == "pass"  # The specimen is ours: its map is verified.
    assert "auto_mapped" not in checks


def test_before_the_final_yes_the_confirmation_is_still_to_do(pack) -> None:
    assert _checks(pack, GOOD, confirmed=False)["customer_confirmed"].status == "todo"


def test_a_missing_box_fails_the_first_line(pack) -> None:
    values = {k: v for k, v in GOOD.items() if k != "mobile"}
    checks = _checks(pack, values)
    assert checks["required_filled"].status == "fail"
    assert "numbers_valid" not in checks  # No number on the form to check.


def test_a_bad_number_fails_the_number_line(pack) -> None:
    checks = _checks(pack, {**GOOD, "mobile": "1234567890"})  # An Indian mobile starts 6 to 9.
    assert checks["numbers_valid"].status == "fail"


def test_a_value_that_does_not_fit_fails_the_fit_line(pack) -> None:
    checks = _checks(pack, {**GOOD, "full_name": "A" * 60})
    assert checks["values_fit"].status == "fail"


def test_a_marked_signature_box_fails_its_line(pack) -> None:
    blank = next(f.id for f in pack.fieldmap.fields if f.render.leave_blank)
    assert _checks(pack, {**GOOD, blank: "x"})["signature_blank"].status == "fail"


def test_an_uploaded_form_says_it_was_not_reviewed() -> None:
    from app.forms import ingest, pack_builder

    pdf = (PACKS_DIR / "mock_demo_form" / "form.pdf").read_bytes()
    up = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    values = {"full_name": "RAMESH PATEL"}
    report = preflight.run(up, values, required_ids=["full_name"], confirmed=True)
    ids = [c.id for c in preflight.checklist(report, up, values, ["full_name"], confirmed=True)]
    assert "auto_mapped" in ids and "map_verified" not in ids


def test_every_check_has_plain_english_text(pack) -> None:
    for check in _checks(pack, GOOD).values():
        detail = check.as_detail()
        assert detail["label"] and "{" not in detail["label"]
        assert detail["status"] in {"pass", "fail", "warn", "todo"}


# --- through the application ---------------------------------------------------

SPOKEN = ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા"]


def test_the_preflight_endpoint_returns_the_checklist(client) -> None:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in SPOKEN:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    body = client.get(f"/api/sessions/{sid}/render/preflight").json()
    by_id = {c["id"]: c for c in body["checks"]}
    assert by_id["required_filled"]["status"] == "pass"
    assert by_id["customer_confirmed"]["status"] == "todo"  # The final yes is still to come.
    client.post(f"/api/sessions/{sid}/turn", json={"text": "હા, ફોર્મ બનાવો", "source": "typed"})
    body = client.get(f"/api/sessions/{sid}/render/preflight").json()
    assert {c["id"]: c["status"] for c in body["checks"]}["customer_confirmed"] == "pass"
    assert body["ok"] is True and body["passed"] == 7


def test_the_agent_says_how_many_checks_passed_before_the_final_yes(mock_packs) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)
    sid = engine.create_session(language=Language.EN).session_id
    r = None
    for text in ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes"]:
        r = engine.run_turn(sid, text, None, "typed")
    assert r.state is AgentState.FINAL_CONFIRM
    assert r.agent_text.startswith("The form passed 6 checks.")
    assert "Shall I make the form now?" in r.agent_text


def test_the_summary_sheet_prints_the_checklist(client) -> None:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in [*SPOKEN, "હા, ફોર્મ બનાવો"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 200
    # The checklist is on the last page, under the QR: the summary sheet has no room on a long form.
    cover = PdfReader(io.BytesIO(r.content)).pages[-1].extract_text()
    assert "Checked before printing" in cover
    assert "All 4 required boxes are filled" in cover
    assert "Read back and confirmed by the customer" in cover


# --- the demo seed ---------------------------------------------------------------


def test_the_demo_seed_makes_a_confirmed_session_and_a_full_pdf(keyless_settings) -> None:
    """The real bank form, through the application's own render path."""
    from app import demo_seed
    from app.forms import verify_qr
    from app.main import create_app

    app = create_app(settings=keyless_settings)
    session_id, pdf = demo_seed.seed(app)
    assert pdf.startswith(b"%PDF")
    pages = PdfReader(io.BytesIO(pdf)).pages
    assert len(pages) == 1 + 20 + 1  # Summary sheet, the 20-page form, the verify page.
    assert "RAMESHBHAI" in pages[0].extract_text()
    assert "BRANCH VERIFY" in pages[-1].extract_text()
    assert session_id
    # The values in the seed pass the same checks a spoken answer passes.
    key = verify_qr.load_key(None)
    pack = app.state.packs.get("bob_aof_individual")
    code = verify_qr.make_code(pack, "savings_regular", demo_seed.PERSON, "gu-IN", key)
    assert len(code.text) <= verify_qr.MAX_QR_CHARS and not code.hashed_fields


def test_the_demo_seed_says_why_it_cannot_run(keyless_settings) -> None:
    from app import demo_seed
    from app.main import create_app

    with pytest.raises(demo_seed.SeedError):
        demo_seed.seed(create_app(settings=keyless_settings), form_id="no_such_form")
    with pytest.raises(demo_seed.SeedError):
        demo_seed.seed(create_app(settings=keyless_settings), service_id="no_such_service")


def test_the_demo_seed_command_writes_the_file(tmp_path, monkeypatch) -> None:
    from app import demo_seed

    monkeypatch.setenv("SESSION_DB_PATH", ":memory:")
    out = tmp_path / "demo.pdf"
    assert demo_seed.main(["--out", str(out), "--form", "mock_demo_form", "--service", "demo"]) == 0
    assert out.read_bytes().startswith(b"%PDF")


# --- today's date is filled for the customer ----------------------------------------


def test_the_transfer_slip_gets_todays_date_without_a_question() -> None:
    from app.agent.planner import plan

    neft = load_pack(PACKS_DIR / "bob_neft_rtgs_slip")
    p = plan(neft, "neft_transfer", {}, TODAY)
    assert "date" not in p.required
    assert p.forced["date"] == "2026-11-29"


def test_a_session_on_the_slip_never_asks_the_date_and_prints_it() -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)
    sid = engine.create_session(form_id="bob_neft_rtgs_slip", service_id="neft_transfer", language=Language.EN).session_id
    r = engine.run_turn(sid, "yes", None, "typed")
    asked: list[str] = []
    for _ in range(40):
        if r.state is not AgentState.FILLING or r.current_field is None:
            break
        asked.append(r.current_field)
        state = engine.get(sid)
        field = engine.packs.get("bob_neft_rtgs_slip").fieldmap.get(r.current_field)
        from app import demo_seed

        state.values[r.current_field] = demo_seed.sample_value(field)
        engine.store.save(state)
        r = engine.run_turn(sid, "hmm", None, "typed")
    assert "date" not in asked
    assert engine.get(sid).values["date"] == "2026-11-29"
    assert engine.session_values(sid)["date"] == "2026-11-29"  # It reaches the PDF.


def test_only_a_plain_date_label_means_today() -> None:
    from app.forms.pack_builder import is_form_date_label

    for label in ("Date", "Date :", "Dated", "તારીખ", "दिनांक", "Date (DD/MM/YYYY)", "Date of application"):
        assert is_form_date_label(label)
    for label in ("Date of Birth", "જન્મ તારીખ", "Date of expiry", "Date of joining", "Name"):
        assert not is_form_date_label(label)


def test_an_uploaded_form_fills_its_date_box_with_today() -> None:
    from reportlab.pdfgen import canvas

    from app.agent.planner import plan
    from app.forms import autocurate, ingest, pack_builder

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    form = c.acroForm
    c.drawString(50, 780, "Full Name")
    form.textfield(name="full_name", tooltip="Full Name", x=150, y=770, width=300, height=20)
    c.drawString(50, 740, "Date of Birth")
    form.textfield(name="dob", tooltip="Date of Birth", x=150, y=730, width=150, height=20)
    c.drawString(50, 700, "Date")
    form.textfield(name="date", tooltip="Date", x=150, y=690, width=150, height=20)
    c.save()
    pdf = buf.getvalue()
    up = pack_builder.build_pack(autocurate.curate(ingest.propose(pdf)), pdf, form_id="up_abc")
    p = plan(up, pack_builder.UPLOAD_SERVICE_ID, {}, TODAY)
    assert "date" not in p.required and p.forced == {"date": "2026-11-29"}
    assert "date_of_birth" in p.required and "full_name" in p.required  # A birth date is still asked.
