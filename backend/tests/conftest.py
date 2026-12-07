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
# Tests never read baked audio either, and never load the voice model: a
# developer who has run scripts/prebake_voice.py must not get a different suite
# from CI, and starting the app in a test must not load 96 MB of ONNX.
# test_local_tts.py points both at its own directories.
os.environ["TTS_PREBAKE_DIR"] = str(BACKEND_DIR / "tests" / "nothing-is-baked-here")
os.environ["TTS_LOCAL_MODEL_DIR"] = str(BACKEND_DIR / "tests" / "no-model-is-here")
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
