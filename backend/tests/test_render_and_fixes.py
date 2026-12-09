"""The render path and four fixes found by testing the two-pack backend on 30 Nov.

1. The bank choice understands the words of a bank's name ("ડેમો બેંક").
2. Free text in Gujarati or Hindi is stored in Latin capitals, like names.
3. Render and preflight with an unknown session give 404, not a crash.
4. The cover sheet never prints empty boxes for a value it cannot draw.
"""

from __future__ import annotations

import datetime as dt
import pytest
from fastapi.testclient import TestClient

from app.agent.extract import extract
from app.agent.orchestrator import ConversationEngine
from app.db.store import SessionStore
from app.forms import cover, fonts
from app.forms.models import AgentState, Language
from app.forms.pack import PACKS_DIR, load_all

TODAY = dt.date(2026, 11, 30)
DEMO = "mock_demo_form"
BOB = "bob_aof_individual"


@pytest.fixture
def two_banks() -> ConversationEngine:
    """Both real packs, so the agent asks which bank first."""
    return ConversationEngine(SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY)


def bank_after(engine: ConversationEngine, answer: str):
    sid = engine.create_session(None, None, None).session_id
    engine.run_turn(sid, "હા", None, "typed")  # consent
    reply = engine.run_turn(sid, answer, None, "typed")
    st = engine.get(sid)
    # A bank with one form picks the form; a bank with several picks the bank.
    return st.form_id or st.bank_code, reply.state


# ---- 1. Bank choice ---------------------------------------------------------


@pytest.mark.parametrize(
    ("answer", "form_id"),
    [
        ("બોલો સેવા ડેમો બેંક (કાલ્પનિક)", DEMO),  # the full name, as the agent offers it
        ("બોલો સેવા ડેમો બેંક", DEMO),  # without the word in brackets
        ("ડેમો બેંક", DEMO),
        ("Demo Bank", DEMO),
        ("बोलो सेवा डेमो बैंक", DEMO),
        ("બેંક ઓફ બરોડા", "BARB"),  # Bank of Baroda has 3 forms: the bank first
        ("બરોડા", "BARB"),
        ("મારે બરોડા બેંકમાં ખાતું ખોલવું છે", "BARB"),  # a whole sentence
        ("Bank of Baroda", "BARB"),
    ],
)
def test_bank_is_understood_by_the_words_of_its_name(two_banks, answer, form_id):
    chosen, _ = bank_after(two_banks, answer)
    assert chosen == form_id


@pytest.mark.parametrize("answer", ["બેંક", "ડેમો કે બરોડા", "ખાતું ખોલવું છે"])
def test_bank_is_never_guessed(two_banks, answer):
    """A word in every bank's name, words of two banks, or no bank word: ask again."""
    chosen, state = bank_after(two_banks, answer)
    assert chosen is None
    assert state is AgentState.BANK_PICK


# ---- 2. Free text in Latin capitals -----------------------------------------


@pytest.fixture(scope="module")
def address_field():
    field = load_all(PACKS_DIR).get(BOB).fieldmap.get("address_line_1")
    assert field is not None
    return field


def test_gujarati_free_text_is_stored_in_latin_capitals(address_field):
    r = extract(address_field, "12 ગાંધી રોડ")
    assert r.ok
    assert r.value == "12 GANDHI ROAD"  # the spelling people use (translit EXCEPTIONS)
    assert r.original == "12 ગાંધી રોડ"  # kept for the read-back


def test_gujarati_digits_become_ascii_digits(address_field):
    assert extract(address_field, "ફ્લેટ ૫, શાંતિ નગર").value == "FLAT 5, SHANTI NAGAR"


def test_hindi_free_text_is_stored_in_latin_capitals(address_field):
    r = extract(address_field, "राम मंदिर के पास")
    assert r.ok and r.value.isascii() and r.value == r.value.upper()


def test_read_back_shows_the_latin_form_and_the_customer_s_words(address_field):
    from app.agent.confirm import confirmation_text

    text = confirmation_text(address_field, "12 GANDHI ROD", Language.GU, "12 ગાંધી રોડ")
    assert "12 GANDHI ROD (12 ગાંધી રોડ)" in text
    assert "12 Gandhi Road (" not in confirmation_text(address_field, "12 Gandhi Road", Language.GU, None)


def test_english_free_text_is_kept_as_typed(address_field):
    r = extract(address_field, "  12   Gandhi Road ")
    assert r.value == "12 Gandhi Road"
    assert r.original is None


