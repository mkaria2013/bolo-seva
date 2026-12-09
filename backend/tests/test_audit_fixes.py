"""Regression tests for the 30 November audit. Each test is one bug that was reproduced.

Made-up data only. No network.
"""

from __future__ import annotations

import datetime as dt
import io
import threading
import time

import pdfplumber
import pytest
from fastapi.testclient import TestClient

from app.agent.confirm import mask_text
from app.agent.extract import extract
from app.agent.intents import IntentKind, detect_intent
from app.agent.orchestrator import ConversationEngine
from app.agent.yesno import YesNo, read_yes_no
from app.db import seal
from app.db.store import SessionStore
from app.forms import filler, fonts
from app.forms.models import AgentState
from app.forms.pack import PACKS_DIR, load_all
from app.language.numbers import parse_amount
from app.main import create_app

PACKS = load_all(PACKS_DIR)
TODAY = dt.date(2026, 11, 30)
AOF = PACKS.packs["bob_aof_individual"]


def _engine() -> ConversationEngine:
    return ConversationEngine(SessionStore(":memory:"), PACKS, today=lambda: TODAY)


def _talk(engine, texts):
    sid = engine.create_session(None, None, None).session_id
    reply = None
    for text in texts:
        reply = engine.run_turn(sid, text, None, "typed")
    return sid, reply


TO_ADDRESS = ["હા", "બરોડા", "બચત ખાતું, એક ધારક", "મોટું શહેર", "હા", "રમેશ", "હા", "પટેલ", "હા", "મહેશ", "હા", "પટેલ", "હા",
              "17/04/1991", "હા", "સ્ત્રી", "હા", "પરિણીત", "હા", "9876543210", "હા"]


# ---- yes / no --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("not correct", YesNo.NO), ("not right", YesNo.NO), ("not sure", YesNo.UNCLEAR),
        ("ખોટું નથી", YesNo.UNCLEAR), ("નથી ખબર", YesNo.UNCLEAR),
        ("ઓકે", YesNo.YES), ("સારું", YesNo.YES), ("हा", YesNo.YES), ("ના", YesNo.NO), ("હા", YesNo.YES),
    ],
)
def test_negations_and_common_yes_words(text, want):
    assert read_yes_no(text) is want


def test_not_correct_never_confirms_the_form():
    e = _engine()
    sid, r = _talk(e, ["હા", "ડેમો બેંક", "રમેશભાઈ પટેલ", "હા", "17/04/1991", "હા", "પુરુષ", "હા", "9876543210", "હા"])
    for _ in range(4):
        r = e.run_turn(sid, "not correct", None, "typed")
    assert r.state is not AgentState.RENDER_PDF and not e.get(sid).confirmed


# ---- an answer is an answer --------------------------------------------------------


@pytest.mark.parametrize(
    "address",
    ["House no 12, opposite mobile tower", "શાળા ના સામે, મોબાઇલ ટાવર પાસે", "Plot no 5, near State Bank",
     "Help line building, Ring road", "Near English school in Navrangpura", "Hindi Vidyalaya me, Sector 5"],
)
def test_an_address_with_command_words_is_taken_as_the_address(address):
    e = _engine()
    sid, r = _talk(e, TO_ADDRESS)
    assert r.current_field == "address_line_1"
    r = e.run_turn(sid, address, None, "typed")
    st = e.get(sid)
    assert st.values["mobile"] == "9876543210"  # not wiped by "mobile" + "no"
    assert str(st.language) == "gu-IN"  # not switched by "English ... in"
    assert st.pending is not None and st.pending.field_id == "address_line_1"


def test_a_short_correction_still_works_while_answering():
    fields = [f for f in AOF.fieldmap.fields if f.type is not None]
    assert detect_intent("મોબાઇલ નંબર બદલો", fields, answering=True).kind is IntentKind.CORRECTION
    assert detect_intent("speak in English", fields, answering=True).kind is IntentKind.LANGUAGE_CHANGE
    assert detect_intent("ગુજરાતીમાં", fields, answering=True).kind is IntentKind.LANGUAGE_CHANGE


def test_a_partial_label_word_does_not_pick_another_box():
    demo = PACKS.packs["mock_demo_form"]
    fields = [f for f in demo.fieldmap.fields if f.id != "guardian_name" and f.type is not None]
    intent = detect_intent("ગાર્ડિયન નામ બદલો", fields)
    assert not (intent.kind is IntentKind.CORRECTION and intent.field_id == "full_name")


def test_a_lone_yes_is_not_a_name_or_an_address():
    assert not extract(AOF.fieldmap.get("father_first_name"), "હા").ok
    assert not extract(AOF.fieldmap.get("address_line_1"), "હા").ok
    assert extract(AOF.fieldmap.get("father_first_name"), "Hansa").value == "HANSA"


def test_ok_at_a_read_back_confirms_instead_of_replacing_the_name():
    e = _engine()
    sid, _ = _talk(e, ["હા", "ડેમો બેંક", "રમેશ પટેલ", "ઓકે"])
    assert e.get(sid).values["full_name"] == "RAMESH PATEL"


