"""Session storage: one SQLite table, one JSON document per session.

The standard library ``sqlite3`` is enough for the demo and adds no
dependency. The path ``:memory:`` keeps everything in RAM (tests).

In Docker the file is ``/srv/data/sessions.db``. That directory is not a
volume, so sessions end when the container is removed. This is on purpose:
a session holds an Aadhaar number, and PLAN.md section 9 says to purge it.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path

from app.db import seal
from app.db.models import SessionState

log = logging.getLogger(__name__)

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "sessions.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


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
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute(_SCHEMA)
        self._db.commit()

    def save(self, session: SessionState) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO sessions (id, state_json, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET state_json = excluded.state_json, "
                "updated_at = excluded.updated_at",
                (session.session_id, session.model_dump_json(), session.updated_at.isoformat()),
            )
            self._db.commit()
        saved = seal.saved_in_request.get()
        if saved is not None:  # sealed sessions are on: the response carries this one
            saved.append(session)

    def get(self, session_id: str) -> SessionState | None:
        with self._lock:
            row = self._db.execute(
                "SELECT state_json FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return SessionState.model_validate_json(row[0]) if row else None

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()