# ---- 3. Render: 404, 409, and a real PDF -------------------------------------


def test_render_with_an_unknown_session_is_404(client: TestClient):
    r = client.post("/api/sessions/no-such-session/render", json={})
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "not_found"
    assert "no-such-session" in body["message"]  # the session, not an unknown route


def test_preflight_with_an_unknown_session_is_404(client: TestClient):
    r = client.get("/api/sessions/no-such-session/render/preflight")
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "not_found"
    assert "no-such-session" in body["message"]  # the session, not an unknown route


def test_render_before_the_final_yes_is_409(client: TestClient):
    sid = client.post("/api/sessions", json={}).json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 409
    assert "confirm" in r.json()["error"]["message"]


def test_render_after_the_final_yes_gives_the_pdf(client: TestClient):
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/pdf")
    assert 'filename="bolo-seva-mock_demo_form-' in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")


# ---- 4. Cover sheet ----------------------------------------------------------


@pytest.fixture
def no_indic_font(monkeypatch: pytest.MonkeyPatch):
    """Like the Docker image: only Latin can be drawn."""
    monkeypatch.setattr(fonts, "can_draw", lambda text: fonts.script_of(text) == "latin")


def test_cover_prints_the_english_option_when_gujarati_cannot_be_drawn(no_indic_font):
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"gender": "M", "full_name": "RAMESHBHAI PATEL"}, language=Language.GU, filled_ids=["full_name", "gender"])
    values = dict(data.rows)
    assert "MALE" in [v.upper() for v in values.values()]
    assert all(fonts.script_of(v) == "latin" for v in values.values()), values


def test_cover_pdf_builds_with_a_gujarati_session(no_indic_font):
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"gender": "F", "full_name": "SITA PATEL"}, language=Language.GU, filled_ids=["full_name", "gender"])
    assert cover.build(data, today=TODAY).startswith(b"%PDF")


def test_values_path_is_unchanged_for_latin(no_indic_font):
    """A value already in Latin letters is printed as it is."""
    pack = load_all(PACKS_DIR).get(DEMO)
    data = cover.collect(pack, {"full_name": "RAMESHBHAI PATEL"}, language=Language.GU, filled_ids=["full_name"])
    assert "RAMESHBHAI PATEL" in dict(data.rows).values()



# ---- 5. Preview positions for anchored forms ----------------------------------


def test_every_bob_box_gets_the_position_the_filler_draws_it_at():
    """The preview must agree with the download: same anchors, same rule."""
    from app.forms import filler
    from app.forms.models import CheckboxGroupPlacement, Positioned

    pack = load_all(PACKS_DIR).get(BOB)
    anchors = filler._anchor_index(pack.pdf_path.read_bytes())
    resolved = {f.id: f for f in filler.with_absolute_positions(pack)}
    for original in pack.fieldmap.fields:
        moved = resolved[original.id].placement
        if isinstance(moved, CheckboxGroupPlacement):  # gender: absolute tick boxes, unchanged
            assert all(o.x is not None and o.anchor is None for o in moved.options.values()), original.id
            continue
        assert isinstance(moved, Positioned) and moved.anchor is None, original.id
        origin, issue = filler._origin(original.placement, original.id, original.page, anchors, True)
        assert issue is None, original.id
        assert (moved.x, moved.y) == pytest.approx(origin), original.id
        assert moved.dx == 0 and moved.dy == 0


def test_absolute_forms_are_unchanged():
    from app.forms import filler

    pack = load_all(PACKS_DIR).get(DEMO)
    assert filler.with_absolute_positions(pack) == list(pack.fieldmap.fields)


def test_form_api_sends_positions_for_the_preview(tmp_path):
    from app.config import Settings
    from app.main import create_app

    with TestClient(create_app(settings=Settings.from_env({}), packs_dir=PACKS_DIR)) as c:
        fields = c.get(f"/api/forms/{BOB}").json()["fields"]
    def placed(p):  # a tick-box group has a position per option
        if p["type"] == "checkbox_group":
            return all(o["x"] is not None and o["y"] is not None for o in p["options"].values())
        return p["x"] is not None and p["y"] is not None

    assert fields and all(placed(f["placement"]) for f in fields)
    assert all(f["placement"].get("anchor") is None for f in fields)


# ---- 6. Long answers: continuation lines, and asking early -------------------------

