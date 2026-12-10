"""Changing a box at the end of the form: at the read-back and at the last question.

Found by filling the customer request form and changing things at the end
(10 December 2026). The same engine serves the website and the phone, so each
case runs on both channels.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.forms.models import Language
from app.main import create_app

GU = Language("gu-IN")
ANSWERS = {
    "branch": "રાજકોટ મુખ્ય શાખા", "applicant_name": "પ્રજ્ઞેશ બિપિનભાઈ બોરડ", "account_no": "૧૨૩૪૦૧૦૦૦૫૬૭૮",
    "mobile": "9876543210", "addr_kind": "બંને", "new_address_line_1": "બાવન, ગાંધી રોડ, સરદાર નગર",
    "new_address_pincode": "360311", "address_proof": "આધાર",
}


@pytest.fixture(params=["tiered", "all_explicit"])
def engine(request, monkeypatch):
    """Both ways of confirming: "tiered" as the live app runs, and a yes after every box."""
    monkeypatch.setenv("CONFIRM_MODE", request.param)
    with TestClient(create_app(settings=Settings.from_env({}), session_db=":memory:")) as c:
        yield c.app.state.engine


def _to_read_back(engine, channel: str) -> str:
    """Fill the form and stop at its end: the read-back, or the last question."""
    sid = engine.create_session("bob_customer_request_gu", "address_change", GU, channel=channel).session_id
    text = "હા"
    for _ in range(70):
        r = engine.run_turn(sid, text, source="voice")
        # A caller who said yes to every box one by one is not read it all again:
        # the end of the form is then the last question.
        if str(getattr(r.state, "value", r.state)) in ("SECTION_READ_BACK", "FINAL_CONFIRM"):
            return sid
        text = "હા" if r.needs_confirm or not r.current_field else ANSWERS.get(r.current_field, "ના")
    raise AssertionError("never reached the read-back")


def _say(engine, sid: str, *texts: str):
    r = None
    for text in texts:
        r = engine.run_turn(sid, text, source="voice")
    return r


CHANNELS = pytest.mark.parametrize("channel", ["web", "phone"])


@CHANNELS
def test_a_choice_box_named_with_a_change_word_does_not_loop(engine, channel) -> None:
    """ "કયું સરનામું બદલવું છે" after "ના": every answer was then asked "which box?" again."""
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "ના", "કયું સરનામું બદલવું છે")
    assert r.current_field == "addr_kind"
    _say(engine, sid, "કાયમી", "હા")
    assert engine.get(sid).values["addr_kind"] == "permanent"


@CHANNELS
def test_a_new_pin_code_brings_its_own_city(engine, channel) -> None:
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "ના", "પિન કોડ", "364001")
    if r.current_field == "new_address_pincode":
        r = _say(engine, sid, "હા")  # a yes after every box
    assert r.current_field == "new_address_city_state" and "BHAVNAGAR" in r.agent_text
    _say(engine, sid, "હા")
    assert engine.get(sid).values["new_address_city_state"] == "BHAVNAGAR, GUJARAT"


@CHANNELS
def test_no_and_the_box_in_one_sentence(engine, channel) -> None:
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "ના, સરનામું ખોટું છે")
    assert "નવું સરનામું" in r.agent_text and r.needs_confirm  # "do you want to change the new address?"
    r = _say(engine, sid, "હા")
    assert r.current_field == "new_address_line_1"


@CHANNELS
def test_a_word_that_fits_two_boxes_is_asked_about_one_at_a_time(engine, channel) -> None:
    """ "નામ" changed the branch to the customer's name. Now: the person's name first, yes or no."""
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "ના", "નામ")
    assert "પૂરું નામ" in r.agent_text and r.current_field is None
    r = _say(engine, sid, "ના")
    assert "શાખાનું નામ" in r.agent_text
    r = _say(engine, sid, "હા")
    assert r.current_field == "branch"


@CHANNELS
def test_the_box_and_its_new_value_in_one_sentence(engine, channel) -> None:
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "મોબાઇલ નંબર 9998887776 કરો")
    assert r.current_field == "mobile" and r.needs_confirm
    _say(engine, sid, "હા")
    assert engine.get(sid).values["mobile"] == "9998887776"


@CHANNELS
def test_half_a_box_name_asks_before_changing(engine, channel) -> None:
    sid = _to_read_back(engine, channel)
    r = _say(engine, sid, "પિન બદલો")
    assert "પિન કોડ" in r.agent_text and r.needs_confirm and r.current_field is None
    assert engine.get(sid).values["new_address_pincode"] == "360311"  # nothing changed yet
    r = _say(engine, sid, "હા")
    assert r.current_field == "new_address_pincode"


@CHANNELS
def test_no_at_the_last_question_with_the_name(engine, channel) -> None:
    sid = _to_read_back(engine, channel)
    for _ in range(6):
        if str(engine.get(sid).state) == "FINAL_CONFIRM":
            break
        r = _say(engine, sid, "હા")
        if str(getattr(r.state, "value", r.state)) == "FINAL_CONFIRM":
            break
    r = _say(engine, sid, "ના, મારું નામ ખોટું છે")
    assert "પૂરું નામ" in r.agent_text
    r = _say(engine, sid, "હા", "રમેશ પટેલ", "હા")
    assert engine.get(sid).values["applicant_name"] == "RAMESH PATEL"
    assert engine.get(sid).values["branch"] == "RAJKOT MUKHYA SHAKHA"


@CHANNELS
def test_a_city_said_in_own_words_stays_when_the_pin_changes(engine, channel) -> None:
    """Only a city taken from the old PIN code is offered again; the customer's own words stay."""
    sid = _to_read_back(engine, channel)
    s = engine.get(sid)
    s.values["new_address_city_state"] = "MY OWN TOWN"
    engine.store.save(s)
    _say(engine, sid, "ના", "પિન કોડ", "364001", "હા")
    assert engine.get(sid).values["new_address_pincode"] == "364001"
    assert engine.get(sid).values["new_address_city_state"] == "MY OWN TOWN"


