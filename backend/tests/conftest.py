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
# Tests never call the network: no borrowing speech from the hosted server.
os.environ["HOSTED_SPEECH_URL"] = "off"
# Most tests script a yes after every box. The lighter confirmation of low-risk
# boxes has its own tests (test_confirm_tiers.py), which switch it on.
os.environ["CONFIRM_MODE"] = "all_explicit"

from app.config import Settings  # noqa: E402
from app.forms.pack import PACKS_DIR  # noqa: E402
from app.main import create_app  # noqa: E402


ONLY_PACK = "mock_demo_form"


@pytest.fixture(scope="session")
def mock_packs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A packs directory with the specimen pack only.

    The real bank pack makes the agent ask which bank first. That is correct,
    and it is not what most tests measure, so they get one pack.
    """
    import shutil

    root = tmp_path_factory.mktemp("form_packs")
    shutil.copytree(PACKS_DIR / ONLY_PACK, root / ONLY_PACK)
    return root


@pytest.fixture
def keyless_settings() -> Settings:
    """The judges' path: no environment variables at all."""
    return Settings.from_env({})


@pytest.fixture
def client(keyless_settings: Settings, mock_packs: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings=keyless_settings, packs_dir=mock_packs)) as c:
        yield c
