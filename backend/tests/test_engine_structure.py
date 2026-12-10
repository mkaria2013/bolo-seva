"""E1/E2: the shape of the conversation engine, kept true by tests.

The engine is one class to its callers and many small modules inside
(``app.agent.handlers``). These tests hold the three promises of that split:

* every name that used to live in ``app.agent.orchestrator`` still imports from there;
* a handler module never imports the orchestrator (no import circle);
* a new field of ``SessionState`` cannot be forgotten on a change of form.
"""

from __future__ import annotations

import ast
import datetime as dt
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from app.agent import orchestrator
from app.agent.handlers import reply
from app.agent.orchestrator import ConversationEngine
from app.db.models import Awaiting, PendingValue, QueuedAnswer, SessionState
from app.db.store import SessionStore
from app.forms.models import AgentState, InputSource, Language
from app.forms.pack import load_all

BACKEND = Path(__file__).resolve().parents[1]
HANDLERS_DIR = BACKEND / "app" / "agent" / "handlers"
HANDLER_MODULES = sorted(p.stem for p in HANDLERS_DIR.glob("*.py") if p.stem != "__init__")

# ---------------------------------------------------------------- old imports

# Every helper, constant and class that app.agent.orchestrator defined before
# the split, public or private. Tests and other modules import some of them.
ORCHESTRATOR_NAMES = [
    "AREAS", "AREA_LABELS", "AREA_SYNONYMS", "AUDIT_MAX_EVENTS", "BANK_SYNONYMS", "ConversationEngine",
    "OFFER_TYPING_AFTER", "SPELL_AFTER_NOES", "SessionNotFound", "YES_NO_STATES",
    "_ADD_WORDS", "_AUDIT_ALWAYS_KEPT", "_BANK_STOP_WORDS", "_CORRECTION_FILLER", "_DONE_WORDS", "_KNOW_NOT",
    "_OPTIONAL_SYNONYMS", "_PRODUCT_FACTS_SPOKEN", "_RESUME_WORDS", "_SAME_WORDS", "_SCHEME_FACTS", "_Turn",
    "_audit_is_kept", "_bank_hits", "_is_person_name", "_match_bank_words", "_optional_examples",
    "_optional_named", "_same_leader", "_same_members", "_same_source", "_says_same",
    "configure", "get_engine", "get_session_values", "is_confirmed", "run_turn",
]

# The engine's methods before the split. Callers outside the engine use some of
# the private ones (app/channels/phone.py: _banks, _consent_text, _service_choices).
ENGINE_METHODS = [
    "_aadhaar_numbers", "_accept", "_add_optional", "_answer", "_audit", "_banks", "_channels_ready",
    "_checks_passed", "_clear", "_commit", "_consent_text", "_correct", "_correctable",
    "_correction_with_value", "_count", "_cross_say", "_deliver_answer", "_deliver_prompt", "_deliver_send",
    "_delivery_begin", "_delivery_default", "_error_text", "_field", "_field_stat", "_fill", "_finish",
    "_help", "_hold", "_hold_same", "_implicit_reply", "_leave_copy_group", "_lock", "_may_skip_yes",
    "_needs_confirm", "_offer_derived", "_only_pack", "_only_this_left", "_optional_answer",
    "_otp_like_answer", "_pack", "_plan", "_plan_values", "_product", "_product_answer", "_product_text",
    "_progress", "_prompt", "_reset_form_progress", "_restart_choice", "_run_turn", "_say_way_out",
    "_service_choices", "_set_language", "_skip_box", "_spelled", "_start_product", "_take_queued",
    "_too_long_for_form", "_too_long_text", "_turn_in_progress", "create_session", "delete", "get",
    "is_confirmed", "record_delivery", "run_turn", "session_plan", "session_values", "set_language", "view",
]


@pytest.mark.parametrize("name", ORCHESTRATOR_NAMES)
def test_every_old_name_still_imports_from_the_orchestrator(name: str) -> None:
    assert hasattr(orchestrator, name), f"app.agent.orchestrator.{name} is gone"


@pytest.mark.parametrize("name", ENGINE_METHODS)
def test_every_old_method_is_still_on_the_engine(name: str) -> None:
    assert callable(getattr(ConversationEngine, name, None)), f"ConversationEngine.{name} is gone"


def test_static_helpers_can_still_be_called_without_an_engine() -> None:
    """Tests and scripts call these on the class or on an engine alike."""
    for name in ("_reset_form_progress", "_leave_copy_group", "_aadhaar_numbers", "_otp_like_answer",
                 "_too_long_for_form", "_too_long_text", "_field", "_correctable", "_plan_values",
                 "_progress", "_needs_confirm"):
        owner = next(c for c in ConversationEngine.__mro__ if name in vars(c))
        assert isinstance(vars(owner)[name], staticmethod), name


