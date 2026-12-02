"""The three Government scheme packs: PMJJBY, PMSBY (Bank of Baroda's files) and APY.

What these tests hold in place:

* each pack ships the official PDF unchanged (SHA-256) and loads with no error;
* every box prints at an anchor the filler can find, and signature and bank-use
  areas stay empty;
* a whole typed conversation ends in a PDF with no preflight blocker, and the
  form's date is today's date without a question;
* eligibility is data: the age limits are in each pack's rules.json and agree
  with the dated facts pack, and no figure is written into the spoken strings.

Everything runs offline.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import re
from pathlib import Path

import pdfplumber
import pytest
from pypdf import PdfReader

from app.agent import planner
from app.agent.orchestrator import ConversationEngine
from app.agent.strings import S, t
from app.clock import today as india_today
from app.config import Settings
from app.db.store import SessionStore
from app.forms import filler, preflight, render
from app.forms.models import AgentState, FieldType, Language
from app.forms.pack import PACKS_DIR, FormPack, PackRegistry, load_all, sha256_of
from app.products import facts

FACTS_DIR = Path(facts.__file__).resolve().parent / "scheme_packs"
DOWNLOADED = dt.date(2026, 12, 2)

# pack id -> (service id, facts pack id, bank code, lowest age, highest age)
SCHEMES: dict[str, tuple[str, str, str, int, int]] = {
    "bob_pmjjby_consent": ("pmjjby_enrol", "barb_pmjjby_enrol", "BARB", 18, 50),
    "bob_pmsby_consent": ("pmsby_enrol", "barb_pmsby_enrol", "BARB", 18, 70),
    "pfrda_apy_registration": ("apy_register", "pfrd_apy_register", "PFRD", 18, 40),
}
OFFICIAL_HOSTS = ("bankofbaroda.bank.in", "www.npscra.proteantech.in")
AADHAAR = "234567890124"  # passes the checksum; not a real person's number

# One answer for every box a scheme form can ask, typed the way a citizen would.
ANSWERS: dict[str, str] = {
    "full_name": "Ramesh Kanjibhai Patel",
    "father_or_husband_name": "Kanjibhai Patel",
    "address": "12 Gandhi Road",
    "city": "Anand",
    "district": "Anand",
    "state": "Gujarat",
    "pincode": "388001",
    "mobile": "98765 43210",
    "account_no": "12345678901234",
    "ifsc": "BARB0ANANDX",
    "aadhaar": "2345 6789 0124",
    "disability": "ના",
    "nominee_name": "Sita Patel",
    "nominee_address": "12 Gandhi Road, Anand",
    "nominee_dob": "05/05/1993",
    "nominee_relationship": "Wife",
    "guardian_name": "Mohan Patel",
    "guardian_address": "12 Gandhi Road, Anand",
    "guardian_relationship": "Uncle",
    "income_tax_payer": "ના",
    "bank_name": "Bank of Baroda",
    "bank_branch": "Anand",
    "title": "શ્રી",
    "marital_status": "પરિણીત",
    "spouse_name": "Sita Patel",
    "other_social_security": "ના",
    "fatca_applicable": "ના",
    "contribution_frequency": "દર મહિને",
    "pension_amount": "એક હજાર",
    "place": "Anand",
}


@pytest.fixture(scope="module")
def registry() -> PackRegistry:
    return load_all(PACKS_DIR)


@pytest.fixture
def engine(registry: PackRegistry) -> ConversationEngine:
    # The real clock, because the PDF builder's own checks use it too.
    return ConversationEngine(SessionStore(":memory:"), registry)


def _born(age: int, today: dt.date) -> str:
    """A date of birth that gives this completed age today: the birthday was 40 days ago."""
    birthday = today.replace(year=today.year - age, day=min(today.day, 28))
    return (birthday - dt.timedelta(days=40)).isoformat()


def _past_the_explanation(engine: ConversationEngine, sid: str):
    """Say yes to the consent, then yes to "fill the form for this scheme?" after its facts are said."""
    reply = engine.run_turn(sid, "હા", None, "typed")
    if reply.state is AgentState.EXPLAIN_PRODUCT:
        assert "યોજના" in reply.agent_text  # The scheme's facts and its own question, not "open this account?".
        reply = engine.run_turn(sid, "હા", None, "typed")
    return reply


def _converse(engine: ConversationEngine, form_id: str, service_id: str, answers: dict[str, str], limit: int = 160):
    """Type through a session. Returns (session id, last reply, fields asked, everything the agent said)."""
    sid = engine.create_session(form_id, service_id, None).session_id
    reply = _past_the_explanation(engine, sid)
    asked: list[str] = []
    said: list[str] = [reply.agent_text]
    for _ in range(limit):
        if reply.state is AgentState.RENDER_PDF:
            break
        if reply.state is AgentState.OPTIONAL_PICK:
            text = "ના"  # no optional boxes
        elif reply.state in (AgentState.SECTION_READ_BACK, AgentState.FINAL_CONFIRM) or reply.needs_confirm:
            text = "હા"
        else:
            assert reply.state is AgentState.FILLING and reply.current_field, reply.state
            if reply.current_field not in asked:
                asked.append(reply.current_field)
            text = answers[reply.current_field]
        reply = engine.run_turn(sid, text, None, "typed")
        said.append(reply.agent_text)
    return sid, reply, asked, said


def _sample(pack: FormPack) -> dict[str, object]:
    """A value for every fillable box, for a print test."""
    by_type = {
        FieldType.NAME: "RAMESH KANJIBHAI PATEL",
        FieldType.DATE: "1991-04-17",
        FieldType.MOBILE_IN: "9876543210",
        FieldType.AADHAAR: AADHAAR,
        FieldType.PAN: "ABCPP1234K",
        FieldType.IFSC: "BARB0ANANDX",
        FieldType.PINCODE: "388001",
        FieldType.BOOL: True,
    }
    text = {"account_no": "12345678901234", "email": "RAMESH@EXAMPLE.COM", "state": "GUJARAT"}
    continuation = {ref for f in pack.fieldmap.fields for ref in f.render.wrap_to}
    values: dict[str, object] = {}
    for f in pack.fieldmap.fields:
        if f.render.leave_blank or f.id in continuation:
            continue
        if f.type is FieldType.ENUM:
            values[f.id] = next(iter(f.options or {}))
        elif f.type is FieldType.TEXT:
            values[f.id] = text.get(f.id, "12 GANDHI ROAD ANAND")
        else:
            values[f.id] = by_type[f.type]
    return values


# --- the packs themselves ------------------------------------------------------------


def test_every_pack_loads_with_no_error(registry: PackRegistry) -> None:
    assert registry.errors == []
    assert set(SCHEMES) <= set(registry.packs)


@pytest.mark.parametrize("form_id", SCHEMES)
def test_the_pdf_is_the_official_file_unchanged(registry: PackRegistry, form_id: str) -> None:
    pack = registry.packs[form_id]
    source = pack.source
    assert sha256_of(pack.pdf_path) == source.sha256
    assert pack.pdf_path.read_bytes()[:5] == b"%PDF-"
    assert len(PdfReader(pack.pdf_path).pages) == source.pages
    assert source.pdf_url is not None and source.pdf_url.host in OFFICIAL_HOSTS
    assert source.official_page is not None and source.official_page.host in OFFICIAL_HOSTS
    assert source.downloaded_at == DOWNLOADED
    assert source.verified is False and source.specimen is False and source.verification_note
    assert source.bank.code == SCHEMES[form_id][2]
    assert (pack.path / "README.md").is_file()


def test_the_apy_pack_does_not_claim_to_be_a_banks_form(registry: PackRegistry) -> None:
    source = registry.packs["pfrda_apy_registration"].source
    assert "any bank" in source.bank.name.en and "PFRDA" in source.bank.name.en
    assert "not one bank's form" in (source.verification_note or "")


@pytest.mark.parametrize("form_id", SCHEMES)
def test_required_fields_exist_and_every_field_is_unverified(registry: PackRegistry, form_id: str) -> None:
    pack = registry.packs[form_id]
    service_id = SCHEMES[form_id][0]
    assert list(pack.services) == [service_id]
    service = pack.services[service_id]
    for field_id in [*service.require, *service.optional, *service.skip]:
        fld = pack.fieldmap.get(field_id)
        assert fld is not None and not fld.render.leave_blank, field_id
    for fld in pack.fieldmap.fields:
        assert fld.verified is False, fld.id
        assert fld.label.en and fld.label.gu and fld.label.hi, fld.id
        for option in (fld.options or {}).values():
            assert option.en and option.gu and option.hi, fld.id
    # The Aadhaar box is typed as Aadhaar, so the engine masks it; no free-text box holds an ID number.
    assert pack.fieldmap.get("aadhaar").type is FieldType.AADHAAR
    assert not any("kyc" in f.id for f in pack.fieldmap.fields)


@pytest.mark.parametrize("form_id", SCHEMES)
def test_signature_and_bank_areas_are_blank_by_design(registry: PackRegistry, form_id: str) -> None:
    pack = registry.packs[form_id]
    blanks = [f for f in pack.fieldmap.fields if f.render.leave_blank]
    reasons = {f.render.reason for f in blanks}
    assert reasons == {"signature_required_in_person", "for_bank_use"}
    assert all(f.type is None and f.id.startswith("blank_") for f in blanks)
    service = pack.services[SCHEMES[form_id][0]]
    named = {*service.require, *service.optional, *service.force}
    assert not named & {f.id for f in blanks}

    values = _sample(pack)
    signature = next(f for f in blanks if f.render.reason == "signature_required_in_person")
    report = preflight.run(pack, {**values, signature.id: "X"}, required_ids=[], confirmed=True)
    assert "signature_marked" in {b.code for b in report.blockers}
    # The filler never draws in them either.
    result = filler.fill(pack, filler.apply_wrap(pack, values))
    assert not {f.id for f in blanks} & set(result.filled)


@pytest.mark.parametrize("form_id", SCHEMES)
def test_every_box_finds_its_label_and_prints(registry: PackRegistry, form_id: str) -> None:
    """A wrong anchor text or occurrence shows here as "anchor_not_found"."""
    pack = registry.packs[form_id]
    values = _sample(pack)
    result = filler.fill(pack, filler.apply_wrap(pack, values))
    assert result.issues == []
    assert set(values) <= set(result.filled)
    assert len(PdfReader(io.BytesIO(result.pdf)).pages) == pack.source.pages


def test_values_print_inside_their_table_cells(registry: PackRegistry) -> None:
    """PMJJBY, page 6: the two value columns lie between these printed rules (measured)."""
    pack = registry.packs["bob_pmjjby_consent"]
    result = filler.fill(pack, filler.apply_wrap(pack, _sample(pack)))
    top, bottom = 792.0 - 765.6, 792.0 - 403.6  # the table, measured from the top of the page

    with pdfplumber.open(io.BytesIO(result.pdf)) as doc:
        page = doc.pages[5]

        def inside(x0: float, x1: float) -> str:
            """The characters that lie wholly between two vertical rules, with no spaces."""
            return re.sub(r"\s+", "", page.within_bbox((x0, top, x1, bottom)).extract_text() or "")

        first_values, second_values = inside(185.5, 299.0), inside(431.2, 529.6)
        labels = inside(65.2, 185.5) + inside(299.0, 431.2)
    for value in ("388001", "12345678901234", "ABCPP1234K"):  # PIN code, account number, PAN
        assert value in first_values and value not in labels
    for value in ("9876543210", "BARB0ANANDX", AADHAAR):  # mobile, IFSC, Aadhaar
        assert value in second_values and value not in labels


# --- the conversation, end to end ----------------------------------------------------


@pytest.mark.parametrize("form_id", SCHEMES)
def test_a_typed_conversation_ends_in_a_pdf_with_todays_date(
    engine: ConversationEngine, registry: PackRegistry, form_id: str
) -> None:
    service_id = SCHEMES[form_id][0]
    today = india_today()
    answers = {**ANSWERS, "dob": _born(30, today)}
    sid, reply, asked, said = _converse(engine, form_id, service_id, answers)

    assert reply.state is AgentState.RENDER_PDF and engine.is_confirmed(sid)
    assert asked[0] == "dob"  # eligibility first, before anything else is asked
    assert "date" not in asked  # nobody is asked what day it is
    values = engine.session_values(sid)
    assert values["date"] == today.isoformat()
    assert values["aadhaar"] == AADHAAR
    # The Aadhaar number is never said in full, in either digit script.
    gujarati = AADHAAR.translate(str.maketrans("0123456789", "૦૧૨૩૪૫૬૭૮૯"))
    for text in said:
        squeezed = text.replace(" ", "")
        assert AADHAAR not in squeezed and gujarati not in squeezed

    built = render.build_filled_pdf(engine, registry, Settings.from_env({}), sid)  # raises on a blocker
    assert built.form_id == form_id and built.data[:5] == b"%PDF-"
    assert built.values["date"] == today.isoformat()
    assert len(PdfReader(io.BytesIO(built.data)).pages) > registry.packs[form_id].source.pages  # cover + form


def test_the_date_is_printed_beside_its_label(engine: ConversationEngine, registry: PackRegistry) -> None:
    today = india_today()
    sid, *_ = _converse(engine, "bob_pmjjby_consent", "pmjjby_enrol", {**ANSWERS, "dob": _born(30, today)})
    built = render.build_filled_pdf(engine, registry, Settings.from_env({}), sid)
    stamp = today.strftime("%d/%m/%Y")
    with pdfplumber.open(io.BytesIO(built.data)) as doc:
        page = next(p for p in doc.pages if any(w["text"] == "**Confirmed" for w in p.extract_words()))
        words = page.extract_words()
    label = next(w for w in words if w["text"] == "Date:")  # the citizen's, above the bank's
    # The date sits on the form's own "____" rule, so the page's text mixes the two.
    beside = sorted(
        (w for w in words if abs(w["bottom"] - label["bottom"]) < 6 and label["x1"] <= w["x0"] < 250),
        key=lambda w: w["x0"],
    )
    assert "".join(w["text"] for w in beside).replace("_", "") == stamp


def test_a_child_nominee_brings_the_guardian_boxes(engine: ConversationEngine) -> None:
    today = india_today()
    answers = {**ANSWERS, "dob": _born(30, today), "nominee_dob": _born(9, today)}
    sid, reply, asked, _ = _converse(engine, "bob_pmsby_consent", "pmsby_enrol", answers)
    assert reply.state is AgentState.RENDER_PDF
    assert {"guardian_name", "guardian_address", "guardian_relationship"} <= set(asked)
    assert "disability_details" not in asked  # the answer was "no"

    _, _, asked, _ = _converse(engine, "bob_pmsby_consent", "pmsby_enrol", {**ANSWERS, "dob": _born(30, today)})
    assert not {a for a in asked if a.startswith("guardian_")}


# --- eligibility is data, not code ---------------------------------------------------


@pytest.mark.parametrize("form_id", SCHEMES)
def test_the_age_rule_blocks_only_outside_the_range(registry: PackRegistry, form_id: str) -> None:
    service_id, _, _, low, high = SCHEMES[form_id]
    pack = registry.packs[form_id]
    today = dt.date(2026, 12, 2)

    def plan_at(age: int) -> planner.Plan:
        dob = dt.date(today.year - age, 6, 1).isoformat()
        return planner.plan(pack, service_id, {"dob": dob}, today)

    for age in (low, 30, high):
        inside = plan_at(age)
        assert inside.blocked == [] and inside.says == [] and len(inside.required) > 10
    for age in (low - 1, high + 1, 90):
        outside = plan_at(age)
        assert outside.required == ["dob"]
        assert "scheme_age_outside" in outside.says and "age_outside_scheme" in outside.fired_rules
        assert outside.forced == {"date": today.isoformat()}


@pytest.mark.parametrize("form_id", SCHEMES)
@pytest.mark.parametrize("too_old", [False, True])
def test_outside_the_age_range_the_agent_says_so_and_stops(
    engine: ConversationEngine, form_id: str, too_old: bool
) -> None:
    service_id, _, _, low, high = SCHEMES[form_id]
    today = india_today()
    sid = engine.create_session(form_id, service_id, None).session_id
    reply = _past_the_explanation(engine, sid)
    assert reply.current_field == "dob"
    born = dt.date.fromisoformat(_born(high + 5 if too_old else low - 3, today))
    engine.run_turn(sid, born.strftime("%d/%m/%Y"), None, "typed")
    reply = engine.run_turn(sid, "હા", None, "typed")
    assert t("scheme_age_outside", Language.GU) in reply.agent_text
    assert reply.state is not AgentState.FILLING and reply.current_field is None
    assert engine.session_plan(sid).required == ["dob"]
    # A wrong date of birth can still be corrected, and the questions come back.
    engine.run_turn(sid, "જન્મ તારીખ બદલો", None, "typed")
    engine.run_turn(sid, dt.date.fromisoformat(_born(30, today)).strftime("%d/%m/%Y"), None, "typed")
    reply = engine.run_turn(sid, "હા", None, "typed")
    assert reply.state is AgentState.FILLING and len(engine.session_plan(sid).required) > 10


def test_an_income_tax_payer_is_stopped_on_the_apy_form(engine: ConversationEngine, registry: PackRegistry) -> None:
    today = india_today()
    sid = engine.create_session("pfrda_apy_registration", "apy_register", None).session_id
    _past_the_explanation(engine, sid)
    engine.run_turn(sid, dt.date.fromisoformat(_born(30, today)).strftime("%d/%m/%Y"), None, "typed")
    reply = engine.run_turn(sid, "હા", None, "typed")
    assert reply.current_field == "income_tax_payer"  # asked second, before the long part
    engine.run_turn(sid, "હા", None, "typed")
    reply = engine.run_turn(sid, "હા", None, "typed")
    assert t("apy_tax_payer_not_eligible", Language.GU) in reply.agent_text
    assert engine.session_plan(sid).required == ["dob", "income_tax_payer"]
    # The form is refused: the conversation rests. No read-back, no final yes, no PDF.
    assert reply.state is AgentState.EXPLAIN_REQUIREMENTS and not reply.needs_confirm
    again = engine.run_turn(sid, "હા", None, "typed")  # A yes changes nothing here.
    assert again.state is AgentState.EXPLAIN_REQUIREMENTS
    assert not engine.get(sid).confirmed
    # The way back: "no", then the box that was wrong.
    reply = engine.run_turn(sid, "ના", None, "typed")
    assert reply.state is AgentState.EXPLAIN_REQUIREMENTS  # "Which box is wrong?"
    reply = engine.run_turn(sid, "ઇન્કમ ટેક્સ", None, "typed")
    assert reply.state is AgentState.FILLING and reply.current_field == "income_tax_payer"
    engine.run_turn(sid, "ના", None, "typed")
    reply = engine.run_turn(sid, "હા", None, "typed")
    assert reply.current_field == "account_no" and len(engine.session_plan(sid).required) > 10


def test_apy_rules_for_spouse_guardian_and_fatca(registry: PackRegistry) -> None:
    pack = registry.packs["pfrda_apy_registration"]
    today = dt.date(2026, 12, 2)
    base = {"dob": "1991-04-17", "income_tax_payer": "no"}
    single = planner.plan(pack, "apy_register", {**base, "marital_status": "single"}, today)
    married = planner.plan(pack, "apy_register", {**base, "marital_status": "married"}, today)
    assert "spouse_name" not in single.required and "spouse_name" in married.required
    child = planner.plan(pack, "apy_register", {**base, "nominee_dob": "2018-01-01"}, today, ["nominee_dob"])
    assert "guardian_name" in child.required
    assert "guardian_name" not in single.required
    fatca = planner.plan(pack, "apy_register", {**base, "fatca_applicable": "yes"}, today)
    assert fatca.says == ["apy_fatca_declaration_by_hand"] and fatca.blocked == []


def test_no_age_or_rupee_figure_is_written_into_the_spoken_strings(registry: PackRegistry) -> None:
    """The limits change by notification: they live in rules.json and the facts pack."""
    keys = {
        effect.split(":", 1)[1]
        for form_id in SCHEMES
        for rule in registry.packs[form_id].rules.values()
        for effect in rule.effects
        if effect.startswith("say:")
    }
    assert keys == {"scheme_age_outside", "apy_tax_payer_not_eligible", "apy_fatca_declaration_by_hand"}
    for key in keys:
        assert set(S[key]) == {"gu", "hi", "en", "mr"}
        for text in S[key].values():
            assert not re.search(r"[0-9૦-૯०-९₹]", text), key


# --- the dated facts -----------------------------------------------------------------


@pytest.fixture(scope="module")
def scheme_facts() -> facts.ProductRegistry:
    return facts.load_all(FACTS_DIR)


def test_the_facts_packs_load_and_every_fact_is_dated_and_sourced(scheme_facts: facts.ProductRegistry) -> None:
    assert scheme_facts.errors == []
    assert set(scheme_facts.packs) == {s[1] for s in SCHEMES.values()}
    for pack in scheme_facts.packs.values():
        assert pack.as_of == DOWNLOADED and pack.verified is False
        for fact in pack.facts:
            assert fact.as_of == DOWNLOADED and fact.verified is False
            host = fact.source_url.split("/")[2]
            assert host in ("jansuraksha.gov.in", *OFFICIAL_HOSTS), fact.key
            assert fact.say.gu and fact.say.hi and fact.say.en


@pytest.mark.parametrize("form_id", SCHEMES)
def test_the_rule_and_the_facts_pack_give_the_same_age_limits(
    registry: PackRegistry, scheme_facts: facts.ProductRegistry, form_id: str
) -> None:
    service_id, facts_id, bank_code, low, high = SCHEMES[form_id]
    # The id follows the engine's convention "<bank code>_<service id>".
    assert facts_id == f"{bank_code.lower()}_{service_id}"
    assert scheme_facts.packs[facts_id].bank_code == bank_code
    eligibility = scheme_facts.packs[facts_id].fact("eligibility")
    assert eligibility is not None and eligibility.value is not None
    assert (eligibility.value["age_from"], eligibility.value["age_to"]) == (low, high)
    rule = registry.packs[form_id].rules["age_outside_scheme"]
    assert rule.trigger == f"age(dob) < {low} or age(dob) > {high}"
    assert eligibility.source_url in (rule.note or "")


def test_the_premium_facts_match_what_the_official_form_prints(
    registry: PackRegistry, scheme_facts: facts.ProductRegistry
) -> None:
    """The amount a fact carries is the amount printed on the bank's own form."""
    for form_id, facts_id in (("bob_pmjjby_consent", "barb_pmjjby_enrol"), ("bob_pmsby_consent", "barb_pmsby_enrol")):
        premium = scheme_facts.packs[facts_id].fact("premium")
        assert premium is not None and premium.value is not None
        english = PdfReader(registry.packs[form_id].pdf_path).pages[4].extract_text()
        assert re.search(rf"Rs\.\s*{premium.value['annual_inr']}/-", english), form_id
        assert re.search(r"Rs\.?\s*two\s*lakhs", english, re.IGNORECASE), form_id
    assert scheme_facts.packs["barb_pmjjby_enrol"].fact("premium").value["annual_inr"] == 436
    assert scheme_facts.packs["barb_pmsby_enrol"].fact("premium").value["annual_inr"] == 20
    pension = scheme_facts.packs["pfrd_apy_register"].fact("pension")
    form_text = PdfReader(registry.packs["pfrda_apy_registration"].pdf_path).pages[0].extract_text()
    assert all(str(amount) in form_text for amount in pension.value["monthly_options_inr"])


