"""Document OCR: fixture path, privacy rules and upload limits. Runs offline, no keys."""

from __future__ import annotations

import json
import logging
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import documents
from app.config import Settings
from app.main import create_app
from app.ocr import document_reader
from app.ocr.document_reader import (
    FIXTURES_DIR,
    MAX_IMAGE_BYTES,
    DocumentReader,
    sniff_image_mime,
)
from app.validators import validate_aadhaar, verhoeff_valid

FAKE_AADHAAR = json.loads((FIXTURES_DIR / "sample_aadhaar.json").read_text(encoding="utf-8"))[
    "fields"
]["aadhaar"]["value"]

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 64


@pytest.fixture
def ocr_client(keyless_settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings=keyless_settings)
    app.include_router(documents.router, prefix="/api")
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def session_id(ocr_client: TestClient) -> str:
    return ocr_client.post("/api/sessions").json()["session_id"]


@pytest.fixture
def temp_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Send every temp file to a folder that the test can inspect."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return tmp_path


def _post(client: TestClient, sid: str, data: bytes, mime: str = "image/jpeg", **form: str):
    return client.post(
        f"/api/sessions/{sid}/documents",
        files={"file": ("secret_name.jpg", data, mime)},
        data=form,
    )


def test_fixture_aadhaar_fails_the_real_checksum():
    assert len(FAKE_AADHAAR) == 12
    assert not verhoeff_valid(FAKE_AADHAAR)
    assert validate_aadhaar(FAKE_AADHAAR).ok is False


def test_fixture_data_is_obviously_fake():
    for name in ("sample_aadhaar.json", "sample_pan.json"):
        text = (FIXTURES_DIR / name).read_text(encoding="utf-8")
        assert "SAMPLE NAME / નમૂનો" in text


def test_keyless_upload_returns_masked_sample_fields(ocr_client: TestClient, session_id: str):
    r = _post(ocr_client, session_id, JPEG)
    assert r.status_code == 200
    body = r.json()
    assert body["doc_type"] == "aadhaar"
    assert body["readable"] is True
    assert body["provider"] == "fixture"
    assert body["keyless"] is True
    assert body["fallback_reason"] == "openai_key_not_set"
    assert body["stored"] is False
    assert body["fields"]["aadhaar"]["value"] == "XXXXXXXX" + FAKE_AADHAAR[-4:]
    assert FAKE_AADHAAR not in r.text
    assert 0.0 <= body["fields"]["full_name"]["confidence"] <= 1.0
    assert any("Sample data" in i for i in body["issues"])
    assert any("checksum" in i for i in body["issues"])


def test_pan_hint_returns_masked_pan(ocr_client: TestClient, session_id: str):
    r = _post(ocr_client, session_id, PNG, "image/png", doc_type_hint="pan")
    body = r.json()
    assert body["doc_type"] == "pan"
    assert body["fields"]["pan"]["value"].startswith("XXXXXX")


def test_the_endpoint_does_not_write_to_the_session(ocr_client: TestClient, session_id: str):
    before = ocr_client.get(f"/api/sessions/{session_id}").json()
    _post(ocr_client, session_id, JPEG)
    after = ocr_client.get(f"/api/sessions/{session_id}").json()
    assert after["values"] == before["values"] == {}


def test_webp_is_accepted(ocr_client: TestClient, session_id: str):
    assert _post(ocr_client, session_id, WEBP, "image/webp").status_code == 200


def test_oversize_upload_is_413_with_the_project_error(ocr_client: TestClient, session_id: str):
    r = _post(ocr_client, session_id, JPEG + b"\x00" * MAX_IMAGE_BYTES)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "payload_too_large"


def test_non_image_content_type_is_415(ocr_client: TestClient, session_id: str):
    r = _post(ocr_client, session_id, b"%PDF-1.4", "application/pdf")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_media_type"