LONG_ADDRESS = "PLOT 14 SARDAR PATEL NAGAR NEAR RAM MANDIR ROAD BEHIND THE OLD WATER TANK OPPOSITE GANDHI CHOWK"  # made up, 94 letters: two lines of the 56-letter cell


@pytest.fixture(scope="module")
def bob_pack():
    return load_all(PACKS_DIR).get(BOB)


def test_a_line_holds_what_fits_its_width_not_max_chars(bob_pack):
    from app.forms import filler

    line1 = bob_pack.fieldmap.get("address_line_1")
    assert line1.max_chars == 168  # the pack says 168 (three lines) ...
    part = filler.plan_wrap(bob_pack, line1, LONG_ADDRESS)["address_line_1"]
    assert part != LONG_ADDRESS  # ... but one line does not take it all
    assert filler.text_width(part, line1) <= line1.placement.width  # ... but only what fits 200 pt goes on line 1


def test_a_long_address_continues_on_the_next_lines_at_a_space(bob_pack):
    from app.forms import filler

    out = filler.apply_wrap(bob_pack, {"address_line_1": LONG_ADDRESS})
    assert out["address_line_1"] == "PLOT 14 SARDAR PATEL NAGAR NEAR RAM MANDIR ROAD BEHIND"
    assert out["address_line_2"] == "THE OLD WATER TANK OPPOSITE GANDHI CHOWK"
    assert " ".join(v for k, v in sorted(out.items())) == LONG_ADDRESS


def test_a_too_long_answer_is_never_cut_silently(bob_pack):
    from app.forms import filler

    too_long = "X" * 200  # more than the three 56-letter lines hold
    assert filler.chain_overflows(bob_pack, bob_pack.fieldmap.get("address_line_1"), too_long)
    assert filler.apply_wrap(bob_pack, {"address_line_1": too_long}) == {"address_line_1": too_long}


