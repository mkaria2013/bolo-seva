"""How the agent asks: found by filling every form in every language (10 December 2026).

- "Open this account?" / "join this scheme?" is a yes-or-no question. It was not
  marked as one, so a caller could not press 1 or 2 there, and the screen and the
  listener were not told a yes or a no was wanted.
- A box named "Their bank" was asked as "Please tell me the Their bank."
- A box named by a question ("Are you married?") was asked as "Are you married? કહો."
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.agent.strings import ask_question, t
from app.config import Settings
from app.forms.models import Language
from app.main import create_app

YES = {"gu-IN": "હા", "hi-IN": "हाँ", "mr-IN": "हो", "en-IN": "yes"}
VILLAGE = {"gu-IN": "ગામ", "hi-IN": "गाँव", "mr-IN": "गाव", "en-IN": "village"}


@pytest.fixture
def engine():
    with TestClient(create_app(settings=Settings.from_env({}), session_db=":memory:")) as c:
        yield c.app.state.engine


def _to_product(engine, form_id: str, service: str, lang: str, channel: str):
    sid = engine.create_session(form_id, service, Language(lang), channel=channel).session_id
    r = engine.run_turn(sid, YES[lang], source="voice")  # the consent
    for _ in range(4):
        if r.state.value == "EXPLAIN_PRODUCT":
            return sid, r
        r = engine.run_turn(sid, YES[lang], source="voice")
    raise AssertionError(f"never reached the account's explanation: {r.state} {r.agent_text}")


@pytest.mark.parametrize("channel", ["web", "phone"])
@pytest.mark.parametrize("lang", ["gu-IN", "hi-IN", "mr-IN", "en-IN"])
@pytest.mark.parametrize(("form_id", "service"), [("bob_pmsby_consent", "pmsby_enrol"), ("pfrda_apy_registration", "apy_register")])
def test_join_this_scheme_is_a_yes_or_no_question(engine, form_id: str, service: str, lang: str, channel: str) -> None:
    sid, r = _to_product(engine, form_id, service, lang, channel)
    assert r.needs_confirm, r.agent_text
    r = engine.run_turn(sid, YES[lang], source="voice")
    assert r.state.value != "EXPLAIN_PRODUCT", r.agent_text  # a yes goes on to the form


@pytest.mark.parametrize("channel", ["web", "phone"])
def test_where_the_branch_is_is_not_a_yes_or_no_question(engine, channel: str) -> None:
    # Savings account: first "city, town or village?" (it sets the minimum balance), then "open it?".
    sid, r = _to_product(engine, "bob_aof_individual", "savings_regular", "gu-IN", channel)
    assert not r.needs_confirm, r.agent_text
    r = engine.run_turn(sid, VILLAGE["gu-IN"], source="voice")
    assert r.state.value == "EXPLAIN_PRODUCT" and r.needs_confirm, r.agent_text


@pytest.mark.parametrize(
    ("label", "asked"),
    [
        ("Their bank", "Please tell me their bank."),
        ("Your PAN", "Please tell me your PAN."),
        ("Who you are paying", "Please tell me who you are paying."),
        ("Date of birth", "Please tell me the Date of birth."),  # as before
        ("PIN code", "Please tell me the PIN code."),
    ],
)
def test_english_questions_read_as_english(label: str, asked: str) -> None:
    assert ask_question(label, "en-IN") == asked


def test_the_other_sentences_with_a_box_name_read_right_too() -> None:
    assert t("confirm_derived", "en-IN", label="Their branch", value="X").startswith("From the PIN code, their branch is")
    # "{label}" at the start of a sentence keeps its capital.
    assert t("implicit_ack", "en-IN", label="Your PAN", value="X") == "Your PAN: X — noted."


@pytest.mark.parametrize("lang", ["gu-IN", "hi-IN", "mr-IN", "en-IN"])
def test_a_box_named_by_a_question_is_asked_as_that_question(lang: str) -> None:
    assert ask_question("તમારા લગ્ન થયા છે?", lang) == "તમારા લગ્ન થયા છે?"
    with_choices = ask_question("તમારા લગ્ન થયા છે?", lang, "પરિણીત, અપરિણીત")
    assert with_choices.startswith("તમારા લગ્ન થયા છે? પરિણીત, અપરિણીત")
    # Any other box is asked as before.
    assert ask_question("જન્મ તારીખ", lang) == t("ask_field", lang, label="જન્મ તારીખ")


def test_the_apy_marriage_box_is_asked_as_a_question(engine) -> None:
    from app.agent.handlers.answer import MAX_SPOKEN_CHOICES  # noqa: F401 - the same rule the agent uses
    from app.agent.confirm import options_text
    from app.agent.strings import loc

    f = engine.packs.get("pfrda_apy_registration").fieldmap.get("marital_status")
    asked = ask_question(loc(f.label, Language("gu-IN")), Language("gu-IN"), options_text(f, Language("gu-IN")))
    assert asked == "તમારા લગ્ન થયા છે? પરિણીત, અપરિણીત."
