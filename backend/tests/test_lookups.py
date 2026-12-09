"""F-3: the PIN code says the city and the state; the customer only says yes."""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

import pytest

from app.agent.orchestrator import ConversationEngine
from app.agent.planner import plan
from app.db.store import SessionStore
from app.forms import crosscheck, lookups
from app.forms.models import Language
from app.forms.pack import PACKS_DIR, load_all, load_pack

TODAY = dt.date(2026, 11, 29)
SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "build_lookups.py"


def _script():
    spec = importlib.util.spec_from_file_location("build_lookups", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules["build_lookups"] = module
    spec.loader.exec_module(module)
    return module


# --- the shipped PIN code file ---------------------------------------------------


def test_the_pin_code_file_says_where_it_came_from() -> None:
    source = lookups.sources()["pincodes.json"]
    assert source["url"].startswith("https://data.gov.in/")
    assert len(source["sha256"]) == 64 and source["built_on"]
    assert source["pin_codes"] > 15_000


def test_known_pin_codes_give_their_district_and_state() -> None:
    assert lookups.pin_info("380001") == ("AHMEDABAD", "GUJARAT")
    assert lookups.pin_info("388001") == ("ANAND", "GUJARAT")
    assert lookups.place_text("388001") == "ANAND, GUJARAT"
    assert lookups.pin_info("492001") == ("RAIPUR", "CHHATTISGARH")  # The directory's spelling is corrected.


def test_an_unknown_pin_code_is_unknown() -> None:
    assert lookups.pin_info("999999") is None and lookups.place_text("999999") is None
    assert lookups.place_text("") is None


def test_where_the_directory_cannot_be_sure_it_says_nothing() -> None:
    """A missing value is asked. A wrong one would be printed on a bank form."""
    district, state = lookups.pin_info("500001")  # Hyderabad: Andhra Pradesh in the old file, Telangana today.
    assert district == "HYDERABAD" and state is None
    assert lookups.place_text("500001") is None
    assert lookups.pin_info("194101")[1] is None  # Leh: Ladakh since 2019.
    assert lookups.pin_info("110001") == (None, "DELHI")  # One PIN code, two districts.
    assert lookups.place_text("110001") is None


def test_no_ifsc_file_is_shipped_and_the_lookup_says_unknown() -> None:
    """The Reserve Bank's files could not be downloaded automatically; nothing was made up in their place."""
    assert not (lookups.DATA_DIR / "ifsc.json").exists()
    assert lookups.ifsc_bank("SBIN0001234") is None and lookups.ifsc_branch("SBIN0001234") is None


# --- the build script ----------------------------------------------------------------


def test_the_pin_builder_drops_what_is_ambiguous_or_stale(tmp_path) -> None:
    csv = tmp_path / "pins.csv"
    csv.write_text(
        "officename,pincode,officeType,Deliverystatus,divisionname,regionname,circlename,Taluk,Districtname,statename \n"
        "A B.O,388001,B.O,Delivery,x,x,x,x,Anand,GUJARAT \n"
        "B S.O,388001,S.O,Delivery,x,x,x,x,Anand,GUJARAT \n"
        "C B.O,110001,B.O,Delivery,x,x,x,x,New Delhi,DELHI \n"
        "D B.O,110001,B.O,Delivery,x,x,x,x,Central Delhi,DELHI \n"
        "E B.O,500001,B.O,Delivery,x,x,x,x,Hyderabad,ANDHRA PRADESH \n"
        "F B.O,515001,B.O,Delivery,x,x,x,x,Ananthapur,ANDHRA PRADESH \n"
        "G B.O,492001,B.O,Delivery,x,x,x,x,Raipur,CHATTISGARH \n"
        "H B.O,12,B.O,Delivery,x,x,x,x,Nowhere,GUJARAT \n",
        encoding="latin-1",
    )
    data = _script().build_pincodes(csv, today=TODAY)
    assert data["pins"] == {
        "110001": [None, "DELHI"],
        "388001": ["ANAND", "GUJARAT"],
        "492001": ["RAIPUR", "CHHATTISGARH"],
        "500001": ["HYDERABAD", None],
        "515001": ["ANANTHAPUR", "ANDHRA PRADESH"],
    }
    assert data["_source"]["rows_read"] == 7 and data["_source"]["built_on"] == "2026-11-29"
    assert len(data["_source"]["sha256"]) == 64


def _xlsx(path: Path, rows: list[list[str]]) -> None:
    """A minimal .xlsx with inline strings, as the builder must read without any library."""
    cells = "".join(
        "<row>"
        + "".join(
            f'<c r="{chr(65 + c)}{r + 1}" t="inlineStr"><is><t>{value}</t></is></c>' for c, value in enumerate(row)
        )
        + "</row>"
        for r, row in enumerate(rows)
    )
    sheet = (
        '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{cells}</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as book:
        book.writestr("xl/worksheets/sheet1.xml", sheet)


def test_the_ifsc_builder_reads_the_rbi_layout_without_a_spreadsheet_library(tmp_path) -> None:
    _xlsx(
        tmp_path / "IFCB2009_01.xlsx",
        [
            ["BANK", "IFSC", "BRANCH", "ADDRESS", "CITY1", "CITY2", "STATE"],
            ["STATE BANK OF INDIA", "SBIN0001234", "ANAND MAIN", "STATION ROAD", "ANAND", "ANAND", "GUJARAT"],
            ["STATE BANK OF INDIA", "not-a-code", "X", "X", "X", "X", "X"],
        ],
    )
    (tmp_path / "IFCB2009_02.xlsx").write_text("<!DOCTYPE html><html>blocked</html>", encoding="utf-8")
    data = _script().build_ifsc(tmp_path, today=TODAY)
    assert data["banks"] == {"SBIN": "STATE BANK OF INDIA"}
    assert data["branches"] == {"SBIN0001234": ["ANAND MAIN", "ANAND"]}
    assert data["_source"]["files_unreadable"] == ["IFCB2009_02.xlsx"]  # A web page saved as .xlsx is reported, not read.


def test_an_ifsc_file_is_used_when_it_exists(tmp_path, monkeypatch) -> None:
    (tmp_path / "ifsc.json").write_text(
        json.dumps({"_source": {"files": 1}, "banks": {"SBIN": "STATE BANK OF INDIA"}, "branches": {"SBIN0001234": ["ANAND MAIN", "ANAND"]}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(lookups, "DATA_DIR", tmp_path)
    lookups._load.cache_clear()
    try:
        assert lookups.ifsc_bank("sbin0001234") == "STATE BANK OF INDIA"
        assert lookups.ifsc_branch("SBIN0001234") == ("ANAND MAIN", "ANAND")
        assert lookups.pin_info("388001") is None  # No PIN file in this directory: unknown, not an error.
    finally:
        lookups._load.cache_clear()


# --- the order of the questions ----------------------------------------------------------


def test_the_pin_code_is_asked_before_the_city_and_state() -> None:
    bob = load_pack(PACKS_DIR / "bob_aof_individual")
    order = plan(bob, "savings_regular", {}, TODAY).required
    for pin, place in (("address_pincode", "city_state"), ("perm_pincode", "perm_city_state"), ("comm_pincode", "comm_city_state")):
        assert order.index(place) == order.index(pin) + 1
    assert len(order) == len(set(order)) == 19  # The same boxes, each once.


# --- in the conversation --------------------------------------------------------------------


def _at_the_address(mode: str = "all_explicit") -> tuple[ConversationEngine, str]:
    engine = ConversationEngine(
        SessionStore(":memory:"), load_all(PACKS_DIR), today=lambda: TODAY, confirm_mode=mode
    )
    sid = engine.create_session("bob_aof_individual", "savings_regular", Language.EN).session_id
    state = engine.get(sid)
    state.consent = state.explained = True
    state.product_stage = "done"
    state.values = {
        "applicant_first_name": "RAMESH", "applicant_last_name": "PATEL",
        "father_first_name": "MAHESH", "father_last_name": "PATEL",
        "dob": "1991-04-17", "gender": "M", "marital_status": "married", "mobile": "9876543210",
        "address_line_1": "12 GANDHI ROAD",
    }
    engine.store.save(state)
    return engine, sid


def test_the_city_and_state_are_offered_from_the_pin_code_and_one_yes_fills_them() -> None:
    engine, sid = _at_the_address()
    r = engine.run_turn(sid, "388001", None, "typed")
    assert r.current_field == "address_pincode" and r.needs_confirm
    r = engine.run_turn(sid, "yes", None, "typed")
    assert r.current_field == "city_state" and r.needs_confirm
    assert "From the PIN code" in r.agent_text and "ANAND, GUJARAT" in r.agent_text
    assert "city_state" not in engine.get(sid).values  # Offered, not written.
    r = engine.run_turn(sid, "yes", None, "typed")
    assert engine.get(sid).values["city_state"] == "ANAND, GUJARAT"
    assert r.current_field == "perm_line_1"


def test_no_asks_the_box_plainly_and_never_offers_again() -> None:
    engine, sid = _at_the_address()
    engine.run_turn(sid, "388001", None, "typed")
    engine.run_turn(sid, "yes", None, "typed")
    r = engine.run_turn(sid, "no", None, "typed")
    assert r.current_field == "city_state" and not r.needs_confirm
    assert "From the PIN code" not in r.agent_text
    assert engine.get(sid).derive_declined == ["city_state"]
    r = engine.run_turn(sid, "Vasad, Gujarat", None, "typed")
    assert r.needs_confirm and "VASAD" in r.agent_text.upper()


def test_another_place_said_at_the_offer_replaces_it() -> None:
    engine, sid = _at_the_address()
    engine.run_turn(sid, "388001", None, "typed")
    engine.run_turn(sid, "yes", None, "typed")
    r = engine.run_turn(sid, "no, Vasad, Gujarat", None, "typed")
    assert r.current_field == "city_state" and r.needs_confirm and "VASAD" in r.agent_text.upper()
    assert "From the PIN code" not in r.agent_text  # This one is the customer's own.


def test_a_pin_code_the_directory_is_unsure_of_asks_as_before() -> None:
    engine, sid = _at_the_address()
    engine.run_turn(sid, "500001", None, "typed")  # Hyderabad: the state is not sure.
    r = engine.run_turn(sid, "yes", None, "typed")
    assert r.current_field == "city_state" and not r.needs_confirm
    assert "From the PIN code" not in r.agent_text


def test_in_tiered_mode_the_offer_still_waits_for_a_yes() -> None:
    engine, sid = _at_the_address("tiered")
    r = engine.run_turn(sid, "388001", None, "typed")  # A PIN code is written at once...
    assert engine.get(sid).values["address_pincode"] == "388001"
    assert r.current_field == "city_state" and r.needs_confirm  # ...the offered place is not.


# --- the cross-check uses the directory ----------------------------------------------------


def test_the_directory_decides_the_state_where_it_is_sure() -> None:
    bob = load_pack(PACKS_DIR / "bob_aof_individual")

    def codes(pin: str, place: str) -> list[str]:
        return [f.code for f in crosscheck.run(bob, {"address_pincode": pin, "city_state": place}, today=TODAY)]

    assert codes("388001", "ANAND, GUJARAT") == []
    assert codes("388001", "PUNE, MAHARASHTRA") == ["pin_state_mismatch"]
    assert codes("403001", "PANAJI, GOA") == []
    assert codes("403001", "PUNE, MAHARASHTRA") == ["pin_state_mismatch"]  # The region allows both; the directory knows it is Goa.
    assert codes("500001", "HYDERABAD, TELANGANA") == []  # Unsure in the directory: the region rule applies.
