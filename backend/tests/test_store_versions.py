"""E3: a stale copy of a session is never written over a newer one. E6: per-box counters."""

from __future__ import annotations

import datetime as dt
import sqlite3

import pytest

from app.agent.orchestrator import ConversationEngine
from app.api.stats import hardest
from app.db.models import SessionState
from app.db.store import SessionStore, StaleSession
from app.forms.models import Language
from app.forms.pack import load_all

TODAY = dt.date(2026, 11, 29)


def _state(session_id: str = "s1") -> SessionState:
    now = dt.datetime(2026, 11, 29, 5, 0, tzinfo=dt.timezone.utc)
    return SessionState(session_id=session_id, created_at=now, updated_at=now)


# --- versions ---------------------------------------------------------------------


def test_every_write_raises_the_version_by_one() -> None:
    store = SessionStore(":memory:")
    state = _state()
    store.save(state)
    assert state.version == 1 and store.get("s1").version == 1
    store.save(state)
    assert store.get("s1").version == 2


def test_a_copy_read_before_another_write_cannot_be_written() -> None:
    store = SessionStore(":memory:")
    store.save(_state())
    mine, theirs = store.get("s1"), store.get("s1")
    theirs.turns = 5
    store.save(theirs)  # Another worker answers a turn.
    mine.turns = 99
    with pytest.raises(StaleSession):
        store.save(mine)
    assert store.get("s1").turns == 5  # Their turn is not undone.
    assert mine.version == 1  # Our copy still says what it was read at.


def test_after_reading_again_the_write_goes_through() -> None:
    store = SessionStore(":memory:")
    store.save(_state())
    stale = store.get("s1")
    store.save(store.get("s1"))
    with pytest.raises(StaleSession):
        store.save(stale)
    fresh = store.get("s1")
    fresh.turns = 7
    store.save(fresh)
    assert store.get("s1").turns == 7


def test_force_writes_the_copy_the_browser_carries() -> None:
    """Sealed sessions: the copy that arrives is the session, whatever this server holds."""
    store = SessionStore(":memory:")
    store.save(_state())
    carried = _state()
    carried.turns = 3
    store.save(carried, force=True)
    assert store.get("s1").turns == 3
    store.save(store.get("s1"))  # And normal writes go on from there.


def test_two_first_writes_of_one_id_do_not_both_win() -> None:
    store = SessionStore(":memory:")
    store.save(_state())
    with pytest.raises(StaleSession):
        store.save(_state())  # A second "new" session with the same id.


def test_a_database_from_before_versions_is_upgraded(tmp_path) -> None:
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, state_json TEXT NOT NULL, updated_at TEXT NOT NULL)")
    state = _state()
    old.execute(
        "INSERT INTO sessions VALUES (?, ?, ?)",
        ("s1", state.model_dump_json(exclude={"version"}), state.updated_at.isoformat()),
    )
    old.commit()
    old.close()
    store = SessionStore(path)
    loaded = store.get("s1")
    assert loaded is not None and loaded.version == 0
    loaded.turns = 1
    store.save(loaded)
    assert store.get("s1").turns == 1 and store.get("s1").version == 1
    store.close()


def test_a_turn_that_lost_the_race_is_dropped_and_says_so(mock_packs) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)
    sid = engine.create_session(language=Language.EN).session_id
    engine.run_turn(sid, "yes", None, "typed")

    real_get = engine.get
    raced = {"done": False}

    def get_then_someone_else_writes(session_id: str):
        state = real_get(session_id)
        if not raced["done"]:
            raced["done"] = True
            other = real_get(session_id)
            other.turns = 50  # Another worker's turn lands first.
            engine.store.save(other)
        return state

    engine.get = get_then_someone_else_writes  # type: ignore[method-assign]
    reply = engine.run_turn(sid, "Ramesh Patel", None, "typed")
    engine.get = real_get  # type: ignore[method-assign]

    assert reply.error is not None and reply.error.code == "turn_in_progress"
    stored = engine.get(sid)
    assert stored.turns == 50 and stored.pending is None  # Ours was not written over theirs.
    again = engine.run_turn(sid, "Ramesh Patel", None, "typed")
    assert again.error is None and again.needs_confirm


