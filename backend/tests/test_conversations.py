"""Whole conversations written as data, replayed against the real engine.

Why: a unit test pins one rule. A customer hears the sum of all rules, and a
change to one of them (a new intent word, another confirmation tier, a new
cross-check) can alter a sentence or a filled box twenty turns later. Each file
in ``tests/conversations/`` is one conversation from the greeting to the PDF.
If the engine starts to ask something else, to store something else or to need
more turns, the file that describes that customer fails and names the turn.

The format is described in ``tests/conversations/README.md``. To see what the
engine says while writing a scenario::

    PYTHONIOENCODING=utf-8 .venv/Scripts/python tests/test_conversations.py tests/conversations/<file>.json

No engine code is touched here: the runner uses ``create_session``,
``run_turn``, ``view`` and ``get`` only, the same doors the API uses.
"""

from __future__ import annotations

import datetime as dt
import functools
import io
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:  # run as a script, conftest.py did not do it
    sys.path.insert(0, str(BACKEND_DIR))

from app.agent.orchestrator import ConversationEngine  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db.store import SessionStore  # noqa: E402
from app.forms import render  # noqa: E402
from app.forms.models import AgentState, Language, TurnResponse  # noqa: E402
from app.forms.pack import PACKS_DIR, PackRegistry, load_all  # noqa: E402

CONVERSATIONS_DIR = Path(__file__).resolve().parent / "conversations"

# The packs that existed when this suite was written. Each must be walked by a
# scenario. A pack added later is reported, and fails only once it is listed here.
MUST_BE_COVERED = ("bob_aof_individual", "bob_neft_rtgs_slip", "bob_ckyc_declaration", "mock_demo_form")

# What the generic step says when the scenario gives no rule of its own.
DEFAULT_RULES: dict[str, str] = {"confirm": "હા", "product": "હા", "optional": "ના"}
# A generic step that never reaches its goal is a bug in the scenario or a loop in the engine.
MAX_GENERIC_TURNS = 150

SCENARIO_KEYS = {
    "name", "description", "form_id", "service_id", "language", "confirm_mode", "today",
    "answers", "rules", "turns", "expect", "xfail",
}
TURN_EXPECT_KEYS = {
    "state", "current_field", "needs_confirm", "language", "service_id", "agent_contains",
    "agent_not_contains", "values", "updates", "deferred", "blank_by_choice", "audit_not_contains",
}
SAY_KEYS = {"say", "source", "note", "xfail"} | TURN_EXPECT_KEYS
UNTIL_KEYS = {"answer_until", "field", "answers", "rules", "max_turns", "note", "xfail"} | TURN_EXPECT_KEYS
END_KEYS = {
    "state", "confirmed", "service_id", "language", "values", "blank_by_choice", "deferred",
    "turns", "fewer_turns_than", "pdf", "pdf_cover_contains",
}


class Unmet(AssertionError):
    """One expectation of a scenario did not hold. The message names the file and the turn."""


@dataclass
class Replay:
    """One scenario after it ran: the engine it ran on and what was said."""

    path: Path
    scenario: dict[str, Any]
    engine: ConversationEngine
    registry: PackRegistry
    session_id: str
    turns: int = 0
    last: TurnResponse | None = None
    # (index in "turns", customer words, agent reply): the transcript, for failure messages.
    heard: list[tuple[int, str, str]] = field(default_factory=list)
    # How often each box or rule was answered by a generic step; a list of words is used in order.
    asked: dict[str, int] = field(default_factory=dict)
    forms_seen: set[str] = field(default_factory=set)


def scenario_paths() -> list[Path]:
    return sorted(CONVERSATIONS_DIR.glob("*.json"))


def load(path: Path) -> dict[str, Any]:
    scenario = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(scenario) - SCENARIO_KEYS
    assert not unknown, f"{path.name}: unknown key(s) {sorted(unknown)}"
    return scenario


def _where(run: Replay, index: int | None) -> str:
    return f"{run.path.name}: end" if index is None else f"{run.path.name}: turn {index}"


