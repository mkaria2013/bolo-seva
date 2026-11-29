"""Sealed sessions: two copies of the app with separate stores serve one conversation.

This is the serverless case (Vercel): each request may land on another copy.
Made-up data only.
"""

from __future__ import annotations

import itertools

import pytest
from fastapi.testclient import TestClient

from app.db import seal
from app.main import create_app

KEY = "test-seal-key-not-a-real-secret"


@pytest.fixture
def copies(monkeypatch):
    monkeypatch.setenv(seal.KEY_ENV, KEY)
    with TestClient(create_app(session_db=":memory:")) as a, TestClient(create_app(session_db=":memory:")) as b:
        yield a, b


class Browser:
    """Keeps the latest seal, as the frontend does, and alternates between copies."""

    def __init__(self, copies):
        self.next = itertools.cycle(copies)
        self.token: str | None = None

    def post(self, path, body):
        headers = {seal.HEADER: self.token} if self.token else {}
        r = next(self.next).post(path, json=body, headers=headers)
        self.token = r.headers.get(seal.HEADER, self.token)
        return r


ANSWERS = {"applicant_name": "રમેશભાઈ પટેલ", "dob": "17 એપ્રિલ 1991", "gender": "પુરુષ", "mobile": "9876543210"}


def _talk(browser) -> tuple[str, dict]:
    r = browser.post("/api/sessions", {"language": "gu-IN"})
    assert r.status_code == 201 and browser.token
    sid = r.json()["session_id"]
    j = browser.post(f"/api/sessions/{sid}/turn", {"text": "હા", "source": "typed"}).json()
    j = browser.post(f"/api/sessions/{sid}/turn", {"text": "ડેમો બેંક", "source": "typed"}).json()
    for _ in range(30):
        if j["state"] == "RENDER_PDF":
            break
        cur = j.get("current_field")
        if j["state"] == "FINAL_CONFIRM":
            text = "હા, ફોર્મ બનાવો"
        elif j["state"] == "FILLING" and not j["needs_confirm"] and cur in ANSWERS:
            text = ANSWERS[cur]
        else:
            text = "હા"
        r = browser.post(f"/api/sessions/{sid}/turn", {"text": text, "source": "typed"})
        assert r.status_code == 200, r.text
        j = r.json()
    return sid, j


def test_a_whole_conversation_across_two_copies(copies):
    browser = Browser(copies)
    sid, j = _talk(browser)
    assert j["state"] == "RENDER_PDF"
    r = browser.post(f"/api/sessions/{sid}/render", {})
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"


def test_without_the_seal_the_other_copy_does_not_know_the_session(copies):
    a, b = copies
    sid = a.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    assert b.get(f"/api/sessions/{sid}").status_code == 404


def test_a_changed_seal_is_refused(copies):
    a, b = copies
    r = a.post("/api/sessions", json={"language": "gu-IN"})
    sid, token = r.json()["session_id"], r.headers[seal.HEADER]
    head, body = token.rsplit(".", 1)
    flipped = body[:-5] + ("A" if body[-5] != "A" else "B") + body[-4:]
    assert b.get(f"/api/sessions/{sid}", headers={seal.HEADER: f"{head}.{flipped}"}).status_code == 404
    assert b.get(f"/api/sessions/{sid}", headers={seal.HEADER: token}).status_code == 200


def test_a_seal_for_another_session_is_refused(copies):
    a, b = copies
    first = a.post("/api/sessions", json={"language": "gu-IN"})
    other = a.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    assert b.get(f"/api/sessions/{other}", headers={seal.HEADER: first.headers[seal.HEADER]}).status_code == 404


def test_the_seal_does_not_show_the_customers_details(copies):
    browser = Browser(copies)
    _talk(browser)
    assert "9876543210" not in browser.token and "રમેશ" not in browser.token


def test_an_older_copy_is_brought_up_to_date(copies):
    a, b = copies
    r = a.post("/api/sessions", json={"language": "gu-IN"})
    sid = r.json()["session_id"]
    old = r.headers[seal.HEADER]
    b.post(f"/api/sessions/{sid}/turn", json={"text": "હા", "source": "typed"}, headers={seal.HEADER: old})
    r = b.post(f"/api/sessions/{sid}/turn", json={"text": "ડેમો બેંક", "source": "typed"}, headers={seal.HEADER: old})
    new = r.headers[seal.HEADER]
    # Copy a still has turn 0; the newer seal wins.
    assert a.get(f"/api/sessions/{sid}", headers={seal.HEADER: new}).json()["form_id"] == "mock_demo_form"


def test_without_a_key_nothing_is_sealed(monkeypatch):
    monkeypatch.delenv(seal.KEY_ENV, raising=False)
    with TestClient(create_app(session_db=":memory:")) as c:
        assert seal.HEADER not in c.post("/api/sessions", json={"language": "gu-IN"}).headers