def test_no_with_the_right_value_uses_it():
    e = _engine()
    sid, _ = _talk(e, TO_ADDRESS[:-2] + ["9876543210", "ના, 9876543211"])
    assert e.get(sid).pending.value == "9876543211"


# ---- rules -----------------------------------------------------------------------


def test_a_child_on_the_regular_account_gets_the_minors_plan():
    e = _engine()
    sid, r = _talk(e, TO_ADDRESS[:13] + ["17/04/2015", "હા"])
    assert r.current_field in {"mother_first_name", "gender"}
    st = e.get(sid)
    from app.agent.planner import plan

    p = plan(AOF, st.service_id, st.values, TODAY)
    assert p.service_id == "savings_minor_guardian" and "mother_first_name" in p.required


def test_an_unknown_rule_verb_is_refused(tmp_path):
    import json
    import shutil

    from app.forms.pack import PackLoadError, load_pack

    pack = tmp_path / "p"
    shutil.copytree(PACKS_DIR / "mock_demo_form", pack)
    (pack / "rules.json").write_text(json.dumps({"r": {"trigger": "age(dob) < 18", "effects": ["switch_to:x"]}}), encoding="utf-8")
    with pytest.raises(PackLoadError):
        load_pack(pack)


# ---- values ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "want"),
    [("એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ", "123456789"), ("one two three four five six seven eight nine zero", "1234567890"),
     ("123 456 7890", "1234567890")],
)
def test_a_spoken_account_number_is_digits(text, want):
    f = PACKS.packs["bob_neft_rtgs_slip"].fieldmap.get("sender_account_no")
    assert extract(f, text).value == want
    assert not extract(f, "hello").ok


@pytest.mark.parametrize(("text", "want"), [("50k", 50000), ("-500", None), ("minus 500", None), ("દોઢ લાખ", 150000), ("terminus 500", 500)])
def test_amounts(text, want):
    assert parse_amount(text) == want


def test_accents_become_plain_letters_and_other_scripts_are_refused():
    name = AOF.fieldmap.get("applicant_first_name")
    assert extract(name, "José").value == "JOSE"
    line = AOF.fieldmap.get("address_line_1")
    assert not extract(line, "ফ্ল্যাট ১২ কলকাতা").ok
    assert extract(AOF.fieldmap.get("city_state"), "ĀNAND, GUJARĀT 😀").value == "ANAND, GUJARAT"
    assert not fonts.can_draw("😀") and fonts.can_draw("RAMESH")


# ---- the printed form ------------------------------------------------------------


def test_an_address_too_long_for_all_its_lines_is_refused_not_printed_off_the_page():
    long = " ".join(["A" * 50, "B" * 50, "C" * 50, "D" * 50])  # 203 letters: more than three 56-letter lines
    head = AOF.fieldmap.get("address_line_1")
    assert filler.chain_overflows(AOF, head, long)
    from app.forms import preflight

    values = filler.apply_wrap(AOF, {"address_line_1": long})
    report = preflight.run(AOF, values, required_ids=["address_line_1"], confirmed=True)
    assert not report.ok


def test_a_too_long_value_said_again_at_the_read_back_is_refused():
    e = _engine()
    sid, _ = _talk(e, TO_ADDRESS + ["Anand"])
    e.run_turn(sid, " ".join(["A" * 50, "B" * 50, "C" * 50, "D" * 50]), None, "typed")
    assert e.get(sid).pending.value == "Anand"


def test_gender_is_asked_and_ticked_on_both_bank_of_baroda_forms():
    with TestClient(create_app(session_db=":memory:")) as c:
        for service, answers, page, box in [
            ("બચત ખાતું, એક ધારક", {"applicant_first_name": "રમેશ", "applicant_last_name": "પટેલ", "father_first_name": "મહેશ",
              "father_last_name": "પટેલ", "dob": "17/04/1991", "gender": "સ્ત્રી", "marital_status": "પરિણીત", "mobile": "9876543210",
              "address_line_1": "12 ગાંધી રોડ", "city_state": "આણંદ, ગુજરાત", "address_pincode": "388001", "perm_line_1": "એ જ", "comm_line_1": "એ જ", "occupation": "ખેડૂત", "annual_income": "દોઢ લાખ"},
             2, (239.3, 257.3)),
            ("નવા ખાતા માટે CKYC ઘોષણા", {"full_name_as_per_id": "રમેશ પટેલ", "gender": "પુરુષ", "marital_status": "પરિણીત", "mother_name": "હંસા પટેલ",
              "place_of_birth": "આણંદ"}, 5, (171.8, 183.8)),
        ]:
            sid = c.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
            asked = set()
            for t in ["હા", "બરોડા", service]:
                j = c.post(f"/api/sessions/{sid}/turn", json={"text": t, "source": "typed"}).json()
            for _ in range(60):
                if j["state"] == "RENDER_PDF":
                    break
                cur = j.get("current_field")
                asked.add(cur)
                text = answers[cur] if (j["state"] == "FILLING" and not j["needs_confirm"] and cur in answers) else (
                    "હા, ફોર્મ બનાવો" if j["state"] == "FINAL_CONFIRM" else "ના" if j["state"] == "OPTIONAL_PICK" else "મોટું શહેર" if j["state"] == "EXPLAIN_PRODUCT" and "શાખા ક્યાં" in j["agent_text"] else "હા")
                j = c.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
            assert "gender" in asked and j["state"] == "RENDER_PDF"
            pdf = c.post(f"/api/sessions/{sid}/render", json={}).content
            with pdfplumber.open(io.BytesIO(pdf)) as d:
                words = d.pages[page].extract_words()  # page 0 is the cover sheet
            assert any(w["text"] == "X" and box[0] <= w["x0"] and w["x1"] <= box[1] for w in words)


