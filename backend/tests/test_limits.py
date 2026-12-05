"""T1: rate limits, the voice socket's origin check, and the hosted-speech disclosure."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest
from starlette.websockets import WebSocketDisconnect

from app.agent.orchestrator import ConversationEngine
from app.agent.strings import t
from app.api import limits
from app.config import Settings
from app.db.store import SessionStore
from app.forms.models import Language
from app.forms.pack import load_all

NGINX = Path(__file__).resolve().parent.parent.parent / "nginx" / "nginx.conf"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- the limiter ------------------------------------------------------------------


def test_the_guard_allows_the_limit_and_refuses_the_next_call() -> None:
    clock = Clock()
    guard = limits.RateGuard(3, clock)
    assert [guard.allow("a") for _ in range(4)] == [True, True, True, False]
    assert guard.allow("b") is True  # Another address has its own count.


def test_the_guard_forgets_calls_older_than_a_minute() -> None:
    clock = Clock()
    guard = limits.RateGuard(2, clock)
    assert guard.allow("a") and guard.allow("a") and not guard.allow("a")
    clock.now += 61
    assert guard.allow("a")


def test_text_to_speech_is_limited_per_address(client) -> None:
    client.app.state.limits = {"tts": limits.RateGuard(2)}
    body = {"text": "નમસ્તે", "language": "gu-IN"}
    codes = [client.post("/api/speech/tts", json=body).status_code for _ in range(3)]
    assert codes[:2] == [200, 200] and codes[2] == 429
    refused = client.post("/api/speech/tts", json=body)
    assert refused.json()["error"]["message"]  # The app's own error body.
    # The first hop nginx recorded names the caller: another address is not held back.
    other = client.post("/api/speech/tts", json=body, headers={"X-Forwarded-For": "203.0.113.9, 10.0.0.1"})
    assert other.status_code == 200


def test_a_normal_conversation_is_far_below_the_limit(client) -> None:
    body = {"text": "નમસ્તે", "language": "gu-IN"}
    assert all(client.post("/api/speech/tts", json=body).status_code == 200 for _ in range(30))


# --- the voice socket's origin ------------------------------------------------------


def _settings(base: str = "https://bolo.example.org") -> Settings:
    return Settings.from_env({"PUBLIC_BASE_URL": base})


@pytest.mark.parametrize(
    "origin",
    [None, "", "http://localhost:8080", "http://127.0.0.1:5173", "https://bolo.example.org", "https://BOLO.example.org:443"],
)
def test_our_own_pages_and_non_browser_clients_may_open_the_socket(origin) -> None:
    assert limits.origin_allowed(origin, _settings())


@pytest.mark.parametrize(
    "origin",
    ["https://evil.example.com", "https://bolo.example.org.evil.com", "http://localhost.evil.com", "null"],
)
def test_a_page_from_another_site_may_not(origin: str) -> None:
    assert not limits.origin_allowed(origin, _settings())


def test_extra_origins_come_from_a_comma_list() -> None:
    extra = "https://desk.partner.in, https://kiosk.partner.in"
    assert limits.origin_allowed("https://kiosk.partner.in", _settings(), extra)
    assert not limits.origin_allowed("https://other.partner.in", _settings(), extra)


def test_the_voice_socket_refuses_a_foreign_origin(client) -> None:
    with pytest.raises(WebSocketDisconnect) as closed:
        with client.websocket_connect("/ws/voice", headers={"origin": "https://evil.example.com"}):
            pass
    assert closed.value.code == 1008


def test_the_voice_socket_accepts_our_own_origin(client) -> None:
    with client.websocket_connect("/ws/voice", headers={"origin": "http://localhost:8080"}) as ws:
        ws.send_json({"type": "ping"})


# --- the hosted-speech disclosure ----------------------------------------------------


def test_the_consent_names_the_speech_server_only_when_the_voice_goes_there(mock_packs) -> None:
    def opening(hosted: bool) -> str:
        engine = ConversationEngine(
            SessionStore(":memory:"), load_all(mock_packs), today=lambda: dt.date(2026, 11, 29), hosted_speech=hosted
        )
        return engine.create_session(language=Language.GU).last_agent_text or ""

    note = t("hosted_speech_note", Language.GU)
    assert note in opening(True)
    assert note not in opening(False)
    assert t("consent_ask", Language.GU) in opening(True)  # The question itself is still asked.


def test_the_disclosure_exists_in_three_languages() -> None:
    for lang in (Language.GU, Language.HI, Language.EN):
        assert t("hosted_speech_note", lang)


# --- nginx ---------------------------------------------------------------------------


def test_nginx_limits_speech_sends_and_sockets() -> None:
    conf = NGINX.read_text(encoding="utf-8")
    assert "limit_req_zone  $binary_remote_addr zone=speech:10m rate=40r/m;" in conf
    assert "limit_req_zone  $binary_remote_addr zone=send:10m   rate=6r/m;" in conf
    assert "limit_conn_zone $binary_remote_addr zone=ws:10m;" in conf
    assert "limit_req_status 429;" in conf
    assert "limit_req zone=speech burst=10" in conf
    assert "limit_req zone=send burst=3" in conf
    assert "limit_conn ws 3;" in conf
    assert conf.count("{") == conf.count("}")
