"""Session storage: one SQLite table, one JSON document per session.

The standard library ``sqlite3`` is enough for the demo and adds no
dependency. The path ``:memory:`` keeps everything in RAM (tests).

In Docker the file is ``/srv/data/sessions.db``. That directory is not a
volume, so sessions end when the container is removed. This is on purpose:
a session holds an Aadhaar number, and docs/design-rules.md says to purge it.
"""

from __future__ import annotations

import datetime as dt
import logging
import sqlite3
import threading
from pathlib import Path

from app.db import seal
from app.db.models import SessionState

log = logging.getLogger(__name__)

# Idle sessions older than this are deleted (at startup, and every 100 saves).
PURGE_AFTER_HOURS = 12.0

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sessions.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


# Counters for the impact numbers. One row per finished form or safety event.
# A row holds no session id, no name, no number and no word the customer said:
# it cannot be traced back to a person, so it is kept when the session is purged.
_STATS_SCHEMA = """
CREATE TABLE IF NOT EXISTS stats (
    day TEXT NOT NULL,
    kind TEXT NOT NULL,
    form TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    turns INTEGER NOT NULL DEFAULT 0,
    seconds INTEGER NOT NULL DEFAULT 0,
    voice_turns INTEGER NOT NULL DEFAULT 0
)
"""