def _fail(run: Replay, index: int | None, message: str) -> None:
    """Raise with the place and the last exchanges: enough to see the cause without a debugger."""
    tail = "\n".join(f"    [{i}] customer: {said!r}\n        agent:    {reply!r}" for i, said, reply in run.heard[-3:])
    raise Unmet(f"{_where(run, index)}: {message}\n  last exchanges:\n{tail}")


def _say(run: Replay, index: int, text: str, source: str = "typed") -> TurnResponse:
    response = run.engine.run_turn(run.session_id, text, None, source)
    run.turns += 1
    run.last = response
    run.heard.append((index, text, response.agent_text))
    form_id = run.engine.get(run.session_id).form_id
    if form_id:
        run.forms_seen.add(form_id)
    return response


def _pick(run: Replay, index: int, table: dict[str, Any], key: str, what: str) -> str:
    """The words for ``key``. A list gives the first, second... answer; its last entry stays."""
    if key not in table:
        _fail(run, index, f"the engine asks for {what} {key!r} and the scenario has no words for it")
    words = table[key]
    if isinstance(words, str):
        return words
    count = run.asked.get(f"{what}:{key}", 0)
    run.asked[f"{what}:{key}"] = count + 1
    return words[min(count, len(words) - 1)]


def _generic_words(run: Replay, index: int, answers: dict[str, Any], rules: dict[str, Any]) -> str:
    """What a cooperative customer says to the open question.

    The session view decides, never the wording of the reply: a scenario
    must not break because a sentence was polished.
    """
    view = run.engine.view(run.session_id)
    state = view.state
    if state is AgentState.EXPLAIN_PRODUCT:
        return _pick(run, index, rules, "area" if view.product_stage == "area" else "product", "rule")
    if state is AgentState.OPTIONAL_PICK:
        return _pick(run, index, rules, "optional", "rule")
    if state is AgentState.BANK_PICK:
        return _pick(run, index, rules, "bank", "rule")
    if state is AgentState.SERVICE_PICK:
        return _pick(run, index, rules, "service", "rule")
    if view.needs_confirm:
        return _pick(run, index, rules, "confirm", "rule")
    if state is AgentState.FILLING and view.current_field:
        return _pick(run, index, answers, view.current_field, "box")
    _fail(run, index, f"a generic step has nothing to say in state {state}")
    raise AssertionError  # unreachable: _fail raises


def _reached(run: Replay, state: str, field_id: str | None) -> bool:
    view = run.engine.view(run.session_id)
    if view.state != state:
        return False
    # "until the box is asked": its question is open, not its read-back.
    return field_id is None or (view.current_field == field_id and not view.needs_confirm)


def _service(run: Replay) -> str | None:
    """The service the plan uses now. A rule can switch it (a minor's date of birth)
    while the session still names the service the customer picked."""
    plan = run.engine.session_plan(run.session_id)
    return plan.service_id if plan is not None else run.engine.get(run.session_id).service_id


def _check_turn(run: Replay, index: int, step: dict[str, Any]) -> None:
    response = run.last
    session = run.engine.get(run.session_id)
    if response is None:
        if TURN_EXPECT_KEYS & set(step):
            _fail(run, index, "expectations on a step that took no turn")
        return
    for key in ("state", "current_field", "needs_confirm", "language"):
        if key in step and getattr(response, key) != step[key]:
            _fail(run, index, f"{key}: expected {step[key]!r}, got {getattr(response, key)!r}")
    if "service_id" in step and _service(run) != step["service_id"]:
        _fail(run, index, f"service_id: expected {step['service_id']!r}, got {_service(run)!r}")
    for part in step.get("agent_contains", []):
        if part not in response.agent_text:
            _fail(run, index, f"the agent did not say {part!r}")
    for part in step.get("agent_not_contains", []):
        if part in response.agent_text:
            _fail(run, index, f"the agent said {part!r}")
    for field_id, wanted in step.get("values", {}).items():
        got = session.values.get(field_id)
        if got != wanted:
            _fail(run, index, f"value of {field_id!r}: expected {wanted!r}, got {got!r}")
    if "updates" in step:
        got_ids = sorted(u.field_id for u in response.form_updates)
        if got_ids != sorted(step["updates"]):
            _fail(run, index, f"updates: expected {sorted(step['updates'])}, got {got_ids}")
    for key in ("deferred", "blank_by_choice"):
        if key in step and getattr(session, key) != step[key]:
            _fail(run, index, f"{key}: expected {step[key]!r}, got {getattr(session, key)!r}")
    for secret in step.get("audit_not_contains", []):
        # The audit trail outlives the turn: what must not be kept must not be in it.
        if any(secret in (event.transcript or "") for event in session.audit):
            _fail(run, index, f"the audit trail holds {secret!r}")


