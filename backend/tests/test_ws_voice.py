"""Behaviour of the /ws/voice WebSocket (task A5.5). Offline, no keys."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from app.config import Settings
from app.forms.models import WsEventName
from app.main import create_app
from app.ws import voice

EVENT_NAMES = {e.value for e in WsEventName}


@pytest.fixture
def client(mock_packs) -> Iterator[TestClient]:
    app = create_app(settings=Settings.from_env({}), packs_dir=mock_packs)
    # main.py does not include the voice router yet. The test does it.
    app.include_router(voice.router)
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _default_transcriber() -> Iterator[None]:
    old = voice.get_transcriber()
    voice.set_transcriber(voice.BrowserTranscriber())
    yield
    voice.set_transcriber(old)


def _session(client: TestClient) -> str:
    return client.post("/api/sessions").json()["session_id"]


def _until(ws: WebSocketTestSession, stop: WsEventName) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        msg = ws.receive_json()
        events.append(msg)
        if msg["event"] == stop.value:
            return events


def _names(events: list[dict[str, Any]]) -> list[str]:
    return [e["event"] for e in events]


def _start(ws: WebSocketTestSession, sid: str) -> None:
    ws.send_json({"type": "start", "session_id": sid, "language_hint": "gu-IN"})


def test_typed_turn_completes_a_field_end_to_end(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        _until(ws, WsEventName.STATE_CHANGE)
        ws.send_json({"type": "text", "text": "રમેશભાઈ પટેલ"})
        events = _until(ws, WsEventName.STATE_CHANGE)
        ws.send_json({"type": "text", "text": "હા"})  # confirm the name
        _until(ws, WsEventName.STATE_CHANGE)
    names = _names(events)
    assert names[0] == "final_transcript"
    for needed in ("agent_text", "form_update", "state_change", "provider_used"):
        assert needed in names
    update = next(e for e in events if e["event"] == "form_update")["data"]
    assert update["field_id"] == "full_name" and update["value"] == "RAMESHBHAI PATEL"
    assert update["source"] == "typed"
    # The REST view agrees with the socket.
    assert client.get(f"/api/sessions/{sid}").json()["values"]["full_name"] == "RAMESHBHAI PATEL"


def test_every_event_name_is_in_ws_event_name(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        events = _until(ws, WsEventName.STATE_CHANGE)
        ws.send_json({"type": "bogus"})
        events.append(ws.receive_json())
        ws.send_json({"type": "text", "text": "x" * 2001})
        events.append(ws.receive_json())
    assert events
    for e in events:
        assert set(e) == {"event", "data"}
        assert e["event"] in EVENT_NAMES


def test_text_before_start_is_an_error(client: TestClient):
    with client.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "text", "text": "હા"})
        msg = ws.receive_json()
    assert msg["event"] == "error" and msg["data"]["code"] == "not_started"


def test_unknown_session_is_an_error_and_the_socket_stays_open(client: TestClient):
    with client.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "start", "session_id": "nope"})
        assert ws.receive_json()["data"]["code"] == "not_found"
        ws.send_json({"type": "text", "text": "હા"})
        assert ws.receive_json()["data"]["code"] == "not_started"


def test_second_concurrent_turn_is_rejected(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    sid = _session(client)
    gate = threading.Event()
    real = voice.orchestrator.run_turn

    def slow(*args: Any, **kwargs: Any):
        gate.wait(timeout=5)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice.orchestrator, "run_turn", slow)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        first = ws.receive_json()  # final_transcript: the turn is now in flight
        assert first["event"] == "final_transcript"
        ws.send_json({"type": "text", "text": "બીજું"})
        rejected = ws.receive_json()
        assert rejected["event"] == "error"
        assert rejected["data"]["code"] == "turn_in_progress"
        gate.set()
        rest = _until(ws, WsEventName.STATE_CHANGE)
    assert "agent_text" in _names(rest)


def test_oversize_audio_buffer_gives_an_error(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        chunk = b"\x00" * 64_000  # 2 seconds
        for _ in range(16):  # 32 seconds in total
            ws.send_bytes(chunk)
        msg = ws.receive_json()
        assert msg["event"] == "error" and msg["data"]["code"] == "audio_too_long"
        # The buffer is dropped, so audio_end ends the utterance with no further event.
        ws.send_json({"type": "audio_end"})
        ws.send_json({"type": "bogus"})
        assert ws.receive_json()["data"]["code"] == "unknown_type"


def test_audio_with_the_default_transcriber_reports_browser_and_an_error(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_bytes(b"\x01\x02" * 1600)
        ws.send_json({"type": "audio_end"})
        used = ws.receive_json()
        err = ws.receive_json()
    assert used["event"] == "provider_used"
    assert used["data"]["stage"] == "stt" and used["data"]["provider"] == "browser"
    assert isinstance(used["data"]["latency_ms"], int)
    assert err["event"] == "error" and err["data"]["code"] == "empty_transcript"


def test_injected_transcriber_drives_a_voice_turn(client: TestClient):
    class Fake:
        provider_name = "fake_stt"

        async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str]:
            return "હા", "gu-IN"

    voice.set_transcriber(Fake())
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_bytes(b"\x01\x02" * 1600)
        ws.send_json({"type": "audio_end"})
        events = _until(ws, WsEventName.STATE_CHANGE)
    assert events[0]["data"]["provider"] == "fake_stt"
    final = next(e for e in events if e["event"] == "final_transcript")["data"]
    assert final["source"] == "voice"


def test_barge_in_drops_the_buffer(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_bytes(b"\x01\x02" * 1600)
        ws.send_json({"type": "barge_in"})
        ws.send_json({"type": "audio_end"})
        msg = ws.receive_json()
    assert msg["data"]["code"] == "no_audio"


def test_engine_failure_gives_a_safe_error_and_keeps_the_socket_open(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    sid = _session(client)

    def boom(*args: Any, **kwargs: Any):
        raise RuntimeError("secret key sk-123 aadhaar 123456789012")

    monkeypatch.setattr(voice.orchestrator, "run_turn", boom)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        events = _until(ws, WsEventName.ERROR)
        assert "sk-123" not in str(events) and "123456789012" not in str(events)
        monkeypatch.undo()
        ws.send_json({"type": "text", "text": "હા"})
        assert "state_change" in _names(_until(ws, WsEventName.STATE_CHANGE))


def test_disconnect_mid_turn_does_not_raise(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    sid = _session(client)
    gate = threading.Event()
    real = voice.orchestrator.run_turn

    def slow(*args: Any, **kwargs: Any):
        gate.wait(timeout=5)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice.orchestrator, "run_turn", slow)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        assert ws.receive_json()["event"] == "final_transcript"
    # The with-block closed the socket while the turn ran.
    gate.set()
    # The server still serves a new connection.
    with client.websocket_connect("/ws/voice") as ws2:
        ws2.send_json({"type": "text", "text": "હા"})
        assert ws2.receive_json()["data"]["code"] == "not_started"