def test_the_scheme_facts_are_not_in_the_live_registry() -> None:
    """They are stored, not spoken: the live "explain the account" step asks
    "do you want to open this account?", which is wrong for an insurance scheme."""
    live = facts.load_all()
    assert not {s[1] for s in SCHEMES.values()} & set(live.packs)
    for path in FACTS_DIR.glob("*.json"):
        assert json.loads(path.read_text(encoding="utf-8"))["product_id"] == path.stem


# --- the bank and the service question -----------------------------------------------


def _pick(engine: ConversationEngine, *texts: str):
    sid = engine.create_session().session_id
    reply = None
    for text in texts:
        reply = engine.run_turn(sid, text, None, "typed")
    return engine.get(sid), reply


def test_the_insurance_forms_are_two_more_bank_of_baroda_services(engine: ConversationEngine) -> None:
    state, reply = _pick(engine, "હા", "બરોડા")
    assert reply.state is AgentState.SERVICE_PICK and state.bank_code == "BARB"
    assert "PMJJBY" in reply.agent_text and "PMSBY" in reply.agent_text
    for said, form_id in (("જીવન જ્યોતિ", "bob_pmjjby_consent"), ("PMSBY", "bob_pmsby_consent"), ("સુરક્ષા વીમા", "bob_pmsby_consent")):
        state, reply = _pick(engine, "હા", "બરોડા", said)
        # The scheme is chosen; its facts are said first, then the form starts.
        assert state.form_id == form_id and reply.state is AgentState.EXPLAIN_PRODUCT
        state, reply = _pick(engine, "હા", "બરોડા", said, "હા")
        assert state.form_id == form_id and reply.current_field == "dob"
    # "વીમા" alone names both: the agent asks again and never guesses.
    state, reply = _pick(engine, "હા", "બરોડા", "વીમા")
    assert reply.state is AgentState.SERVICE_PICK and state.form_id is None
    # The services that were there before still answer to their own words.
    state, _ = _pick(engine, "હા", "બરોડા", "NEFT")
    assert state.form_id == "bob_neft_rtgs_slip"


def test_the_pension_form_is_reached_from_the_bank_question(engine: ConversationEngine) -> None:
    _, reply = _pick(engine, "હા")
    assert reply.state is AgentState.BANK_PICK
    # Banks first, the scheme form last.
    assert reply.agent_text.index("બરોડા") < reply.agent_text.index("અટલ પેન્શન")
    for said in ("અટલ પેન્શન", "APY", "atal pension yojana"):
        state, reply = _pick(engine, "હા", said)
        assert state.form_id == "pfrda_apy_registration" and reply.current_field == "dob"
    state, _ = _pick(engine, "હા", "બેંક ઓફ બરોડા")
    assert state.bank_code == "BARB" and state.form_id is None