def _run_step(run: Replay, index: int, step: dict[str, Any]) -> None:
    scenario = run.scenario
    if "say" in step:
        unknown = set(step) - SAY_KEYS
        if unknown:
            _fail(run, index, f"unknown key(s) {sorted(unknown)}")
        _say(run, index, step["say"], step.get("source", "typed"))
    elif "answer_until" in step:
        unknown = set(step) - UNTIL_KEYS
        if unknown:
            _fail(run, index, f"unknown key(s) {sorted(unknown)}")
        answers = {**scenario.get("answers", {}), **step.get("answers", {})}
        rules = {**DEFAULT_RULES, **scenario.get("rules", {}), **step.get("rules", {})}
        goal, goal_field = step["answer_until"], step.get("field")
        assert goal in AgentState.__members__, f"{_where(run, index)}: no state {goal!r}"
        limit = step.get("max_turns", MAX_GENERIC_TURNS)
        taken = 0
        while not _reached(run, goal, goal_field):
            if taken >= limit:
                _fail(run, index, f"{goal}{'/' + goal_field if goal_field else ''} not reached in {limit} turns")
            _say(run, index, _generic_words(run, index, answers, rules))
            taken += 1
    else:
        _fail(run, index, 'a turn needs "say" or "answer_until"')
    _check_turn(run, index, step)


def _start(path: Path) -> Replay:
    scenario = load(path)
    registry = load_all(PACKS_DIR)
    today = dt.date.fromisoformat(scenario["today"])
    engine = ConversationEngine(
        SessionStore(":memory:"), registry, today=lambda: today, confirm_mode=scenario["confirm_mode"]
    )
    session = engine.create_session(
        scenario.get("form_id"), scenario.get("service_id"), Language(scenario.get("language", "gu-IN"))
    )
    return Replay(path=path, scenario=scenario, engine=engine, registry=registry, session_id=session.session_id)


def _walk(run: Replay, *, strict: bool) -> None:
    """Run every turn. ``strict`` False: for the transcript, go on after an unmet expectation."""
    for index, step in enumerate(run.scenario["turns"]):
        try:
            _run_step(run, index, step)
        except Unmet as exc:
            if "xfail" in step:
                pytest.xfail(f"{_where(run, index)}: {step['xfail']}")
            if strict:
                raise
            print(f"!! {exc}".split("\n  last exchanges")[0])
        else:
            if "xfail" in step and strict:
                # The engine was fixed: the mark must go, or it would hide the next break.
                _fail(run, index, f'passes now; remove "xfail": {step["xfail"]!r}')


@functools.cache
def replay(path: Path) -> Replay:
    """Replay one scenario, once per test run: ``fewer_turns_than`` reads another one's count."""
    run = _start(path)
    _walk(run, strict=True)
    return run


