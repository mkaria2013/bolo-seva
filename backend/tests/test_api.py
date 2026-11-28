"""HTTP behaviour of /api/health, /api/status and /api/forms."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_status_is_fully_keyless_with_no_environment(client: TestClient):
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert body["keyless"] is True
    assert body["basis"] == "configuration"
    caps = {c["capability"]: c for c in body["capabilities"]}
    assert caps["stt"]["active_provider"] == "browser" and caps["stt"]["mode"] == "keyless"
    assert caps["tts"]["active_provider"] == "browser"
    assert caps["llm"]["active_provider"] == "rules"
    assert caps["ocr"]["active_provider"] == "fixture"
    assert caps["form_source"]["mode"] == "keyless"
    # Live fetch is not built yet (A4.1). Status must not claim it.
    assert caps["form_source"]["active_provider"] == "bundled"
    assert caps["whatsapp"]["mode"] == "key_not_set"
    assert caps["email"]["mode"] == "key_not_set"
    sarvam = caps["stt"]["chain"][0]
    assert sarvam == {"provider": "sarvam", "ready": False, "reason": "key_not_set"}
    assert body["form_packs"] == {"loaded": ["mock_demo_form"], "errors": []}


def test_status_reports_a_key_but_never_its_value():
    # Not key-shaped on purpose: an "sk-..." literal trips the gitleaks hook.
    secret = "placeholder-openai-value-1234"
    settings = Settings.from_env({"OPENAI_API_KEY": secret})
    with TestClient(create_app(settings=settings)) as c:
        r = c.get("/api/status")
    assert secret not in r.text
    caps = {x["capability"]: x for x in r.json()["capabilities"]}
    assert caps["llm"]["active_provider"] == "openai"
    assert caps["llm"]["mode"] == "local_key"
    # Sarvam is first in the STT chain but has no key, so OpenAI serves it.
    assert caps["stt"]["active_provider"] == "openai"
    assert r.json()["keyless"] is False


def test_unknown_provider_is_reported_not_fatal():
    settings = Settings.from_env({"TTS_CHAIN": "elevenlabs"})
    with TestClient(create_app(settings=settings)) as c:
        caps = {x["capability"]: x for x in c.get("/api/status").json()["capabilities"]}
    assert caps["tts"]["chain"][0]["reason"] == "unknown_provider"
    assert caps["tts"]["active_provider"] == "browser"


def test_list_forms(client: TestClient):
    r = client.get("/api/forms")
    assert r.status_code == 200
    (form,) = r.json()
    assert form["form_id"] == "mock_demo_form"
    assert form["specimen"] is True
    assert form["services"][0]["id"] == "demo"


def test_form_detail_has_fieldmap_services_rules_and_page_size(client: TestClient):
    r = client.get("/api/forms/mock_demo_form")
    assert r.status_code == 200
    body = r.json()
    assert body["form_source"] == "bundled"
    assert body["pdf_path"] == "/api/forms/mock_demo_form/pdf"
    assert body["page_sizes"][0]["page"] == 1
    assert round(body["page_sizes"][0]["width"]) == 595
    assert body["services"]["demo"]["require"] == ["full_name", "dob", "gender", "mobile"]
    assert "minor" in body["rules"]
    assert len(body["fields"]) == 8


def test_form_pdf_is_served_byte_for_byte(client: TestClient):
    r = client.get("/api/forms/mock_demo_form/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    detail = client.get("/api/forms/mock_demo_form").json()
    import hashlib

    assert hashlib.sha256(r.content).hexdigest() == detail["source"]["sha256"]


def test_unknown_form_gives_the_error_envelope(client: TestClient):
    r = client.get("/api/forms/no_such_form")
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "not_found", "message": "No form pack 'no_such_form'.", "details": None}
    }


def test_unknown_route_gives_the_error_envelope(client: TestClient):
    r = client.get("/api/nothing-here")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_wrong_method_gives_the_error_envelope(client: TestClient):
    r = client.post("/api/health")
    assert r.status_code == 405
    assert r.json()["error"]["code"] == "method_not_allowed"


def test_openapi_is_served_under_api(client: TestClient):
    r = client.get("/api/openapi.json")
    assert r.status_code == 200
    assert "/api/status" in r.json()["paths"]