def test_a_re_exported_name_is_the_same_object_as_in_its_handler_module() -> None:
    """An ``except orchestrator.SessionNotFound`` must catch what the engine raises."""
    from app.agent.handlers import common, stats

    assert orchestrator.SessionNotFound is common.SessionNotFound
    assert orchestrator._Turn is common._Turn
    assert orchestrator._audit_is_kept is stats._audit_is_kept
    assert orchestrator.AUDIT_MAX_EVENTS == stats.AUDIT_MAX_EVENTS


# -------------------------------------------------------------- no import circle


@pytest.mark.parametrize("module", HANDLER_MODULES)
def test_no_handler_module_names_the_orchestrator_in_an_import(module: str) -> None:
    """Not at the top of the file and not inside a function either."""
    tree = ast.parse((HANDLERS_DIR / f"{module}.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names = [node.module or "", *(f"{node.module}.{a.name}" for a in node.names)]
        elif isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        else:
            continue
        assert not any(n.startswith("app.agent.orchestrator") for n in names), f"{module} imports the orchestrator"


def test_the_handlers_package_imports_nothing_itself() -> None:
    """``import app.agent.handlers.common`` must not pull in every other part."""
    tree = ast.parse((HANDLERS_DIR / "__init__.py").read_text(encoding="utf-8"))
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]


def test_importing_the_handlers_alone_does_not_load_the_orchestrator() -> None:
    """In a fresh interpreter: the handlers come up without the orchestrator, so
    the orchestrator can import them and no circle is possible."""
    code = (
        "import importlib, sys\n"
        f"for name in {HANDLER_MODULES!r}:\n"
        "    importlib.import_module('app.agent.handlers.' + name)\n"
        "    assert 'app.agent.orchestrator' not in sys.modules, name\n"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]


def test_each_engine_method_is_defined_in_exactly_one_place() -> None:
    """Two parts defining the same method would silently hide one of them."""
    owners: dict[str, list[str]] = {}
    for cls in ConversationEngine.__mro__[:-1]:  # all but ``object``
        for name, value in vars(cls).items():
            if callable(value) or isinstance(value, staticmethod):
                if not (name.startswith("__") and name != "__init__"):
                    owners.setdefault(name, []).append(cls.__name__)
    twice = {name: where for name, where in owners.items() if len(where) > 1}
    assert not twice


def test_every_handler_module_is_part_of_the_engine() -> None:
    """A mixin written but not inherited would be dead code that looks alive."""
    bases = {cls.__module__ for cls in ConversationEngine.__mro__}
    for module in HANDLER_MODULES:
        mod = importlib.import_module(f"app.agent.handlers.{module}")
        mixins = [n for n in vars(mod) if n.endswith("Mixin") and vars(mod)[n].__module__ == mod.__name__]
        if mixins:
            assert mod.__name__ in bases, module


# ----------------------------------------------------------- the dispatch tables

STATES_WITH_A_QUESTION = {
    AgentState.CONSENT, AgentState.BANK_PICK, AgentState.SERVICE_PICK, AgentState.EXPLAIN_PRODUCT,
    AgentState.OPTIONAL_PICK, AgentState.FILLING, AgentState.SECTION_READ_BACK, AgentState.FINAL_CONFIRM,
    AgentState.EXPLAIN_REQUIREMENTS, AgentState.DELIVER, AgentState.RENDER_PDF,
}


def test_the_answer_table_covers_the_states_the_engine_read_before() -> None:
    # RENDER_PDF has nothing to read: the reply repeats the closing line.
    assert set(orchestrator.ANSWER_HANDLERS) == STATES_WITH_A_QUESTION - {AgentState.RENDER_PDF}
    for name in orchestrator.ANSWER_HANDLERS.values():
        assert callable(getattr(ConversationEngine, name, None)), name


def test_the_prompt_table_covers_the_states_the_engine_asked_before() -> None:
    assert set(reply.PROMPT_HANDLERS) == STATES_WITH_A_QUESTION
    for name in reply.PROMPT_HANDLERS.values():
        assert callable(getattr(ConversationEngine, name, None)), name


def test_a_state_without_a_question_gets_not_understood(mock_packs: Path) -> None:
    """As before the table: an unknown state, or a state whose handler has no
    form to ask about, falls back to one line and never raises."""
    from app.agent.state_machine import Step
    from app.agent.strings import t

    engine = ConversationEngine(SessionStore(":memory:"), load_all(mock_packs))
    s = engine.create_session(language=Language.EN)
    fallback = t("not_understood", Language.EN)
    assert engine._prompt(s, None, None, Step(AgentState.GREETING)) == fallback
    for state in (AgentState.OPTIONAL_PICK, AgentState.FILLING, AgentState.SECTION_READ_BACK, AgentState.DELIVER):
        assert engine._prompt(s, None, None, Step(state)) == fallback, state
    # And reading an answer in those states without a form changes nothing.
    before = s.model_dump()
    turn = orchestrator._Turn()
    for state in (AgentState.OPTIONAL_PICK, AgentState.FILLING, AgentState.EXPLAIN_REQUIREMENTS,
                  AgentState.DELIVER, AgentState.RENDER_PDF, AgentState.GREETING):
        engine._answer(s, None, None, Step(state), "yes", InputSource.TYPED, turn)
    assert s.model_dump() == before
    assert turn.parts == [] and turn.updates == [] and turn.ask is True


# ------------------------------------------------- E2: session fields by owner
#
# The bug this prevents: a field that belongs to one form survives a change of
# form and leaks into the next one (the product question is skipped, a "same
# as" copy points at a box that no longer exists). ``_reset_form_progress`` is
# the one place that forgets a form. Every field of SessionState is listed
# below as the customer's (kept) or the form's (reset). A new field that is in
# neither list fails the first test; a field listed as the form's that the
# reset does not clear fails the second.

# Belongs to the customer or to the session itself: kept on a change of form.
SESSION_FIELDS = {
    "session_id", "created_at", "updated_at", "version",
    "language", "language_locked", "consent", "paused", "channel",
    "implicit_hint_given",  # "say no if that is wrong" is said once per customer
    "turns", "voice_turns", "last_agent_text",
    "last_turn_id", "last_turn_response",
    "deliveries", "audit",  # the record of what happened
    # Which form: set by whoever changes the form, right beside the reset.
    "bank_code", "form_id", "service_id",
    # Written again at the end of every turn from the state machine's answer.
    "state", "current_field",
}

# Belongs to the form being filled: ``_reset_form_progress`` must forget it.
# Each has a value here that is not its default, so the test can see it go.
FORM_FIELDS: dict[str, object] = {
    "values": {"a": "x"},
    "originals": {"a": "x"},
    "retries": {"a": 1},
    "name_noes": {"a": 1},
    "last_heard": {"a": "x"},
    "copied_from": {"a": "b"},
    "copy_groups": {"a": ["a", "b"]},
    "deferred": ["a"],
    "blank_by_choice": ["a"],
    "derive_declined": ["a"],
    "forced_by_plan": {"a": "x"},
    "counted": True,  # a second form in the same session is counted on its own
    "pending_queue": [QueuedAnswer(field_id="a", text="x")],
    "extra_fields": ["a"],
    "said": ["say_something"],
    "read_ok": ["a"],
    "asked": ["a"],
    "pending": PendingValue(field_id="a", value="x"),
    "awaiting": Awaiting.SPELLING,
    "box_guesses": ["a"],
    "spelling_for": "a",
    "last_implicit": "a",
    "product_stage": "decide",
    "area": "rural",
    "optional_done": True,
    "explained": True,
    "read_back_ok": True,
    "confirmed": True,
    "delivery_stage": "confirm_to",
    "delivery_channel": "email",
    "delivery_to": "someone@example.com",
}


def _blank_session() -> SessionState:
    now = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    return SessionState(session_id="s1", created_at=now, updated_at=now)


def test_every_session_field_is_the_customers_or_the_forms() -> None:
    fields = set(SessionState.model_fields)
    both = SESSION_FIELDS & set(FORM_FIELDS)
    assert not both, f"listed twice: {sorted(both)}"
    unknown = fields - SESSION_FIELDS - set(FORM_FIELDS)
    assert not unknown, (
        f"New SessionState field(s) {sorted(unknown)}: add each to SESSION_FIELDS (kept on a change of form) "
        "or to FORM_FIELDS in this file and to ConversationEngine._reset_form_progress (forgotten with the form)."
    )
    gone = (SESSION_FIELDS | set(FORM_FIELDS)) - fields
    assert not gone, f"no longer in SessionState: {sorted(gone)}"


def test_a_change_of_form_forgets_every_form_field_and_nothing_else() -> None:
    fresh = _blank_session()
    s = _blank_session()
    for name, value in FORM_FIELDS.items():
        assert getattr(fresh, name) != value, f"the sample for {name} is its default: the test would see nothing"
        setattr(s, name, value)
    # The customer's side, away from its defaults too.
    s.language, s.language_locked, s.consent, s.paused = Language.HI, True, True, True
    s.channel, s.implicit_hint_given, s.turns, s.voice_turns = "phone", True, 7, 3
    s.bank_code, s.form_id, s.service_id = "BARB", "some_form", "some_service"
    s.state, s.current_field, s.last_agent_text, s.last_turn_id = AgentState.FILLING, "a", "said", "t1"
    kept_before = {name: getattr(s, name) for name in SESSION_FIELDS}

    ConversationEngine._reset_form_progress(s)

    for name in FORM_FIELDS:
        assert getattr(s, name) == getattr(fresh, name), f"{name} survived the change of form"
    for name in SESSION_FIELDS:
        assert getattr(s, name) == kept_before[name], f"{name} belongs to the customer and was changed"


def test_another_form_and_another_account_both_use_the_one_reset() -> None:
    """The two paths that leave a form must not each keep their own list of fields."""
    for module, func in (("correction", "_restart_choice"), ("product", "_product_answer")):
        source = (HANDLERS_DIR / f"{module}.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        body = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == func)
        calls = [n.func.attr for n in ast.walk(body) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
        assert "_reset_form_progress" in calls, func