def _check_end(run: Replay) -> None:
    expect = run.scenario.get("expect", {})
    unknown = set(expect) - END_KEYS
    assert not unknown, f"{run.path.name}: unknown key(s) in expect: {sorted(unknown)}"
    session = run.engine.get(run.session_id)
    for key in ("state", "confirmed", "language", "blank_by_choice", "deferred"):
        if key in expect and getattr(session, key) != expect[key]:
            _fail(run, None, f"{key}: expected {expect[key]!r}, got {getattr(session, key)!r}")
    if "service_id" in expect and _service(run) != expect["service_id"]:
        _fail(run, None, f"service_id: expected {expect['service_id']!r}, got {_service(run)!r}")
    if "values" in expect:
        # What the plan uses, so what prints: a value left over from another plan is not in it.
        got = run.engine.session_values(run.session_id)
        if got != expect["values"]:
            diff = {k: (expect["values"].get(k), got.get(k)) for k in {*got, *expect["values"]} if got.get(k) != expect["values"].get(k)}
            _fail(run, None, f"values differ (expected, got): {diff}")
    if "turns" in expect and run.turns != expect["turns"]:
        _fail(run, None, f"turns: expected {expect['turns']}, took {run.turns}")
    if "fewer_turns_than" in expect:
        other = replay(CONVERSATIONS_DIR / f"{expect['fewer_turns_than']}.json")
        if not run.turns < other.turns:
            _fail(run, None, f"took {run.turns} turns; {other.path.name} took {other.turns}")
    if expect.get("pdf") or "pdf_cover_contains" in expect:
        try:
            built = render.build_filled_pdf(run.engine, run.registry, Settings.from_env({}), run.session_id)
        except render.RenderRefused as exc:
            _fail(run, None, f"the PDF was refused: {exc.message}")
        if not built.data.startswith(b"%PDF"):
            _fail(run, None, "the renderer returned something that is not a PDF")
        if "pdf_cover_contains" in expect:
            from pypdf import PdfReader

            cover = PdfReader(io.BytesIO(built.data)).pages[0].extract_text()
            for part in expect["pdf_cover_contains"]:
                if part not in cover:
                    _fail(run, None, f"the summary sheet does not say {part!r}")
    elif expect.get("pdf") is False:
        with pytest.raises(render.RenderRefused):
            render.build_filled_pdf(run.engine, run.registry, Settings.from_env({}), run.session_id)


@pytest.mark.parametrize("path", scenario_paths(), ids=lambda p: p.stem)
def test_conversation(path: Path) -> None:
    scenario = load(path)
    try:
        _check_end(replay(path))
    except Unmet:
        if "xfail" in scenario:
            pytest.xfail(f"{path.name}: {scenario['xfail']}")
        raise
    if "xfail" in scenario:
        pytest.fail(f'{path.name}: passes now; remove "xfail": {scenario["xfail"]!r}')


def test_there_are_scenarios() -> None:
    """An empty folder would make the suite green and worthless."""
    assert len(scenario_paths()) >= 10


def test_every_bundled_pack_is_walked_by_a_scenario() -> None:
    """A form nobody talks through in a test is a form that breaks unseen."""
    covered: set[str] = set()
    for path in scenario_paths():
        scenario = load(path)
        if scenario.get("form_id"):
            covered.add(scenario["form_id"])
        try:
            covered |= replay(path).forms_seen
        except (Unmet, pytest.skip.Exception, pytest.xfail.Exception):  # reported by its own test
            continue
    bundled = set(load_all(PACKS_DIR).packs)
    uncovered = sorted(bundled - covered)
    if uncovered:
        print(f"Form packs with no scripted conversation yet: {', '.join(uncovered)}")
    missing = sorted(set(MUST_BE_COVERED) & set(uncovered))
    assert not missing, f"no scenario in tests/conversations/ walks: {missing}"


def _print_transcript(path: Path) -> None:
    """For the author of a scenario: every exchange, and where an expectation broke."""
    run = _start(path)
    try:
        _walk(run, strict=False)
        _check_end(run)
    except Unmet as exc:
        print(f"!! {exc}".split("\n  last exchanges")[0])
    except BaseException as exc:  # pytest.xfail raises outside a test too: show it, do not crash
        print(f"!! {type(exc).__name__}: {exc}")
    for index, said, reply in run.heard:
        print(f"[{index}] customer: {said}\n     agent:    {reply}")
    session = run.engine.get(run.session_id)
    print(f"-- {run.turns} turns, state {session.state}, confirmed {session.confirmed}, service {_service(run)}")
    print(f"-- deferred {session.deferred}, left empty {session.blank_by_choice}")
    print(json.dumps(run.engine.session_values(run.session_id), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        _print_transcript(Path(arg))