# Which session a WhatsApp or phone caller is in. The key is a hash of the
# number, never the number: the table says "this caller has a session", not who.
_CHANNEL_SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_sessions (
    sender_hash TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


# How each box of each reviewed form goes: asked, misheard, rejected. No session
# id and no value, only counts for a form's box, so the hardest boxes show up.
_FIELD_STATS_SCHEMA = """
CREATE TABLE IF NOT EXISTS field_stats (
    form TEXT NOT NULL,
    field TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    errors INTEGER NOT NULL DEFAULT 0,
    noes INTEGER NOT NULL DEFAULT 0,
    typed INTEGER NOT NULL DEFAULT 0,
    assisted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (form, field)
)
"""

_FIELD_COUNTERS = ("attempts", "errors", "noes", "typed", "assisted")


class StaleSession(RuntimeError):
    """The session was written by someone else after this copy was read."""


class SessionStore:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = str(path)
        if self.path != ":memory:":
            try:
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                # The app must start. Without a writable disk, keep sessions in RAM.
                log.warning("Cannot create %s (%s). Sessions stay in memory.", self.path, exc)
                self.path = ":memory:"
        self._lock = threading.Lock()
        self._saves = 0
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(_SCHEMA)
        self._db.execute(_STATS_SCHEMA)
        self._db.execute(_CHANNEL_SCHEMA)
        self._db.execute(_FIELD_STATS_SCHEMA)
        # A database made before sessions had a version: add the column, every row at 0.
        columns = {row[1] for row in self._db.execute("PRAGMA table_info(sessions)")}
        if "version" not in columns:
            self._db.execute("ALTER TABLE sessions ADD COLUMN version INTEGER NOT NULL DEFAULT 0")
        self._db.commit()

    def save(self, session: SessionState, *, force: bool = False) -> None:
        """Write the session, unless someone else wrote it since this copy was read.

        Every write raises the session's version by one. A copy read at
        version 7 may be written only while the stored one is still at 7;
        otherwise another request (another worker process, another server)
        has answered a turn in between, and writing this copy would silently
        undo it. That raises ``StaleSession`` and nothing is written.

        ``force`` writes regardless: for a session carried by the browser
        (sealed sessions), where the copy that arrives IS the truth.
        """
        with self._lock:
            read_at = session.version
            session.version = read_at + 1
            row = (session.session_id, session.model_dump_json(), session.updated_at.isoformat(), session.version)
            try:
                if force:
                    self._db.execute(
                        "INSERT INTO sessions (id, state_json, updated_at, version) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(id) DO UPDATE SET state_json = excluded.state_json, "
                        "updated_at = excluded.updated_at, version = excluded.version",
                        row,
                    )
                else:
                    done = self._db.execute(
                        "UPDATE sessions SET state_json = ?, updated_at = ?, version = ? WHERE id = ? AND version = ?",
                        (row[1], row[2], row[3], row[0], read_at),
                    )
                    if done.rowcount == 0:
                        exists = self._db.execute("SELECT 1 FROM sessions WHERE id = ?", (row[0],)).fetchone()
                        if exists:
                            raise StaleSession(session.session_id)
                        self._db.execute(
                            "INSERT INTO sessions (id, state_json, updated_at, version) VALUES (?, ?, ?, ?)", row
                        )
                self._db.commit()
            except (StaleSession, sqlite3.IntegrityError) as exc:
                self._db.rollback()
                session.version = read_at  # this copy was not written
                if isinstance(exc, StaleSession):
                    raise
                raise StaleSession(session.session_id) from exc  # two first writes raced
        self._saves += 1
        if self._saves % 100 == 0:
            self.purge_idle()
        saved = seal.saved_in_request.get()
        if saved is not None:  # sealed sessions are on: the response carries this one
            saved.append(session)

    def get(self, session_id: str) -> SessionState | None:
        with self._lock:
            row = self._db.execute(
                "SELECT state_json FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return SessionState.model_validate_json(row[0]) if row else None

    def purge_idle(self, hours: float = PURGE_AFTER_HOURS) -> int:
        """Delete sessions untouched for ``hours``: they hold a customer's details,
        and a branch conversation takes minutes. Returns how many were deleted."""
        cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).isoformat()
        with self._lock:
            n = self._db.execute("DELETE FROM sessions WHERE updated_at < ?", (cutoff,)).rowcount
            self._db.commit()
        if n:
            log.info("Purged %d idle session(s).", n)
        return n

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._db.commit()

    def record_stat(
        self,
        kind: str,
        day: dt.date,
        *,
        form: str = "",
        language: str = "",
        turns: int = 0,
        seconds: int = 0,
        voice_turns: int = 0,
    ) -> None:
        """Count one event for the impact numbers. Never pass anything about a person."""
        with self._lock:
            self._db.execute(
                "INSERT INTO stats (day, kind, form, language, turns, seconds, voice_turns) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (day.isoformat(), kind, form, language, turns, seconds, voice_turns),
            )
            self._db.commit()

    def stat_rows(self) -> list[tuple[str, str, str, str, int, int, int]]:
        """Every counter row: (day, kind, form, language, turns, seconds, voice_turns)."""
        with self._lock:
            return list(
                self._db.execute(
                    "SELECT day, kind, form, language, turns, seconds, voice_turns FROM stats ORDER BY day"
                )
            )

    def bump_field(self, form: str, field: str, **counters: int) -> None:
        """Add to the counters of one box of one form: attempts, errors, noes, typed, assisted."""
        wanted = {k: int(v) for k, v in counters.items() if k in _FIELD_COUNTERS and v}
        if not wanted:
            return
        names = list(wanted)
        with self._lock:
            self._db.execute(
                f"INSERT INTO field_stats (form, field, {', '.join(names)}) "  # noqa: S608 - names are from a fixed tuple
                f"VALUES (?, ?, {', '.join('?' for _ in names)}) "
                "ON CONFLICT(form, field) DO UPDATE SET "
                + ", ".join(f"{n} = {n} + excluded.{n}" for n in names),
                (form, field, *[wanted[n] for n in names]),
            )
            self._db.commit()

    def field_stat_rows(self) -> list[tuple[str, str, int, int, int, int, int]]:
        """Every box's counters: (form, field, attempts, errors, noes, typed, assisted)."""
        with self._lock:
            return list(
                self._db.execute(
                    "SELECT form, field, attempts, errors, noes, typed, assisted FROM field_stats ORDER BY form, field"
                )
            )

    # -- which session a caller is in (WhatsApp, phone) ------------------------

    def channel_session(self, sender_hash: str, max_age_hours: float = PURGE_AFTER_HOURS) -> str | None:
        """The caller's session id, or None when there is none or it is too old."""
        cutoff = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=max_age_hours)).isoformat()
        with self._lock:
            row = self._db.execute(
                "SELECT session_id FROM channel_sessions WHERE sender_hash = ? AND updated_at >= ?",
                (sender_hash, cutoff),
            ).fetchone()
        return row[0] if row else None

    def set_channel_session(self, sender_hash: str, session_id: str) -> None:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self._lock:
            self._db.execute(
                "INSERT INTO channel_sessions (sender_hash, session_id, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(sender_hash) DO UPDATE SET session_id = excluded.session_id, "
                "updated_at = excluded.updated_at",
                (sender_hash, session_id, now),
            )
            self._db.commit()

    def drop_channel_session(self, sender_hash: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM channel_sessions WHERE sender_hash = ?", (sender_hash,))
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()
