"""What a full form filled by voice (real voice, phone-line quality, real listener) showed.

Each test names the words the listener actually wrote back on that run.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from app.agent.extract import extract
from app.agent.handlers.common import _says_same
from app.agent.orchestrator import ConversationEngine
from app.agent.yesno import YesNo, read_yes_no
from app.db.store import SessionStore
from app.forms.models import Language
from app.forms.pack import PACKS_DIR, load_all
from app.language.translit import to_latin_caps

ACCOUNT_FORM = json.loads(
    (Path(__file__).parent / "conversations" / "01_bob_savings_adult_explicit.json").read_text(encoding="utf-8")
)
TODAY = dt.date(2026, 12, 2)


@pytest.fixture(scope="module")
def registry() -> Any:
    return load_all(PACKS_DIR)


# --- "go ahead" is a yes -----------------------------------------------------------------


@pytest.mark.parametrize("said", ["આગળ વધો", "આગળ વધીએ", "હા, આગળ વધો", "आगे बढ़ो", "पुढे चला", "go ahead", "Proceed."])
def test_go_ahead_is_a_yes(said: str) -> None:
    assert read_yes_no(said) is YesNo.YES


@pytest.mark.parametrize("said", ["ના, આગળ નથી વધવું", "नहीं, आगे मत बढ़ो", "नको"])
def test_go_ahead_with_a_no_is_not_a_yes(said: str) -> None:
    assert read_yes_no(said) is not YesNo.YES


# --- the danda that ends what was heard -------------------------------------------------


@pytest.mark.parametrize(
    ("heard", "printed"),
    [
        ("સરદારનગર।", "SARDARNAGAR."),  # was SARDARANGAR
        ("રામનગર।", "RAMNAGAR."),  # was RAMANGAR
        ("सरदारनगर।", "SARDARNAGAR."),
        ("સરદારનગર", "SARDARNAGAR"),
    ],
)
def test_the_full_stop_of_speech_does_not_change_the_last_word(heard: str, printed: str) -> None:
    assert to_latin_caps(heard) == printed


def test_an_address_heard_with_a_full_stop_prints_without_it(registry: Any) -> None:
    f = registry.get("bob_aof_individual").fieldmap.get("address_line_1")
    assert extract(f, "52 ગાંધી રોડ, સરદારનગર।").value == "52 GANDHI ROAD, SARDARNAGAR"
    assert extract(f, "12 Station Road.").value == "12 Station Road"


@pytest.mark.parametrize(
    ("said", "printed"),
    [
        ("યુનિવર્સિટી રોડ", "UNIVERSITY ROAD"),  # was YUNIVRSITI ROAD
        ("સેટેલાઇટ", "SATELLITE"),  # was SETELAIT
        ("શ્રીજી રેસિડેન્સી", "SHRIJI RESIDENCY"),
        ("ન્યૂ રાણીપ", "NEW RANIP"),
    ],
)
def test_english_words_of_an_address_print_as_english(said: str, printed: str) -> None:
    assert to_latin_caps(said) == printed


# --- "એ જ" heard as "Age." ---------------------------------------------------------------


@pytest.mark.parametrize("heard", ["Age.", "age", "A J", "એ જ"])
def test_same_address_heard_in_english_letters(heard: str) -> None:
    assert _says_same(heard)


@pytest.mark.parametrize("heard", ["Old age home, Station Road", "age 25", "12 Gandhi Road"])
def test_an_address_with_the_word_age_is_an_address(heard: str) -> None:
    assert not _says_same(heard)


# --- a name spelled letter by letter ----------------------------------------------------


def _spelling(registry: Any, box: str, channel: str) -> tuple[Any, str]:
    """The account form on ``channel``, answered until ``box`` asks for its name letter by letter."""
    engine = ConversationEngine(SessionStore(":memory:"), registry, today=lambda: TODAY, confirm_mode="tiered")
    sid = engine.create_session(ACCOUNT_FORM["form_id"], ACCOUNT_FORM["service_id"], Language.GU, channel).session_id
    reply = engine.run_turn(sid, "હા", None, "typed")
    for n in range(12):
        if reply.state.value == "FILLING":
            break
        reply = engine.run_turn(sid, "ગામ" if n == 0 else "હા", None, "typed")
    for _ in range(80):
        if reply.current_field == box and not reply.needs_confirm:
            break
        answer = "હા" if reply.needs_confirm or not reply.current_field else str(ACCOUNT_FORM["answers"][reply.current_field])
        reply = engine.run_turn(sid, answer, None, "typed")
    for _ in range(2):  # a name heard wrong twice
        reply = engine.run_turn(sid, "બોર્ડ", None, "voice")
        reply = engine.run_turn(sid, "ના", None, "voice")
    assert str(engine.get(sid).awaiting).lower().endswith("spelling")
    return engine, sid


def _held(engine: Any, sid: str) -> Any:
    pending = engine.get(sid).pending
    return pending.value if pending is not None else None


def test_spelled_letters_heard_as_one_word_with_a_full_stop(registry: Any) -> None:
    engine, sid = _spelling(registry, "applicant_last_name", "phone")
    engine.run_turn(sid, "BORAD.", None, "voice")  # was "letters not understood", for ever
    assert _held(engine, sid) == "BORAD"


def test_spelled_letters_grouped_in_two_words_on_a_call_are_one_name(registry: Any) -> None:
    engine, sid = _spelling(registry, "applicant_first_name", "phone")
    engine.run_turn(sid, "SWAP NIL.", None, "voice")  # was printed "SWAP NIL"
    assert _held(engine, sid) == "SWAPNIL"


def test_two_words_typed_on_the_web_stay_two_words(registry: Any) -> None:
    engine, sid = _spelling(registry, "applicant_first_name", "web")
    engine.run_turn(sid, "Mohammed Ali", None, "typed")
    assert _held(engine, sid) == "MOHAMMED ALI"


# --- heard on the website voice test, 10 December 2026 ----------------------------------------


def test_at_the_rate_heard_as_the_red_is_still_the_at_sign() -> None:
    from app.language.email_speech import parse_spoken_email

    assert parse_spoken_email("પ્રજ્ઞેશ ડોટ બોરડ 128 ધ રેડ જીમેલ ડોટ કોમ.") == "pragnesh.borad12@gmail.com"
    assert parse_spoken_email("ramesh at the red gmail dot com") == "ramesh@gmail.com"


def test_an_ending_heard_twice_is_written_once() -> None:
    from app.language.email_speech import parse_spoken_email

    assert parse_spoken_email("PRAGNESH.BORAD12@gmail.com com.") == "pragnesh.borad12@gmail.com"


def test_english_digit_words_in_an_email_are_digits() -> None:
    from app.language.email_speech import parse_spoken_email

    assert parse_spoken_email("anita underscore desai one two at the rate yahoo dot com") == "anita_desai12@yahoo.com"
    assert parse_spoken_email("someone at gmail dot com") == "someone@gmail.com"  # a word holding "one" stays


def test_english_address_words_said_in_gujarati_and_hindi() -> None:
    from app.language.translit import to_latin_caps

    assert to_latin_caps("સાંઈ દર્શન એપાર્ટમેન્ટ") == "SAI DARSHAN APARTMENT"
    assert to_latin_caps("મેઈન બજાર") == "MAIN BAZAR"
    assert to_latin_caps("એમજી રોડ") == "MG ROAD"
    assert to_latin_caps("साईं कृपा") == "SAI KRUPA"


def test_a_not_split_off_a_choice_keeps_its_meaning() -> None:
    """ "અપરિણીત" heard as "અં પરિણીત" was ticked married, the opposite."""
    from app.agent.extract import extract
    from app.forms.pack import PACKS_DIR, load_all

    marital = load_all(PACKS_DIR).get("bob_aof_individual").fieldmap.get("marital_status")
    assert extract(marital, "અં પરિણીત").value == "single"
    assert extract(marital, "अ विवाहित").value == "single"
    assert extract(marital, "પરિણીત").value == "married"
    assert extract(marital, "હું પરિણીત છું").value == "married"


def test_the_rate_glued_to_the_mail_host_is_dropped() -> None:
    from app.language.email_speech import parse_spoken_email

    assert parse_spoken_email("મારું ઈમેલ રમેશ પટેલ 123@therategmail.com છે.") == "rameshpatel123@gmail.com"
    assert parse_spoken_email("ramesh@therate gmail.com") == "ramesh@gmail.com"
    assert parse_spoken_email("theresa@gmail.com") == "theresa@gmail.com"  # a name that starts with "the" is kept