def test_wrong_magic_bytes_are_415_even_with_an_image_type(ocr_client: TestClient, session_id: str):
    r = _post(ocr_client, session_id, b"not an image at all", "image/jpeg")
    assert r.status_code == 415
    assert "not a JPEG, PNG or WebP" in r.json()["error"]["message"]


def test_unknown_session_is_404(ocr_client: TestClient):
    r = _post(ocr_client, "no-such-session", JPEG)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_sniff_image_mime():
    assert sniff_image_mime(JPEG) == "image/jpeg"
    assert sniff_image_mime(PNG) == "image/png"
    assert sniff_image_mime(WEBP) == "image/webp"
    assert sniff_image_mime(b"GIF89a....") is None
    assert sniff_image_mime(b"") is None


def test_temp_file_is_gone_after_success(temp_dir: Path, keyless_settings: Settings):
    DocumentReader(keyless_settings).read(JPEG, "image/jpeg")
    assert list(temp_dir.iterdir()) == []


def test_temp_file_is_gone_after_a_failure(
    temp_dir: Path, keyless_settings: Settings, monkeypatch: pytest.MonkeyPatch
):
    seen: list[Path] = []

    def boom(self, image: bytes, mime: str, hint: str):
        seen.extend(temp_dir.iterdir())
        raise RuntimeError("provider crashed")

    monkeypatch.setattr(document_reader.FixtureProvider, "extract", boom)
    with pytest.raises(RuntimeError):
        DocumentReader(keyless_settings).read(JPEG, "image/jpeg")
    assert len(seen) == 1  # the file existed during extraction
    assert list(temp_dir.iterdir()) == []


def test_temp_file_is_gone_after_a_failed_request(
    temp_dir: Path, ocr_client: TestClient, session_id: str, monkeypatch: pytest.MonkeyPatch
):
    def boom(self, image: bytes, mime: str, hint: str):
        raise RuntimeError("provider crashed")

    monkeypatch.setattr(document_reader.FixtureProvider, "extract", boom)
    r = _post(ocr_client, session_id, JPEG)
    assert r.status_code == 500
    assert [p for p in temp_dir.iterdir() if p.name.startswith("bs_doc_")] == []


def test_no_log_holds_the_full_aadhaar_or_the_file_name(
    ocr_client: TestClient, session_id: str, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    _post(ocr_client, session_id, JPEG)
    assert any("OCR done" in r.getMessage() for r in caplog.records)
    spaced = f"{FAKE_AADHAAR[:4]} {FAKE_AADHAAR[4:8]} {FAKE_AADHAAR[8:]}"
    for record in caplog.records:
        text = record.getMessage() + str(record.args)
        assert FAKE_AADHAAR not in text
        assert spaced not in text
        assert "secret_name" not in text


def test_a_key_without_network_falls_back_to_the_fixture(
    temp_dir: Path, monkeypatch: pytest.MonkeyPatch
):
    settings = Settings.from_env({"OPENAI_API_KEY": "sk-test-not-real"})

    def down(self, image: bytes, mime: str, hint: str):
        raise document_reader.ProviderUnavailable("ConnectError")

    monkeypatch.setattr(document_reader.OpenAIVisionProvider, "extract", down)
    result = DocumentReader(settings).read(JPEG, "image/jpeg")
    assert result.provider == "fixture"
    assert result.fallback_reason == "openai_failed"
    assert list(temp_dir.iterdir()) == []


def test_the_vision_model_name_comes_from_the_environment():
    settings = Settings.from_env({"OPENAI_API_KEY": "sk-test-not-real"})
    reader = DocumentReader(settings, environ={"OPENAI_VISION_MODEL": "my-vision-model"})
    provider, _ = reader._provider("openai")
    assert provider is not None and provider._model == "my-vision-model"
    assert reader.resolve() == "openai"


def test_no_key_resolves_to_the_fixture(keyless_settings: Settings):
    assert DocumentReader(keyless_settings).resolve() == "fixture"