def test_an_ordinary_conversation_never_sees_the_error(mock_packs) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)
    sid = engine.create_session(language=Language.EN).session_id
    for text in ["yes", "Ramesh Patel", "yes", "17/04/1991", "yes", "male", "yes", "9876543210", "yes", "yes", "yes, make the form"]:
        assert engine.run_turn(sid, text, None, "typed").error is None
    assert engine.get(sid).confirmed and engine.get(sid).version > 10


# --- per-box counters ----------------------------------------------------------------


def test_counters_add_up_for_one_box() -> None:
    store = SessionStore(":memory:")
    store.bump_field("form_a", "mobile", attempts=1, typed=1)
    store.bump_field("form_a", "mobile", attempts=1, errors=1)
    store.bump_field("form_a", "mobile", noes=1)
    store.bump_field("form_a", "dob", attempts=1)
    store.bump_field("form_a", "dob", attempts=0, unknown=4)  # Nothing to add: no row touched.
    assert store.field_stat_rows() == [("form_a", "dob", 1, 0, 0, 0, 0), ("form_a", "mobile", 2, 1, 1, 1, 0)]


def test_the_engine_counts_tries_misreads_and_rejections(mock_packs) -> None:
    engine = ConversationEngine(SessionStore(":memory:"), load_all(mock_packs), today=lambda: TODAY)
    sid = engine.create_session(language=Language.EN).session_id
    for text in ["yes", "Ramesh Patel", "no", "Suresh Patel", "yes", "not a date", "17/04/1991", "yes"]:
        engine.run_turn(sid, text, None, "voice" if text == "17/04/1991" else "typed")
    rows = {(form, field): rest for form, field, *rest in engine.store.field_stat_rows()}
    assert rows[("mock_demo_form", "full_name")] == [2, 0, 1, 2, 0]  # Two tries, one rejected.
    assert rows[("mock_demo_form", "dob")] == [2, 1, 0, 1, 0]  # Two tries, one not understood, one typed.
    flat = repr(engine.store.field_stat_rows())
    assert "Ramesh" not in flat and "RAMESH" not in flat and "1991" not in flat and sid not in flat


def test_an_uploaded_forms_boxes_are_not_counted() -> None:
    from pathlib import Path

    from app.forms import ingest, pack_builder
    from app.forms.pack import PACKS_DIR, PackRegistry

    pdf = (Path(PACKS_DIR) / "mock_demo_form" / "form.pdf").read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    engine = ConversationEngine(SessionStore(":memory:"), PackRegistry(), today=lambda: TODAY)
    state = _state()
    engine._field_stat(state, pack, "full_name", attempts=1)
    assert engine.store.field_stat_rows() == []


def test_the_hardest_boxes_are_ranked_by_their_share_of_trouble() -> None:
    rows = [
        ("f", "mobile", 10, 4, 1, 0, 0),  # 50%
        ("f", "name", 10, 0, 2, 0, 0),  # 20%
        ("f", "dob", 2, 2, 0, 0, 0),  # Asked too rarely to say anything.
        ("f", "gender", 10, 0, 0, 0, 0),  # No trouble: not listed.
    ]
    ranked = hardest(rows)
    assert [(h.field, h.trouble_percent) for h in ranked] == [("mobile", 50), ("name", 20)]


def test_the_stats_endpoint_lists_the_hardest_boxes(client) -> None:
    sid = client.post("/api/sessions", json={"language": "en-IN"}).json()["session_id"]
    for text in ["yes", "x1", "x2", "x3", "Ramesh Patel"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    body = client.get("/api/stats").json()
    assert body["hardest_fields"] and body["hardest_fields"][0]["field"] == "full_name"
    assert body["deliveries"] == {}