def _bob_session(engine, address):
    sid = engine.create_session(None, None, None).session_id
    for text in ["હા", "બરોડા", "બચત ખાતું, એક ધારક", "મોટું શહેર", "હા", "રમેશ", "હા", "પટેલ", "હા", "મહેશ", "હા", "પટેલ", "હા",
                 "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "પરિણીત", "હા", "9876543210", "હા"]:
        engine.run_turn(sid, text, None, "typed")
    return sid, engine.run_turn(sid, address, None, "typed")


def test_the_agent_asks_for_a_shorter_answer_at_once(two_banks):
    sid, reply = _bob_session(two_banks, "Y" * 200)
    assert reply.current_field == "address_line_1"
    assert not reply.needs_confirm  # nothing is held for a yes
    assert "168" in reply.agent_text or "૧૬૮" in reply.agent_text  # it says how much fits (Gujarati digits in Gujarati)
    assert "address_line_1" not in two_banks.session_values(sid)


def test_a_long_address_is_accepted_and_the_pdf_renders(tmp_path):
    from app.config import Settings
    from app.main import create_app

    with TestClient(create_app(settings=Settings.from_env({}), packs_dir=PACKS_DIR)) as c:
        sid = c.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
        answers = {"applicant_first_name": "રમેશ", "applicant_last_name": "પટેલ", "father_first_name": "મહેશ", "father_last_name": "પટેલ",
                   "dob": "17 એપ્રિલ 1991", "gender": "પુરુષ", "marital_status": "પરિણીત", "mobile": "9876543210", "address_line_1": LONG_ADDRESS, "city_state": "Anand, Gujarat", "address_pincode": "388001", "perm_line_1": "એ જ", "comm_line_1": "એ જ",
                   "occupation": "Farmer", "annual_income": "દોઢ લાખ"}
        j = {}
        for text in ["હા", "બરોડા", "બચત ખાતું, એક ધારક"]:
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
        for _ in range(40):
            if j["state"] == "RENDER_PDF":
                break
            cur = j.get("current_field")
            text = answers[cur] if (j["state"] == "FILLING" and not j["needs_confirm"] and cur in answers) else ("હા, ફોર્મ બનાવો" if j["state"] == "FINAL_CONFIRM" else "ના" if j["state"] == "OPTIONAL_PICK" else "મોટું શહેર" if j["state"] == "EXPLAIN_PRODUCT" and "શાખા ક્યાં" in j["agent_text"] else "હા")
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
        assert j["state"] == "RENDER_PDF"
        assert c.get(f"/api/sessions/{sid}/render/preflight").json()["ok"] is True
        r = c.post(f"/api/sessions/{sid}/render", json={})
        assert r.status_code == 200 and r.content.startswith(b"%PDF")


def test_continuation_lines_are_never_asked_or_counted_as_skipped(bob_pack):
    from app.agent import planner

    p = planner.plan(bob_pack, "savings_regular", {})
    assert "address_line_2" not in p.required and "address_line_3" not in p.required
    assert "address_line_2" not in p.skipped and "address_line_3" not in p.skipped
    # 10 boxes, plus gender and marital status, PIN code, and the permanent and communication
    # address blocks (4 asked boxes each; "same" fills a block in one answer). Mapped 30 Nov.
    # The 4 boxes skipped before (email, middle and mother's names) are now optional, with 13 more.
    assert len(p.required) == 19 and len(p.skipped) == 0 and len(p.optional) == 17


def test_an_address_in_english_does_not_switch_the_language():
    from app.forms.models import FieldType
    from app.language.session_language import decide_language

    address = "Plot 14 behind the old water tank, near the bus stand"
    assert decide_language(Language.GU, address, field_type=FieldType.TEXT) is Language.GU
    # A real sentence in English, outside a data answer, still switches as before.
    assert decide_language(Language.GU, "I want to talk in English please, I do not read Gujarati") is Language.EN


# ---- 7. One bank, several forms: the service picks the form ---------------------


def test_the_agent_asks_banks_once_each(two_banks):
    sid = two_banks.create_session(None, None, None).session_id
    reply = two_banks.run_turn(sid, "હા", None, "typed")
    assert reply.state is AgentState.BANK_PICK
    assert reply.agent_text.count("બેંક ઓફ બરોડા") == 1  # three Bank of Baroda forms, one bank


def test_after_the_bank_the_services_of_all_its_forms_are_offered(two_banks):
    sid = two_banks.create_session(None, None, None).session_id
    two_banks.run_turn(sid, "હા", None, "typed")
    reply = two_banks.run_turn(sid, "બેંક ઓફ બરોડા", None, "typed")
    assert reply.state is AgentState.SERVICE_PICK
    for label in ["બચત ખાતું, એક ધારક", "સગીર માટે બચત ખાતું", "નવા ખાતા માટે CKYC ઘોષણા", "NEFT કે RTGS થી પૈસા મોકલો"]:
        assert label in reply.agent_text


@pytest.mark.parametrize(
    ("service", "form_id", "service_id"),
    [
        ("બચત ખાતું, એક ધારક", BOB, "savings_regular"),
        ("નવા ખાતા માટે CKYC ઘોષણા", "bob_ckyc_declaration", "ckyc_declaration"),
        ("NEFT કે RTGS થી પૈસા મોકલો", "bob_neft_rtgs_slip", "neft_transfer"),
    ],
)
def test_the_service_answer_picks_the_form(two_banks, service, form_id, service_id):
    sid = two_banks.create_session(None, None, None).session_id
    for text in ["હા", "બરોડા", service]:
        reply = two_banks.run_turn(sid, text, None, "typed")
    st = two_banks.get(sid)
    assert (st.form_id, st.service_id) == (form_id, service_id)
    # A savings account is explained first, from the bank's own pages; the others start filling.
    assert reply.state is (AgentState.EXPLAIN_PRODUCT if service_id == "savings_regular" else AgentState.FILLING)
    assert two_banks.view(sid).bank_code == "BARB"


def test_a_bank_with_one_form_goes_straight_to_it(two_banks):
    sid = two_banks.create_session(None, None, None).session_id
    two_banks.run_turn(sid, "હા", None, "typed")
    reply = two_banks.run_turn(sid, "ડેમો બેંક", None, "typed")
    st = two_banks.get(sid)
    assert st.form_id == DEMO and st.service_id == "demo"  # one form, one service: both picked
    assert reply.state is AgentState.FILLING


# ---- 8. Product facts come only from the form's own bank ----------------------


def test_a_bank_of_baroda_cover_sheet_never_shows_sbi_facts():
    from app.api.pdf import _product_lines
    from app.forms.models import Language

    bob = _product_lines("BARB", "savings_regular", Language.GU)
    sbi = _product_lines("SBIN", "savings_regular", Language.GU)
    assert bob and bob != sbi  # Bank of Baroda's own facts (bob Advantage), never SBI's
    assert any("₹૨,૦૦૦" in line for line in bob)  # its metro minimum balance, from its own page
    assert _product_lines("SBIN", "savings_regular", Language.GU)  # SBI's own form still gets its facts
