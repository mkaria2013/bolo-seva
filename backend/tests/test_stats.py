"""N6: the impact numbers. Totals only; nothing that points at a person."""

from __future__ import annotations

import datetime as dt

from app.agent.orchestrator import ConversationEngine
from app.api.stats import summarize
from app.db.store import SessionStore
from app.forms.models import Language
from app.forms.pack import load_all

TODAY = dt.date(2026, 11, 29)
ANSWERS = ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes", "yes, make the form"]


class Clock:
    """A clock the test moves forward, to give a session a known length."""

    def __init__(self) -> None:
        self.at = dt.datetime(2026, 11, 29, 5, 0, tzinfo=dt.timezone.utc)

    def __call__(self) -> dt.datetime:
        return self.at


def _engine(mock_packs, clock: Clock | None = None) -> ConversationEngine:
    return ConversationEngine(
        SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY, now=clock or Clock()
    )


def _finish(engine: ConversationEngine, source: str = "typed", language: Language = Language.EN) -> str:
    sid = engine.create_session(language=language).session_id
    for text in ANSWERS:
        engine.run_turn(sid, text, None, source)
    assert engine.get(sid).confirmed
    return sid


def test_nothing_counted_yet_gives_empty_numbers(mock_packs) -> None:
    out = summarize(_engine(mock_packs).store.stat_rows())
    assert out.forms_completed == 0 and out.since is None
    assert out.median_minutes is None and out.median_turns is None and out.voice_only_percent is None


def test_a_finished_form_is_counted_once_with_its_turns_and_time(mock_packs) -> None:
    clock = Clock()
    engine = _engine(mock_packs, clock)
    sid = engine.create_session(language=Language.EN).session_id
    for text in ANSWERS[:-1]:
        engine.run_turn(sid, text, None, "typed")
    clock.at += dt.timedelta(minutes=4)
    engine.run_turn(sid, ANSWERS[-1], None, "typed")
    out = summarize(engine.store.stat_rows())
    assert out.forms_completed == 1
    assert out.by_form == {"mock_demo_form": 1}
    assert out.by_language == {"en-IN": 1}
    assert out.median_turns == len(ANSWERS)
    assert out.median_minutes == 4.0
    assert out.since == "2026-11-29"


def test_a_correction_and_a_second_yes_is_still_one_form(mock_packs) -> None:
    engine = _engine(mock_packs)
    sid = _finish(engine)
    for text in ["the mobile number is wrong", "9876500000", "yes", "yes", "yes, make the form"]:
        engine.run_turn(sid, text, None, "typed")
    assert engine.get(sid).confirmed
    assert summarize(engine.store.stat_rows()).forms_completed == 1


def test_spoken_and_typed_forms_give_the_voice_share(mock_packs) -> None:
    engine = _engine(mock_packs)
    _finish(engine, "voice")
    _finish(engine, "voice")
    _finish(engine, "typed")
    out = summarize(engine.store.stat_rows())
    assert out.forms_completed == 3
    assert out.voice_only_percent == 67


def test_a_scam_warning_is_counted(mock_packs) -> None:
    engine = _engine(mock_packs)
    sid = engine.create_session(language=Language.EN).session_id
    engine.run_turn(sid, "yes", None, "typed")
    engine.run_turn(sid, "my OTP is 451298", None, "typed")
    out = summarize(engine.store.stat_rows())
    assert out.scam_warnings == 1 and out.forms_completed == 0


def test_the_counters_hold_nothing_about_the_person(mock_packs) -> None:
    engine = _engine(mock_packs)
    sid = _finish(engine)
    engine.run_turn(sid, "OTP", None, "typed")
    flat = repr(engine.store.stat_rows())
    for secret in (sid, "Ramesh", "RAMESH", "9876543210", "1991"):
        assert secret not in flat


def test_the_numbers_stay_when_the_session_is_deleted(mock_packs) -> None:
    engine = _engine(mock_packs)
    sid = _finish(engine)
    engine.delete(sid)
    assert summarize(engine.store.stat_rows()).forms_completed == 1


def test_an_uploaded_form_is_counted_without_its_id() -> None:
    rows = [("2026-11-29", "form_completed", "uploaded", "gu-IN", 12, 180, 12)]
    out = summarize(rows)
    assert out.by_form == {"uploaded": 1} and out.voice_only_percent == 100


def test_the_endpoint_returns_totals(client) -> None:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    spoken = ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]
    for text in spoken:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "voice"})
    body = client.get("/api/stats").json()
    assert body["forms_completed"] == 1
    assert body["by_language"] == {"gu-IN": 1}
    assert body["voice_only_percent"] == 100
    assert sid not in str(body)


def test_the_demo_seed_is_not_counted_as_a_customer(keyless_settings) -> None:
    from fastapi.testclient import TestClient

    from app import demo_seed
    from app.main import create_app

    app = create_app(settings=keyless_settings)
    demo_seed.seed(app)
    with TestClient(app) as client:
        assert client.get("/api/stats").json()["forms_completed"] == 0
