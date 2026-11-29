"""HTTP behaviour of /api/sessions (section 5.3)."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_create_returns_the_id_and_the_opening_line(client: TestClient):
    r = client.post("/api/sessions")
    assert r.status_code == 201
    body = r.json()
    assert body["session_id"]
    assert body["state"] == "GREETING" and body["language"] == "gu-IN"
    assert "બોલો સેવા" in body["agent_text"]


def test_create_with_an_unknown_form_is_404(client: TestClient):
    r = client.post("/api/sessions", json={"form_id": "no_such_form"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_turn_follows_the_contract_shape(client: TestClient):
    sid = client.post("/api/sessions").json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/turn", json={"text": "હા", "language_hint": "gu-IN", "source": "typed"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {
        "state", "language", "agent_text", "current_field", "form_updates", "progress", "needs_confirm", "error",
    }
    assert body["state"] == "FILLING" and body["current_field"] == "full_name"


def test_get_session_shows_masked_values_and_progress(client: TestClient):
    sid = client.post("/api/sessions").json()["session_id"]
    for text in ["હા", "રમેશભાઈ પટેલ", "હા"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text})
    view = client.get(f"/api/sessions/{sid}").json()
    assert view["values"] == {"full_name": "RAMESHBHAI PATEL"}
    assert view["progress"] == {"filled": 1, "required": 4, "skipped": 3}
    assert view["current_field"] == "dob"


def test_set_language_locks_it(client: TestClient):
    sid = client.post("/api/sessions").json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/language", json={"language": "hi-IN"})
    assert r.status_code == 200
    assert r.json()["language"] == "hi-IN" and r.json()["language_locked"] is True


def test_unknown_session_gives_the_error_envelope(client: TestClient):
    r = client.post("/api/sessions/nope/turn", json={"text": "હા"})
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "not_found", "message": "No session 'nope'.", "details": None}}
    assert client.get("/api/sessions/nope").status_code == 404


def test_empty_text_is_a_validation_error(client: TestClient):
    sid = client.post("/api/sessions").json()["session_id"]
    r = client.post(f"/api/sessions/{sid}/turn", json={"text": ""})
    assert r.status_code == 422
