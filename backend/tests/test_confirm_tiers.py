"""A shorter conversation with the same checks.

F-1: a low-risk box (a date, a PIN code, a choice, a line of address) is
written at once and echoed with the next question; "no" takes it back. A
mobile number, a name, an amount and the like still wait for a yes.

F-2: the read-back goes part by part, and a correction re-reads one part.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.agent import readback
from app.agent.orchestrator import ConversationEngine
from app.agent.planner import plan
from app.agent.strings import t
from app.db.store import SessionStore
from app.forms.models import AgentState, FieldType, Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)
HINT_EN = t("implicit_hint", Language.EN)


def _engine(packs_dir, mode: str) -> ConversationEngine:
    return ConversationEngine(
        SessionStore(":memory:"), load_all(packs_dir), today=lambda: TODAY, confirm_mode=mode
    )


@pytest.fixture
def tiered(mock_packs) -> ConversationEngine:
    return _engine(mock_packs, "tiered")


@pytest.fixture
def explicit(mock_packs) -> ConversationEngine:
    return _engine(mock_packs, "all_explicit")


@pytest.fixture(scope="module")
def bob():
    return load_pack(PACKS_DIR / "bob_aof_individual")


def talk(engine: ConversationEngine, sid: str, *texts: str):
    r = None
    for text in texts:
        r = engine.run_turn(sid, text, None, "typed")
    return r


def start(engine: ConversationEngine) -> str:
    sid = engine.create_session(language=Language.EN).session_id
    talk(engine, sid, "yes", "Ramesh Patel", "yes")  # consent, the name, its yes
    return sid


# --- F-1: which box needs a yes ---------------------------------------------


def test_tiers_by_type(bob) -> None:
    tier = {f.id: readback.confirm_tier(f) for f in bob.fieldmap.fields if f.type is not None}
    assert tier["mobile"] == tier["applicant_first_name"] == tier["annual_income"] == "explicit"
    assert tier["dob"] == tier["gender"] == tier["address_pincode"] == tier["address_line_1"] == "implicit"


def test_an_account_number_box_is_explicit_and_the_pack_may_override() -> None:
    neft = load_pack(PACKS_DIR / "bob_neft_rtgs_slip")
    account = neft.fieldmap.get("beneficiary_account_no")
    assert account.type is FieldType.TEXT
    assert readback.confirm_tier(account) == "explicit"
    assert readback.confirm_tier(account.model_copy(update={"confirm": "implicit"})) == "implicit"
    date = neft.fieldmap.get("date")
    assert readback.confirm_tier(date.model_copy(update={"confirm": "explicit"})) == "explicit"


def test_a_name_still_waits_for_a_yes(tiered) -> None:
    sid = tiered.create_session(language=Language.EN).session_id
    r = talk(tiered, sid, "yes", "Ramesh Patel")
    assert r.needs_confirm and r.current_field == "full_name"
    assert "full_name" not in tiered.get(sid).values


def test_a_date_is_written_at_once_and_echoed_with_the_next_question(tiered) -> None:
    sid = start(tiered)
    r = talk(tiered, sid, "17/04/1991")
    state = tiered.get(sid)
    assert state.values["dob"] == "1991-04-17"
    assert state.pending is None
    assert r.current_field == "gender" and not r.needs_confirm
    assert "1991" in r.agent_text  # The echo.
    assert HINT_EN in r.agent_text  # Said the first time...
    assert [u.field_id for u in r.form_updates] == ["dob"]
    r = talk(tiered, sid, "male")
    assert HINT_EN not in r.agent_text  # ...and only once.
    assert tiered.get(sid).values["gender"] == "M"


def test_a_mobile_number_still_waits_for_a_yes(tiered) -> None:
    sid = start(tiered)
    r = talk(tiered, sid, "17/04/1991", "male", "9876543210")
    assert r.needs_confirm and r.current_field == "mobile"
    assert "mobile" not in tiered.get(sid).values


def test_no_takes_the_last_box_back(tiered) -> None:
    sid = start(tiered)
    talk(tiered, sid, "17/04/1991")
    r = talk(tiered, sid, "no")
    assert r.current_field == "dob"
    assert "dob" not in tiered.get(sid).values
    assert any(u.field_id == "dob" and u.value is None for u in r.form_updates)


def test_no_with_a_new_value_replaces_the_last_box(tiered) -> None:
    sid = start(tiered)
    talk(tiered, sid, "17/04/1991")
    r = talk(tiered, sid, "no, 18/04/1991")
    assert tiered.get(sid).values["dob"] == "1991-04-18"
    assert r.current_field == "gender"


def test_a_wrong_word_also_takes_the_last_box_back(tiered) -> None:
    sid = start(tiered)
    talk(tiered, sid, "17/04/1991")
    r = talk(tiered, sid, "wrong")
    assert r.current_field == "dob"


def test_a_bare_yes_after_an_echo_is_not_an_error(tiered) -> None:
    """People say "yes" to the echo out of habit. The open question simply comes again."""
    sid = start(tiered)
    asked = talk(tiered, sid, "17/04/1991", "male")  # gender written; mobile is the open question
    assert asked.current_field == "mobile"
    r = talk(tiered, sid, "yes")
    assert r.current_field == "mobile"
    assert tiered.get(sid).retries.get("mobile", 0) == 0
    assert tiered.get(sid).values["gender"] == "M"


def test_no_answers_the_open_question_when_that_is_a_choice(tiered) -> None:
    """After the date, the open question is the gender: "no" is not about the date then."""
    sid = start(tiered)
    talk(tiered, sid, "17/04/1991")
    r = talk(tiered, sid, "female")
    assert tiered.get(sid).values["dob"] == "1991-04-17"
    assert tiered.get(sid).values["gender"] == "F"
    assert r.current_field == "mobile"


def test_the_undo_lasts_one_turn_only(tiered) -> None:
    sid = start(tiered)
    talk(tiered, sid, "17/04/1991", "male")  # two boxes written, the mobile is open
    talk(tiered, sid, "9876543210")  # held for a yes
    r = talk(tiered, sid, "no")  # rejects the mobile, not the gender
    assert r.current_field == "mobile"
    assert tiered.get(sid).values["gender"] == "M"


def test_a_date_that_changes_the_plan_waits_for_a_yes(tiered) -> None:
    """Under 18 brings in a guardian. That must be agreed to, not slipped in."""
    sid = start(tiered)
    r = talk(tiered, sid, "17/04/2015")
    assert r.needs_confirm and r.current_field == "dob"
    assert "dob" not in tiered.get(sid).values


def test_a_rewrite_by_the_model_always_waits_for_a_yes(mock_packs) -> None:
    engine = ConversationEngine(
        SessionStore(":memory:"),
        load_all(mock_packs),
        today=lambda: TODAY,
        confirm_mode="tiered",
        assist=lambda field, text, lang: "17/04/1991" if field.id == "dob" else None,
    )
    sid = start(engine)
    r = talk(engine, sid, "the day after the sixteenth of that spring month")
    assert r.needs_confirm and r.current_field == "dob"


def test_all_explicit_mode_keeps_a_yes_for_every_box(explicit) -> None:
    sid = start(explicit)
    r = talk(explicit, sid, "17/04/1991")
    assert r.needs_confirm and r.current_field == "dob"
    assert "dob" not in explicit.get(sid).values


def test_the_specimen_form_takes_fewer_turns(tiered, explicit) -> None:
    def turns(engine: ConversationEngine, answers: list[str]) -> int:
        sid = engine.create_session(language=Language.EN).session_id
        r = talk(engine, sid, *answers)
        assert r.state is AgentState.RENDER_PDF and engine.get(sid).confirmed
        return engine.get(sid).turns

    old = turns(explicit, ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes", "yes"])
    new = turns(tiered, ["yes", "Ramesh Patel", "yes", "17/04/1991", "male", "9876543210", "yes", "yes", "yes"])
    assert (old, new) == (11, 9)


def test_every_box_is_still_read_back_before_the_final_yes(tiered) -> None:
    sid = start(tiered)
    r = talk(tiered, sid, "17/04/1991", "male", "9876543210", "yes")
    assert r.state is AgentState.SECTION_READ_BACK
    for shown in ("RAMESH PATEL", "17/04/1991", "9876543210"):
        assert shown in r.agent_text


# --- F-2: the read-back in parts ----------------------------------------------


def test_the_bank_form_is_read_back_in_parts_of_at_most_five(bob) -> None:
    required = plan(bob, "savings_regular", {}, TODAY).required
    all_parts = readback.parts(bob, required)
    assert len(required) >= 20
    assert len(all_parts) >= 4
    assert all(1 <= len(part) <= readback.MAX_PART for part in all_parts)
    assert [i for part in all_parts for i in part] == required  # Same boxes, same order.


def test_an_address_block_stays_in_one_part(bob) -> None:
    required = plan(bob, "savings_regular", {}, TODAY).required
    all_parts = readback.parts(bob, required)
    for block in (
        ["address_line_1", "city_state", "address_pincode"],
        ["perm_line_1", "perm_city_state", "perm_country", "perm_pincode"],
    ):
        assert any(all(i in part for i in block) for part in all_parts)


def test_open_part_is_the_first_one_with_an_unaccepted_box() -> None:
    all_parts = [["a", "b"], ["c"], ["d", "e"]]
    assert readback.open_part(all_parts, []) == (0, ["a", "b"])
    assert readback.open_part(all_parts, ["a", "b"]) == (1, ["c"])
    assert readback.open_part(all_parts, ["a", "b", "c", "d"]) == (2, ["d", "e"])
    assert readback.open_part(all_parts, ["a", "b", "c", "d", "e"]) is None


def test_a_short_form_is_read_back_in_one_sentence_as_before(tiered) -> None:
    sid = start(tiered)
    r = talk(tiered, sid, "17/04/1991", "male", "9876543210", "yes")
    assert r.state is AgentState.SECTION_READ_BACK
    assert r.agent_text.startswith("The form says:")
    assert talk(tiered, sid, "yes").state is AgentState.FINAL_CONFIRM


@pytest.fixture
def filled_bob():
    """The 21-box bank form with every required value in place, at the read-back."""
    engine = ConversationEngine(
        SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY, confirm_mode="tiered"
    )
    sid = engine.create_session(
        form_id="bob_aof_individual", service_id="savings_regular", language=Language.EN
    ).session_id
    state = engine.get(sid)
    pack = engine.packs.get("bob_aof_individual")
    sample = {
        FieldType.NAME: "RAMESH", FieldType.DATE: "1991-04-17", FieldType.MOBILE_IN: "9876543210",
        FieldType.PINCODE: "380001", FieldType.INR_AMOUNT: 150000, FieldType.TEXT: "NAVRANGPURA",
    }
    for field_id in plan(pack, "savings_regular", {}, TODAY).required:
        field = pack.fieldmap.get(field_id)
        state.values[field_id] = next(iter(field.options)) if field.type is FieldType.ENUM else sample[field.type]
    state.consent = state.explained = state.optional_done = True
    state.product_stage = "done"
    engine.store.save(state)
    return engine, sid


def test_the_long_form_needs_a_yes_for_each_part(filled_bob) -> None:
    engine, sid = filled_bob
    r = talk(engine, sid, "hmm")  # Not a yes or a no: the agent reads the open part.
    assert r.state is AgentState.SECTION_READ_BACK
    assert "Part 1 of " in r.agent_text
    seen = 1
    while True:
        r = talk(engine, sid, "yes")
        if r.state is not AgentState.SECTION_READ_BACK:
            break
        seen += 1
        assert r.agent_text.startswith(f"Part {seen} of ")
    assert seen >= 4
    assert r.state is AgentState.FINAL_CONFIRM
    assert engine.get(sid).read_back_ok


def test_one_correction_re_reads_one_part_only(filled_bob) -> None:
    engine, sid = filled_bob
    talk(engine, sid, "hmm")
    while talk(engine, sid, "yes").state is AgentState.SECTION_READ_BACK:
        pass
    accepted_before = set(engine.get(sid).read_ok)

    r = talk(engine, sid, "no, the mobile number is wrong")  # at the final question
    assert r.current_field == "mobile"
    assert set(engine.get(sid).read_ok) == accepted_before - {"mobile"}
    talk(engine, sid, "9876500000")
    r = talk(engine, sid, "yes")
    assert r.state is AgentState.SECTION_READ_BACK
    assert "9876500000" in r.agent_text
    assert "RAMESH" not in r.agent_text  # The names are in another part: not read again.
    r = talk(engine, sid, "yes")
    assert r.state is AgentState.FINAL_CONFIRM  # One part, one yes, and we are back.


def test_no_at_a_part_asks_which_box_and_looks_in_that_part_first(filled_bob) -> None:
    engine, sid = filled_bob
    talk(engine, sid, "hmm")
    talk(engine, sid, "yes")  # Part 1, the names. Part 2 (date of birth ... mobile) is open now.
    r = talk(engine, sid, "no")
    assert r.state is AgentState.SECTION_READ_BACK and not r.needs_confirm
    r = talk(engine, sid, "mobile")
    assert r.current_field == "mobile" and r.state is AgentState.FILLING
    assert "mobile" not in engine.get(sid).values
    assert "applicant_first_name" in engine.get(sid).read_ok  # Part 1 keeps its yes.


# --- through the application ---------------------------------------------------


def test_the_app_runs_tiered_by_default_and_all_explicit_on_request(monkeypatch, keyless_settings, mock_packs) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    def after_the_date(mode: str | None) -> dict:
        if mode is None:
            monkeypatch.delenv("CONFIRM_MODE", raising=False)
        else:
            monkeypatch.setenv("CONFIRM_MODE", mode)
        with TestClient(create_app(settings=keyless_settings, packs_dir=mock_packs)) as client:
            sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
            body = {}
            for text in ["yes", "Ramesh Patel", "yes", "17/04/1991"]:
                body = client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()
            return body

    default = after_the_date(None)
    assert default["current_field"] == "gender" and default["needs_confirm"] is False
    old = after_the_date("all_explicit")
    assert old["current_field"] == "dob" and old["needs_confirm"] is True


def test_a_full_tiered_session_renders_the_pdf(monkeypatch, keyless_settings, mock_packs) -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    monkeypatch.setenv("CONFIRM_MODE", "tiered")
    with TestClient(create_app(settings=keyless_settings, packs_dir=mock_packs)) as client:
        sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
        for text in ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "પુરુષ", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]:
            client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
        r = client.post(f"/api/sessions/{sid}/render", json={})
        assert r.status_code == 200
        assert r.content.startswith(b"%PDF")
