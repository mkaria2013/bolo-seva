from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))
# Sessions stay in RAM during tests: no data/sessions.db file is written.
os.environ.setdefault("SESSION_DB_PATH", ":memory:")

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def keyless_settings() -> Settings:
    """The judges' path: no environment variables at all."""
    return Settings.from_env({})


@pytest.fixture
def client(keyless_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings=keyless_settings)) as c:
        yield c