def test_a_box_name_heard_with_a_long_vowel_is_still_the_box() -> None:
    """Speech-to-text wrote "મોબાઈલ" for the label's "મોબાઇલ": no box was found."""
    from app.agent.intents import match_field_by_label
    from app.forms.pack import PACKS_DIR, load_all
    from app.language.normalize import tokens

    fields = load_all(PACKS_DIR).get("bob_customer_request_gu").fieldmap.fields
    assert match_field_by_label(tokens("મોબાઈલ નંબર 9998887776 કરો."), fields)[0] == "mobile"
    assert match_field_by_label(tokens("મોબાઇલ નંબર"), fields)[0] == "mobile"
    assert match_field_by_label(tokens("ઈમેલ સરનામું"), fields)[0] == "email"


def test_address_alone_is_the_home_address_not_the_email(engine) -> None:
    """ "Address." was asked "do you want to change the email address?" (website test, 10 December 2026).

    On the account form the email box comes before the addresses, as in that session.
    """
    from types import SimpleNamespace

    from app.forms.models import AgentState

    sid = engine.create_session("bob_aof_individual", "savings_regular", GU).session_id
    s = engine.get(sid)
    s.values.update({"mobile": "9876543210", "email": "RAMESH@GMAIL.COM", "address_line_1": "12 GANDHI ROAD",
                     "address_pincode": "388001", "perm_line_1": "12 GANDHI ROAD"})
    s.extra_fields = [*s.extra_fields, "email"]  # added by the customer, as in that session
    pack = engine.packs.get("bob_aof_individual")
    order = [f.id for f in pack.fieldmap.fields]
    assert order.index("email") < order.index("address_line_1")
    p = engine._plan(s, pack)
    step = SimpleNamespace(state=AgentState.FINAL_CONFIRM)
    _, guesses = engine._named_box(s, pack, p, step, "Address.")
    assert guesses and guesses[0] != "email" and guesses[-1] == "email", guesses
    _, guesses = engine._named_box(s, pack, p, step, "ઈમેલ સરનામું")
    assert guesses == [] or guesses[0] == "email"