# ---- privacy and safety ----------------------------------------------------------


@pytest.mark.parametrize("text", ["2345 1234 5679", "2345-1234-5679", "2345.1234.5679", "2345, 1234, 5679"])
def test_aadhaar_is_masked_with_any_separator(text):
    assert "2345" not in mask_text(text)


def test_a_spaced_out_pan_read_back_is_masked():
    assert "ABCDE" not in mask_text("Digit by digit: A B C D E 1 2 3 4 F. Is that right?")
    assert mask_text("my mobile 9876543210") == "my mobile 9876543210"


def test_the_model_never_receives_an_aadhaar_said_inside_another_answer():
    from app.agent.assist import make_assist
    from app.forms.models import Language
    from app.providers.router import CallResult

    sent = []

    class Router:
        def call(self, capability, language, fn):
            class Model:
                def complete(self, system, user):
                    sent.append(user)
                    return "NONE"
            return CallResult(value=fn(Model()), provider="fake", latency_ms=1)

    make_assist(Router())(AOF.fieldmap.get("dob"), "born in april, aadhaar 2345 1234 5679", Language.EN)
    assert sent and "2345 1234" not in sent[0]


def test_turns_sent_at_once_are_all_kept():
    with TestClient(create_app(session_db=":memory:")) as c:
        sid = c.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]

        def go():
            for _ in range(5):
                c.post(f"/api/sessions/{sid}/turn", json={"text": "શું?", "source": "typed"})

        threads = [threading.Thread(target=go) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert c.app.state.engine.get(sid).turns == 30


def test_an_old_or_edited_seal_is_refused():
    e = _engine()
    sid, _ = _talk(e, ["હા"])
    st = e.get(sid)
    key = b"k" * 32
    token = seal.seal(st, key)
    assert seal.unseal(token, key, sid) is not None
    assert seal.unseal(seal.seal(st, key, now=time.time() - seal.MAX_AGE_S - 60), key, sid) is None
    v, s_id, turns, issued, data = token.split(".", 4)
    assert seal.unseal(".".join([v, s_id, str(int(turns) + 5), issued, data]), key, sid) is None


def test_a_bad_request_does_not_switch_a_provider_off_for_everyone():
    from app.providers.router import ProviderHttpError, ProviderRouter

    router = ProviderRouter({"SARVAM_API_KEY": "x"})

    def bad(provider):
        raise ProviderHttpError("HTTP 400", 400)

    with pytest.raises(Exception):
        router.call("stt", "gu-IN", bad)
    assert router.is_healthy("stt", "sarvam")


def test_occupation_income_and_mobile_print_in_their_cells():
    """Measured on the bundled PDF: occupation is a tick under its column, income sits in
    the value cell (x 229.6-576.4), and the mobile reads +91 then the number."""
    answers = {"applicant_first_name": "રમેશ", "applicant_last_name": "પટેલ", "father_first_name": "મહેશ",
               "father_last_name": "પટેલ", "dob": "17/04/1991", "gender": "પુરુષ", "marital_status": "પરિણીત", "mobile": "9876543210",
               "address_line_1": "12 ગાંધી રોડ", "city_state": "આણંદ, ગુજરાત", "address_pincode": "388001", "perm_line_1": "એ જ", "comm_line_1": "એ જ", "occupation": "ખેડૂત", "annual_income": "દોઢ લાખ"}
    with TestClient(create_app(session_db=":memory:")) as c:
        sid = c.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
        for t in ["હા", "બરોડા", "બચત ખાતું, એક ધારક"]:
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": t, "source": "typed"}).json()
        for _ in range(60):
            if j["state"] == "RENDER_PDF":
                break
            cur = j.get("current_field")
            text = answers[cur] if (j["state"] == "FILLING" and not j["needs_confirm"] and cur in answers) else (
                "હા, ફોર્મ બનાવો" if j["state"] == "FINAL_CONFIRM" else "ના" if j["state"] == "OPTIONAL_PICK" else "મોટું શહેર" if j["state"] == "EXPLAIN_PRODUCT" and "શાખા ક્યાં" in j["agent_text"] else "હા")
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
        pdf = c.post(f"/api/sessions/{sid}/render", json={}).content
    with pdfplumber.open(io.BytesIO(pdf)) as d:
        p2, p3 = d.pages[2].extract_words(), d.pages[3].extract_words()
    assert any(w["text"] == "X" and 229.6 <= w["x0"] and w["x1"] <= 292.9 and 155 <= w["top"] <= 175 for w in p3)  # Self Employed
    assert not any(w["text"] == "KHEDUT" for w in p3)
    income = next(w for w in p3 if w["text"] == "150000")
    assert income["x0"] >= 229.6 and 510.7 <= income["top"] <= 536.0
    row = sorted((w for w in p2 if 640 <= w["top"] <= 665 and len(w["text"]) == 1 and w["text"].isdigit()), key=lambda w: w["x0"])
    assert "".join(w["text"] for w in row) == "919876543210"


# ---- pending list, 30 Nov afternoon ------------------------------------------------


@pytest.mark.parametrize(("answer", "bank"), [("BOB", "BARB"), ("બડૌદા", "BARB"), ("તમે શું બોલો છો", None), ("ડેમો કે બરોડા", None)])
def test_bank_synonyms_and_the_apps_own_name(answer, bank):
    e = _engine()
    sid, _ = _talk(e, ["હા", answer])
    st = e.get(sid)
    assert (st.bank_code or st.form_id) == bank


def test_the_answer_after_a_pause_is_kept():
    e = _engine()
    sid, _ = _talk(e, ["હા", "ડેમો બેંક", "બંધ કરો", "રમેશભાઈ પટેલ"])
    assert e.get(sid).pending.value == "RAMESHBHAI PATEL"


def test_a_date_inside_a_sentence():
    e = _engine()
    sid, _ = _talk(e, ["હા", "ડેમો બેંક", "રમેશભાઈ પટેલ", "હા", "મારી જન્મ તારીખ 17/04/1991 છે"])
    assert e.get(sid).pending.value == "1991-04-17"


def test_change_bank_starts_the_choice_again_and_forgets_the_answers():
    e = _engine()
    sid, r = _talk(e, ["હા", "ડેમો બેંક", "રમેશભાઈ પટેલ", "હા", "બેંક બદલો"])
    st = e.get(sid)
    assert r.state is AgentState.BANK_PICK and not st.values and st.form_id is None


def test_a_request_is_not_a_name():
    f = PACKS.packs["mock_demo_form"].fieldmap.get("full_name")
    assert not extract(f, "મારે બેંક ઓફ બરોડા જોઈએ છે").ok
    assert extract(f, "Ramesh Kumar Patel").value == "RAMESH KUMAR PATEL"


def test_yes_after_no_at_the_final_check_leaves_the_box_question():
    e = _engine()
    sid, r = _talk(e, ["હા", "ડેમો બેંક", "રમેશભાઈ પટેલ", "હા", "17/04/1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "ના"])
    assert r.state is AgentState.FINAL_CONFIRM and not r.needs_confirm  # "which box?" is not a yes/no question
    r = e.run_turn(sid, "બધું બરાબર છે", None, "typed")
    assert str(e.get(sid).awaiting) == "nothing" and r.needs_confirm


@pytest.mark.parametrize(("said", "want"), [("આજે", "2026-11-30"), ("today", "2026-11-30"), ("01/12/2026", "2026-12-01"), ("15/01/1950", None)])
def test_a_slip_date_is_near_today(said, want):
    f = PACKS.packs["bob_neft_rtgs_slip"].fieldmap.get("date")
    r = extract(f, said, today=TODAY)
    assert (r.value if r.ok else None) == want


def test_ckyc_names_go_in_their_sections_and_never_on_grey_cells():
    pk = PACKS.packs["bob_ckyc_declaration"]
    text, issue = filler.format_value(pk.fieldmap.get("full_name_as_per_id"), "RAMESH KUMAR PATEL")
    assert issue is None
    assert text[4:10] == "RAMESH" and text[15:20] == "KUMAR" and text[24:29] == "PATEL"
    assert text[:4].strip() == "" and text[14] == " " and text[23] == " "  # prefix and grey cells empty
    _, issue = filler.format_value(pk.fieldmap.get("mother_name"), "HANSA CHAUDHARY")
    assert issue is not None and issue.kind == "overflow"  # a 9-letter surname in 6 cells: refused, not cut


def test_place_of_birth_has_the_forms_twelve_cells():
    pk = PACKS.packs["bob_ckyc_declaration"]
    f = pk.fieldmap.get("place_of_birth")
    assert f.placement.cells == 12 and not filler.chain_overflows(pk, f, "GANDHINAGAR")


@pytest.mark.parametrize(("gu", "latin"), [("અમદાવાદ, ગુજરાત", "AHMEDABAD, GUJARAT"), ("ગાંધીનગર", "GANDHINAGAR"), ("12 ગાંધી રોડ", "12 GANDHI ROAD")])
def test_places_print_with_their_usual_spelling(gu, latin):
    from app.language.translit import to_latin_caps

    assert to_latin_caps(gu) == latin


def test_neft_amount_is_asked_once_and_printed_four_times_in_its_cells():
    from app.agent.planner import plan
    from app.forms import preflight

    pk = PACKS.packs["bob_neft_rtgs_slip"]
    p = plan(pk, "neft_transfer", {})
    assert "amount" in p.required
    assert not {"amount_in_words", "amount_in_words_bank_copy", "amount_bank_copy"} & (set(p.required) | set(p.skipped))
    for amount in (150000, 99999999):
        values = filler.apply_wrap(pk, filler.apply_derived(pk, {"amount": amount}))
        assert preflight.run(pk, values, required_ids=["amount"], confirmed=True).ok
        result = filler.fill(pk, values)
        assert not result.issues
        with pdfplumber.open(io.BytesIO(result.pdf)) as d:
            words = d.pages[1].extract_words()
        figures = [w for w in words if w["text"] == str(amount)]
        assert len(figures) == 2  # counter foil and bank copy
        foil = [w for w in words if 377.6 <= w["top"] <= 410.8 and w["x1"] <= 215.8]
        assert foil and foil[0]["text"] == "RUPEES"  # the words sit in the counter foil's own row and column
    assert filler.rupees_in_words(150000) == "RUPEES ONE LAKH FIFTY THOUSAND ONLY"


def test_the_summary_page_shows_a_plain_date_and_one_caution():
    with TestClient(create_app(session_db=":memory:")) as c:
        sid = c.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
        answers = {"full_name": "Ramesh Patel", "dob": "17/04/1991", "gender": "male", "mobile": "9876543210"}
        for t in ["yes", "demo bank"]:
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": t, "source": "typed"}).json()
        for _ in range(30):
            if j["state"] == "RENDER_PDF":
                break
            cur = j.get("current_field")
            text = answers[cur] if (j["state"] == "FILLING" and not j["needs_confirm"] and cur in answers) else (
                "yes, make the form" if j["state"] == "FINAL_CONFIRM" else "yes")
            j = c.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
        pdf = c.post(f"/api/sessions/{sid}/render", json={}).content
    with pdfplumber.open(io.BytesIO(pdf)) as d:
        cover_text = d.pages[0].extract_text()
    assert "17/04/1991" in cover_text and "17041991" not in cover_text
    assert cover_text.count("branch copy") <= 1


def test_gujarati_on_the_summary_page_is_shaped_when_a_font_exists():
    import os
    from pathlib import Path

    from reportlab.pdfbase.ttfonts import ShapedStr
    from reportlab.pdfgen import canvas

    from app.forms import cover

    candidates = [p for p in (*fonts._GUJARATI_CANDIDATES, "C:/Windows/Fonts/Nirmala.ttc") if Path(p).exists()]
    if not candidates:
        pytest.skip("no Gujarati font on this machine (Docker installs Lohit)")
    saved, fonts._support = fonts._support, None
    keep = fonts._GUJARATI_CANDIDATES
    fonts._GUJARATI_CANDIDATES = tuple(candidates)
    try:
        assert fonts.ensure_fonts().gujarati
        c = canvas.Canvas(io.BytesIO())
        c.setFont(fonts.font_for("તિથિ"), 12)
        assert isinstance(cover._shaped(c, "જન્મ તિથિ"), ShapedStr)  # the vowel sign goes before its consonant
        assert cover._shaped(c, "RAMESH") == "RAMESH"
    finally:
        fonts._GUJARATI_CANDIDATES, fonts._support = keep, saved


def test_status_reports_a_paused_provider_as_not_ready():
    from app.api.status import build_status
    from app.config import Settings
    from app.providers.router import ProviderRouter

    settings = Settings.from_env({"SARVAM_API_KEY": "x"})
    router = ProviderRouter({"SARVAM_API_KEY": "x"})
    stt = lambda st: next(c for c in st.capabilities if c.capability.value == "stt")  # noqa: E731
    assert stt(build_status(settings, PACKS, router)).active_provider == "sarvam"
    router.mark_unhealthy("stt", "sarvam")
    assert stt(build_status(settings, PACKS, router)).active_provider == "browser"  # the desk listens in the browser meanwhile


def test_dates_follow_india_not_the_servers_utc():
    from app import clock

    assert clock.IST.utcoffset(None) == dt.timedelta(hours=5, minutes=30)
    assert clock.today() == dt.datetime.now(clock.IST).date()


def test_idle_sessions_are_purged():
    store = SessionStore(":memory:")
    e = ConversationEngine(store, PACKS, today=lambda: TODAY)
    old = e.create_session(None, None, None)
    st = e.get(old.session_id)
    st.updated_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=13)
    store.save(st)
    fresh = e.create_session(None, None, None).session_id
    assert store.purge_idle() == 1
    assert store.get(old.session_id) is None and store.get(fresh) is not None


@pytest.mark.parametrize(
    ("pack", "value", "page", "box"),
    [("bob_aof_individual", "married", 1, (438.0, 456.0)), ("bob_aof_individual", "single", 1, (369.7, 387.7)),
     ("bob_ckyc_declaration", "unmarried", 4, (288.8, 300.8)), ("bob_ckyc_declaration", "others", 4, (408.8, 420.8))],
)
def test_marital_status_ticks_its_measured_box(pack, value, page, box):
    result = filler.fill(PACKS.packs[pack], {"marital_status": value})
    assert not result.issues
    with pdfplumber.open(io.BytesIO(result.pdf)) as d:
        words = d.pages[page].extract_words()
    assert any(w["text"] == "X" and box[0] <= w["x0"] and w["x1"] <= box[1] for w in words)


def test_a_minors_account_ticks_single_without_asking():
    from app.agent.planner import plan

    p = plan(AOF, "savings_minor_guardian", {})
    assert "marital_status" not in p.required and p.forced.get("marital_status") == "single"


def test_a_bank_name_box_takes_a_bank_name():
    """The request guard is for a person's name; the NEFT slip's bank box holds 'Bank of Baroda'."""
    neft = PACKS.packs["bob_neft_rtgs_slip"].fieldmap
    assert extract(neft.get("beneficiary_bank"), "બેંક ઓફ બરોડા").ok
    assert extract(neft.get("beneficiary_branch"), "આણંદ").ok
    assert not extract(neft.get("beneficiary_name"), "મારે બેંક ઓફ બરોડા જોઈએ છે").ok


# ---- a name heard wrong twice: spell it -------------------------------------------

TO_NAME = ["હા", "બરોડા", "બચત ખાતું, એક ધારક", "મોટું શહેર", "હા"]


@pytest.mark.parametrize(
    ("said", "want"),
    [("Z A V E R C H A N D", "ZAVERCHAND"), ("ઝેડ એ વી ઈ આર", "ZAVER"), ("ज़ेड ए वी ई आर", "ZAVER"),
     ("R A M E S H space P A T E L", "RAMESH PATEL"), ("H A double S A N", "HASSAN"), ("હું ઝવેરચંદ", None), ("A", None)],
)
def test_spelled_letters(said, want):
    from app.language.spelling import spell

    assert spell(said) == want


def test_two_noes_on_a_name_ask_for_the_spelling_and_the_spelling_is_saved():
    e = _engine()
    sid, r = _talk(e, TO_NAME + ["ઝવેરચંદ", "ના", "ઝવેરચંદ", "ના"])
    view = e.view(sid)
    assert view.spelling_field == "applicant_first_name" and view.last_heard == "ZAVERCHAND"
    assert "અક્ષર" in r.agent_text and "પહેલું નામ કહો" not in r.agent_text
    r = e.run_turn(sid, "ઝેડ એ વી ઈ આર સી એચ એ એન ડી", None, "voice")
    assert "Z-A-V-E-R-C-H-A-N-D" in r.agent_text and r.needs_confirm
    r = e.run_turn(sid, "હા", None, "voice")
    st = e.get(sid)
    assert st.values["applicant_first_name"] == "ZAVERCHAND" and e.view(sid).spelling_field is None
    assert r.current_field == "applicant_last_name"


def test_a_typed_correction_in_spelling_mode_is_read_back_letter_by_letter():
    e = _engine()
    sid, _ = _talk(e, TO_NAME + ["ઝવેરચંદ", "ના", "ઝવેરચંદ", "ના"])
    assert "અક્ષર સમજાયા નહીં" in e.run_turn(sid, "hello world 1", None, "typed").agent_text
    r = e.run_turn(sid, "ZAVERCHAND", None, "typed")
    assert "Z-A-V-E-R-C-H-A-N-D" in r.agent_text
    e.run_turn(sid, "હા", None, "typed")
    assert e.get(sid).values["applicant_first_name"] == "ZAVERCHAND"


def test_one_no_does_not_ask_for_spelling_and_bank_names_are_never_spelled():
    e = _engine()
    sid, r = _talk(e, TO_NAME + ["ઝવેરચંદ", "ના"])
    assert e.view(sid).spelling_field is None
    sid, r = _talk(e, ["હા", "બરોડા", "NEFT", "રમેશ પટેલ", "હા", "1234567890", "હા", "મહેશ પટેલ", "હા",
                       "બેંક ઓફ બરોડા", "ના", "બેંક ઓફ બરોડા", "ના"])
    assert e.view(sid).spelling_field is None


# ---- permanent and communication address: copied when the same -------------------

ADDR = {"applicant_first_name": "રમેશ", "applicant_last_name": "પટેલ", "father_first_name": "મહેશ", "father_last_name": "પટેલ",
        "dob": "17/04/1991", "gender": "પુરુષ", "marital_status": "પરિણીત", "mobile": "9876543210",
        "address_line_1": "12 ગાંધી રોડ", "city_state": "આણંદ, ગુજરાત", "address_pincode": "388001",
        "occupation": "ખેડૂત", "annual_income": "દોઢ લાખ"}


def _addr_session(extra):
    e = _engine()
    sid = e.create_session("bob_aof_individual", "savings_regular", None).session_id
    answers = {**ADDR, **extra}
    r = e.run_turn(sid, "હા", None, "typed")
    for _ in range(80):
        if r.state is AgentState.FINAL_CONFIRM:
            break
        if r.state is AgentState.EXPLAIN_PRODUCT:
            r = e.run_turn(sid, "મોટું શહેર" if "શાખા ક્યાં" in r.agent_text else "હા", None, "typed")
            continue
        if r.state is AgentState.OPTIONAL_PICK:
            r = e.run_turn(sid, "ના", None, "typed")  # no optional boxes in this test
            continue
        r = e.run_turn(sid, "હા" if r.needs_confirm else answers[r.current_field], None, "typed")
    return e, sid, r


def test_same_copies_the_whole_block_on_the_yes():
    e, sid, r = _addr_session({"perm_line_1": "એ જ", "comm_line_1": "હા"})
    v = e.get(sid).values
    assert r.state is AgentState.FINAL_CONFIRM
    for block in ("perm", "comm"):
        assert (v[f"{block}_line_1"], v[f"{block}_city_state"], v[f"{block}_country"], v[f"{block}_pincode"]) == (
            "12 GANDHI ROAD", "ANAND, GUJARAT", "INDIA", "388001")


def test_a_different_address_is_asked_box_by_box():
    e, sid, r = _addr_session({"perm_line_1": "એ જ", "comm_line_1": "45 સ્ટેશન રોડ", "comm_city_state": "વડોદરા, ગુજરાત",
                               "comm_country": "ભારત", "comm_pincode": "390001"})
    v = e.get(sid).values
    assert (v["comm_line_1"], v["comm_city_state"], v["comm_country"], v["comm_pincode"]) == (
        "45 STATION ROAD", "VADODARA, GUJARAT", "INDIA", "390001")


def test_correcting_the_current_address_clears_its_copies():
    e, sid, r = _addr_session({"perm_line_1": "એ જ", "comm_line_1": "એ જ"})
    r = e.run_turn(sid, "વર્તમાન સરનામું બદલો", None, "typed")
    v = e.get(sid).values
    assert r.current_field == "address_line_1"
    # The country of each block is INDIA by the form itself: it is not a copy, and it stays.
    assert not any(k.startswith(("perm_", "comm_")) and not k.endswith("_country") for k in v)


def test_the_three_address_blocks_print_in_their_measured_cells():
    v = {"address_line_1": "12 GANDHI ROAD", "city_state": "ANAND, GUJARAT", "address_country": "INDIA", "address_pincode": "388001",
         "perm_line_1": "12 GANDHI ROAD", "perm_city_state": "ANAND, GUJARAT", "perm_country": "INDIA", "perm_pincode": "388001",
         "comm_line_1": "45 STATION ROAD", "comm_city_state": "VADODARA, GUJARAT", "comm_country": "INDIA", "comm_pincode": "390001"}
    result = filler.fill(AOF, filler.apply_wrap(AOF, v))
    assert not result.issues
    with pdfplumber.open(io.BytesIO(result.pdf)) as d:
        words = d.pages[1].extract_words()
    pins = sorted((w["top"], w["text"]) for w in words if w["text"] in ("388001", "390001"))
    # Postal code rows: current 339.4-358.3, permanent 469.3-488.4, communication 599.4-618.4.
    assert [p[1] for p in pins] == ["388001", "388001", "390001"]
    for (top, _), (lo, hi) in zip(pins, [(339.4, 358.3), (469.3, 488.4), (599.4, 618.4)]):
        assert lo <= top <= hi
    assert all(w["x0"] >= 227.6 for w in words if w["text"] in ("388001", "390001", "INDIA"))


# ---- the account explained before filling (Bank of Baroda's own pages) -----------


@pytest.mark.parametrize(("area", "amount"), [("મોટું શહેર", "₹૨,૦૦૦"), ("નાનું શહેર", "₹૧,૦૦૦"), ("ગામ", "₹૫૦૦")])
def test_the_savings_account_is_explained_for_the_customers_area(area, amount):
    e = _engine()
    sid, r = _talk(e, ["હા", "બરોડા", "બચત ખાતું, એક ધારક"])
    assert r.state is AgentState.EXPLAIN_PRODUCT and "શાખા ક્યાં" in r.agent_text
    r = e.run_turn(sid, area, None, "typed")
    assert amount in r.agent_text and "૧ જુલાઈ ૨૦૨૫" in r.agent_text  # the waiver of the charge
    assert "૨.૫૦" in r.agent_text and "bob એડવાન્ટેજ" in r.agent_text
    r = e.run_turn(sid, "હા", None, "typed")
    assert r.state is AgentState.FILLING and r.current_field == "applicant_first_name"


def test_the_minors_account_has_no_area_question_and_no_minimum_balance():
    e = _engine()
    sid, r = _talk(e, ["હા", "બરોડા", "સગીર માટે બચત ખાતું"])
    assert r.state is AgentState.EXPLAIN_PRODUCT and "ચેમ્પ" in r.agent_text and "શાખા ક્યાં" not in r.agent_text


def test_no_to_the_account_goes_back_to_the_services():
    e = _engine()
    sid, r = _talk(e, ["હા", "બરોડા", "બચત ખાતું, એક ધારક", "ગામ", "ના"])
    assert r.state is AgentState.SERVICE_PICK
    st = e.get(sid)
    assert st.bank_code == "BARB" and st.form_id is None and not st.values


def test_a_service_without_bank_facts_goes_straight_to_the_form():
    e = _engine()
    for service in ("NEFT", "CKYC"):
        sid, r = _talk(e, ["હા", "બરોડા", service])
        assert r.state is AgentState.FILLING
    sid, r = _talk(e, ["હા", "ડેમો બેંક"])
    assert r.state is AgentState.FILLING


# ---- optional boxes: filled only if the customer wants ----------------------------

OPT = {**ADDR, "perm_line_1": "એ જ", "comm_line_1": "એ જ", "email": "ramesh dot patel at gmail dot com",
       "pan_no": "એ બી સી પી પી 1234 એફ", "passport_no": "કે 1234567", "landline": "079 2345 6789"}


def test_optional_boxes_are_offered_before_the_read_back_and_filled_on_request():
    e = _engine()
    sid = e.create_session("bob_aof_individual", "savings_regular", None).session_id
    for t in ["હા", "મોટું શહેર", "હા"]:
        r = e.run_turn(sid, t, None, "typed")
    picks = iter(["PAN", "પાસપોર્ટ", "ના"])
    offered = None
    for _ in range(150):
        if r.state in (AgentState.SECTION_READ_BACK, AgentState.FINAL_CONFIRM):
            break
        if r.state is AgentState.OPTIONAL_PICK:
            offered = offered or r.agent_text
            r = e.run_turn(sid, next(picks), None, "typed")
            continue
        if r.current_field == "mobile" and "email" not in e.get(sid).extra_fields:
            r = e.run_turn(sid, "ઈમેલ ઉમેરો", None, "typed")  # at any time, by voice
            continue
        r = e.run_turn(sid, "હા" if r.needs_confirm else OPT[r.current_field], None, "typed")
    st = e.get(sid)
    assert r.state is AgentState.SECTION_READ_BACK
    assert offered and "PAN" in offered
    assert st.extra_fields == ["email", "pan_no", "passport_no"]
    assert (st.values["email"], st.values["pan_no"], st.values["passport_no"]) == ("RAMESH.PATEL@GMAIL.COM", "ABCPP1234F", "K1234567")
    assert "landline" in e.view(sid).optional_fields  # still offered, not added


def test_no_optional_boxes_by_default_and_none_counted_as_not_applicable():
    from app.agent.planner import plan

    p = plan(AOF, "savings_regular", {})
    assert not set(p.optional) & set(p.required) and not p.skipped and "email" in p.optional


@pytest.mark.parametrize(
    ("fid", "said", "want"),
    [("email", "ramesh dot patel at gmail dot com", "RAMESH.PATEL@GMAIL.COM"), ("email", "રમેશ એટ જીમેલ ડોટ કોમ", "RAMESH@GMAIL.COM"),
     ("landline", "079 2345 6789", "917923456789"), ("landline", "12345", None), ("passport_no", "કે 1234567", "K1234567"),
     ("passport_no", "12345", None), ("nationality", "ભારતીય", "INDIAN"), ("title", "શ્રીમતી", "mrs"),
     ("qualification", "ગ્રેજ્યુએટ", "graduate"), ("residential_status", "ભારતમાં રહું છું", "resident"),
     ("internet_banking", "હા", "yes"), ("sms_alert", "ના", "no")],
)
def test_optional_answers(fid, said, want):
    r = extract(AOF.fieldmap.get(fid), said, values={"applicant_last_name": "PATEL"})
    assert (r.value if r.ok else None) == want


def test_optional_boxes_print_in_their_measured_cells():
    v = {"title": "mrs", "nationality": "INDIAN", "passport_no": "K1234567", "residential_status": "resident",
         "landline": "917923456789", "email": "RAMESH@EXAMPLE.COM", "qualification": "graduate", "pan_no": "ABCPP1234F",
         "internet_banking": "yes", "sms_alert": "no", "applicant_last_name": "PATEL"}
    result = filler.fill(AOF, filler.apply_wrap(AOF, v))
    assert not result.issues
    with pdfplumber.open(io.BytesIO(result.pdf)) as d:
        p1, p2, p3, p6 = (d.pages[i].extract_words() for i in (0, 1, 2, 5))
    xs = lambda words, lo, hi, top: [w for w in words if w["text"].upper() == "X" and lo <= w["x0"] and w["x1"] <= hi and top[0] <= w["top"] <= top[1]]  # noqa: E731
    assert xs(p1, 240.0, 258.0, (484, 497))  # Mrs
    assert xs(p3, 229.6, 293.4, (104, 124))  # Graduate
    assert xs(p6, 249.0, 280.6, (73, 89)) and xs(p6, 372.8, 405.0, (98, 114))  # internet yes, SMS no
    assert any(w["text"] == "RAMESH@EXAMPLE.COM" and w["x0"] >= 229.6 for w in p2)  # email in its value cell
    assert any(w["text"] == "K1234567" and w["x1"] <= 227.6 for w in p2)
