"""V-1 and V-2: the voice protocol of /ws/voice. Offline, no keys, no microphone.

A fake transcriber and a fake synthesizer stand in for the providers. What
these tests prove is the server's side of the protocol. No test here, or
anywhere, plays or records real audio.
"""

from __future__ import annotations

import asyncio
import base64
import io
import threading
import wave
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from app.agent.strings import t
from app.config import Settings
from app.forms.models import FieldType, WsEventName
from app.main import create_app
from app.providers.router import AllProvidersFailed, CallResult, ClientSideFallback
from app.ws import hints, voice
from app.ws.transcriber import RouterSynthesizer, RouterTranscriber, SpeechUnavailable, pcm16_to_wav

EVENT_NAMES = {e.value for e in WsEventName}
FRAME = b"\x01\x02" * 1600  # 0.1 s of PCM16
AUDIO = bytes(range(256)) * 1600  # 409 600 bytes: three chunks


class FakeStt:
    """Three values: the provider name comes with the result."""

    def __init__(self, text: str = "હા") -> None:
        self.text = text
        self.calls = 0

    def available(self, language_hint: str | None) -> bool:
        return True

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str, str]:
        self.calls += 1
        return self.text, "gu-IN", "fake_stt"


class NoStt(FakeStt):
    """The chain says a provider is there, and then every provider fails."""

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str, str]:
        raise SpeechUnavailable("stt")


class FakeTts:
    def __init__(self, audio: bytes = AUDIO, delay: float = 0.0) -> None:
        self.audio = audio
        self.delay = delay
        self.texts: list[str] = []

    def available(self, language: str | None) -> bool:
        return True

    async def synthesize(self, text: str, language: str) -> tuple[bytes, str, str]:
        self.texts.append(text)
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.audio, "audio/wav", "fake_tts"


class NoTts(FakeTts):
    def available(self, language: str | None) -> bool:
        return False

    async def synthesize(self, text: str, language: str) -> tuple[bytes, str, str]:
        raise SpeechUnavailable("tts")


@pytest.fixture
def client(mock_packs) -> Iterator[TestClient]:
    with TestClient(create_app(settings=Settings.from_env({}), packs_dir=mock_packs)) as c:
        yield c


@pytest.fixture(autouse=True)
def _seams(client: TestClient) -> Iterator[None]:
    """After the app started (its lifespan sets the router-backed seams): fakes only."""
    old_stt, old_tts = voice.get_transcriber(), voice.get_synthesizer()
    voice.set_transcriber(FakeStt())
    voice.set_synthesizer(FakeTts())
    yield
    voice.set_transcriber(old_stt)
    voice.set_synthesizer(old_tts)


def _session(client: TestClient) -> str:
    return client.post("/api/sessions").json()["session_id"]


def _start(ws: WebSocketTestSession, sid: str, **extra: Any) -> None:
    ws.send_json({"type": "start", "session_id": sid, "language_hint": "gu-IN", **extra})


def _voice_start(ws: WebSocketTestSession, sid: str) -> None:
    _start(ws, sid, tts=True, audio="pcm16_16k")


def _until(ws: WebSocketTestSession, stop: str, **where: Any) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    while True:
        msg = ws.receive_json()
        events.append(msg)
        if msg["event"] == stop and all(msg["data"].get(k) == v for k, v in where.items()):
            return events


def _names(events: list[dict[str, Any]]) -> list[str]:
    return [e["event"] for e in events]


def _one(events: list[dict[str, Any]], name: str) -> dict[str, Any]:
    return next(e for e in events if e["event"] == name)["data"]


def _speak(ws: WebSocketTestSession, turn_id: str) -> None:
    ws.send_bytes(FRAME)
    ws.send_json({"type": "audio_end", "turn_id": turn_id})


def _engine_turns(client: TestClient, sid: str) -> int:
    return client.app.state.engine.get(sid).turns


# --- a full voice turn ---------------------------------------------------------------


def test_a_full_voice_turn_audio_in_audio_out(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_bytes(FRAME)
        ws.send_bytes(FRAME)
        ws.send_json({"type": "audio_end", "turn_id": "t1"})
        events = _until(ws, "audio_chunk", last=True)
    names = _names(events)
    for earlier, later in [
        ("final_transcript", "agent_text"),
        ("agent_text", "state_change"),
        ("state_change", "audio_chunk"),
    ]:
        assert names.index(earlier) < names.index(later)
    assert events[0]["event"] == "provider_used"
    assert events[0]["data"]["stage"] == "stt" and events[0]["data"]["provider"] == "fake_stt"
    final = _one(events, "final_transcript")
    assert final["source"] == "voice" and final["text"] == "હા"
    chunks = [e["data"] for e in events if e["event"] == "audio_chunk"]
    assert [c["seq"] for c in chunks] == [0, 1, 2]
    assert [c["last"] for c in chunks] == [False, False, True]
    assert {c["mime"] for c in chunks} == {"audio/wav"}
    assert b"".join(base64.b64decode(c["data_b64"]) for c in chunks) == AUDIO
    tts = [e["data"] for e in events if e["event"] == "provider_used" and e["data"]["stage"] == "tts"]
    assert tts and tts[0]["provider"] == "fake_tts"
    # The synthesizer got the agent's words, nothing else.
    spoken = voice.get_synthesizer().texts  # type: ignore[union-attr]
    assert _one(events, "agent_text")["text"] in spoken


def test_every_event_of_a_turn_echoes_the_turn_id_and_has_a_known_name(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "turn-abc")
        events = _until(ws, "audio_chunk", last=True)
    assert len(events) >= 6
    for e in events:
        assert set(e) == {"event", "data"}
        assert e["event"] in EVENT_NAMES
        assert e["data"]["turn_id"] == "turn-abc"


def test_a_turn_without_an_id_still_gets_one_from_the_server(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        events = _until(ws, "state_change")
    ids = {e["data"]["turn_id"] for e in events}
    assert len(ids) == 1 and all(ids)
    # An old client asked for no voice: nothing follows the state change.
    assert "audio_chunk" not in _names(events) and "speak_in_browser" not in _names(events)


def test_a_bad_turn_id_is_refused(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "x" * 65})
        assert ws.receive_json()["data"]["code"] == "bad_message"
        ws.send_json({"type": "text", "text": "હા", "turn_id": 7})
        assert ws.receive_json()["data"]["code"] == "bad_message"


# --- chunks --------------------------------------------------------------------------


@pytest.mark.parametrize("size", [0, 1, 2, voice.CHUNK_BYTES - 1, voice.CHUNK_BYTES, voice.CHUNK_BYTES + 1, 500_000])
def test_chunks_are_capped_and_join_back(size: int):
    audio = bytes(i % 251 for i in range(size))
    parts = voice.chunk_audio(audio)
    assert all(0 < len(p) <= 192 * 1024 for p in parts)
    assert b"".join(base64.b64decode(p) for p in parts) == audio
    assert len(parts) == -(-size // voice.CHUNK_BYTES)


def test_no_chunk_on_the_wire_is_over_192_kb(client: TestClient):
    voice.set_synthesizer(FakeTts(audio=b"\x07" * 1_000_000))
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "big")
        events = _until(ws, "audio_chunk", last=True)
    chunks = [e["data"] for e in events if e["event"] == "audio_chunk"]
    assert len(chunks) == 7
    assert max(len(c["data_b64"]) for c in chunks) <= 192 * 1024
    assert [c["seq"] for c in chunks] == list(range(7))


# --- barge-in and half-duplex ----------------------------------------------------------


def test_barge_in_stops_the_voice_and_the_value_is_saved(client: TestClient):
    voice.set_synthesizer(FakeTts(delay=30))  # the voice is still being made when the customer interrupts
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        for turn_id, text in [("a", "હા"), ("b", "રમેશભાઈ પટેલ"), ("c", "હા")]:
            ws.send_json({"type": "text", "text": text, "turn_id": turn_id})
            _until(ws, "state_change", turn_id=turn_id)
        ws.send_json({"type": "barge_in"})
        ws.send_json({"type": "ping", "t": 1})
        # The voice was cancelled: the next thing on the wire is the pong, not audio.
        assert ws.receive_json()["event"] == "pong"
    assert client.get(f"/api/sessions/{sid}").json()["values"]["full_name"] == "RAMESHBHAI PATEL"


def test_barge_in_during_a_turn_never_cancels_the_turn(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    sid = _session(client)
    gate = threading.Event()
    real = voice.orchestrator.run_turn

    def slow(*args: Any, **kwargs: Any):
        gate.wait(timeout=5)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice.orchestrator, "run_turn", slow)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "a"})
        assert ws.receive_json()["event"] == "final_transcript"
        ws.send_json({"type": "barge_in"})  # arrives while the engine works
        gate.set()
        events = _until(ws, "state_change", turn_id="a")
    assert "agent_text" in _names(events)
    assert _engine_turns(client, sid) == 1
    assert client.get(f"/api/sessions/{sid}").json()["consent"] is True


def test_microphone_frames_are_dropped_while_the_agent_speaks(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        _until(ws, "audio_chunk", last=True)
        # The client is playing the reply. What the microphone hears now is the loudspeaker.
        _speak(ws, "t2")
        dropped = ws.receive_json()
        assert dropped["event"] == "error" and dropped["data"]["code"] == "no_audio"
        assert dropped["data"]["turn_id"] == "t2"
        ws.send_json({"type": "playback_done", "turn_id": "t1"})
        _speak(ws, "t3")
        events = _until(ws, "state_change", turn_id="t3")
    assert "final_transcript" in _names(events)


def test_barge_in_opens_the_microphone_again(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        _until(ws, "audio_chunk", last=True)
        ws.send_json({"type": "barge_in"})
        _speak(ws, "t2")
        events = _until(ws, "state_change", turn_id="t2")
    assert "final_transcript" in _names(events)


def test_a_playback_done_for_another_turn_keeps_the_microphone_closed(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        _until(ws, "audio_chunk", last=True)
        ws.send_json({"type": "playback_done", "turn_id": "an-older-turn"})
        _speak(ws, "t2")
        assert ws.receive_json()["data"]["code"] == "no_audio"


# --- no server speech ----------------------------------------------------------------


@pytest.mark.parametrize("synthesizer", [None, NoTts()])
def test_no_server_voice_means_the_browser_speaks(client: TestClient, synthesizer: Any):
    voice.set_synthesizer(synthesizer)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        events = _until(ws, "speak_in_browser")
    said = events[-1]["data"]
    assert said["turn_id"] == "t1" and said["language"] == "gu-IN"
    assert said["text"] == _one(events, "agent_text")["text"]
    assert "audio_chunk" not in _names(events)


def test_a_reply_too_long_for_the_voice_is_spoken_by_the_browser(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(voice, "MAX_TTS_CHARS", 5)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        events = _until(ws, "speak_in_browser")
    assert "audio_chunk" not in _names(events)


def test_no_transcriber_is_said_at_start(client: TestClient):
    voice.set_transcriber(voice.BrowserTranscriber())
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        msg = ws.receive_json()
        assert msg["event"] == "error" and msg["data"]["code"] == "use_browser_stt"
        # And again for audio that was sent anyway.
        _speak(ws, "t1")
        events = _until(ws, "error")
    assert events[0]["data"]["provider"] == "browser"
    assert events[-1]["data"]["code"] == "use_browser_stt" and events[-1]["data"]["turn_id"] == "t1"


def test_every_provider_failing_gives_use_browser_stt(client: TestClient):
    voice.set_transcriber(NoStt())
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        events = _until(ws, "error")
    assert events[-1]["data"]["code"] == "use_browser_stt"
    assert _engine_turns(client, sid) == 0


def test_an_old_client_without_the_audio_field_keeps_empty_transcript(client: TestClient):
    voice.set_transcriber(NoStt())
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_bytes(FRAME)
        ws.send_json({"type": "audio_end"})
        events = _until(ws, "error")
    assert events[-1]["data"]["code"] == "empty_transcript"


# --- the same turn twice -----------------------------------------------------------------


def test_rest_the_same_turn_id_twice_is_one_turn(client: TestClient):
    sid = _session(client)
    body = {"text": "હા", "turn_id": "once"}
    first = client.post(f"/api/sessions/{sid}/turn", json=body)
    second = client.post(f"/api/sessions/{sid}/turn", json=body)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert _engine_turns(client, sid) == 1
    # Another id is another turn, and so is a turn with no id.
    client.post(f"/api/sessions/{sid}/turn", json={"text": "રમેશભાઈ પટેલ", "turn_id": "twice"})
    client.post(f"/api/sessions/{sid}/turn", json={"text": "હા"})
    client.post(f"/api/sessions/{sid}/turn", json={"text": "હા"})
    assert _engine_turns(client, sid) == 4


def test_rest_a_turn_id_over_64_characters_is_refused(client: TestClient):
    sid = _session(client)
    res = client.post(f"/api/sessions/{sid}/turn", json={"text": "હા", "turn_id": "x" * 65})
    assert res.status_code == 422


def test_socket_the_same_turn_id_twice_is_one_turn(client: TestClient):
    sid = _session(client)
    stt = voice.get_transcriber()
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        _speak(ws, "t1")
        first = _until(ws, "audio_chunk", last=True)
        ws.send_json({"type": "playback_done", "turn_id": "t1"})
        _speak(ws, "t1")
        second = _until(ws, "audio_chunk", last=True)
    assert _one(second, "agent_text")["text"] == _one(first, "agent_text")["text"]
    assert _one(second, "agent_text")["replayed"] is True
    assert "replayed" not in _one(first, "agent_text")
    assert _one(second, "state_change") == _one(first, "state_change")
    assert "final_transcript" not in _names(second)
    assert stt.calls == 1  # type: ignore[attr-defined]
    assert _engine_turns(client, sid) == 1


def test_a_client_that_reconnects_and_resends_does_not_answer_twice(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    sid = _session(client)
    gate = threading.Event()
    real = voice.orchestrator.run_turn

    def slow(*args: Any, **kwargs: Any):
        gate.wait(timeout=5)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice.orchestrator, "run_turn", slow)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "in-flight"})
        assert ws.receive_json()["event"] == "final_transcript"
    # The socket closed while the engine worked. The turn still finishes and is saved.
    gate.set()
    with client.websocket_connect("/ws/voice") as ws2:
        _start(ws2, sid)
        ws2.send_json({"type": "text", "text": "હા", "turn_id": "in-flight"})
        events = _until(ws2, "state_change", turn_id="in-flight")
    assert "agent_text" in _names(events)
    assert _engine_turns(client, sid) == 1
    assert client.get(f"/api/sessions/{sid}").json()["consent"] is True


def test_rest_and_socket_share_the_turn_id(client: TestClient):
    sid = _session(client)
    rest = client.post(f"/api/sessions/{sid}/turn", json={"text": "હા", "turn_id": "shared"}).json()
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "shared"})
        events = _until(ws, "state_change")
    assert _one(events, "agent_text")["text"] == rest["agent_text"]
    assert _engine_turns(client, sid) == 1


# --- ping, limits, origin ----------------------------------------------------------------


def test_ping_pong(client: TestClient):
    with client.websocket_connect("/ws/voice") as ws:
        ws.send_json({"type": "ping", "t": 1234.5})
        msg = ws.receive_json()
        assert msg == {"event": "pong", "data": {"t": 1234.5}}
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"event": "pong", "data": {}}


def test_more_than_thirty_seconds_of_audio_is_refused(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        for _ in range(16):  # 32 seconds
            ws.send_bytes(b"\x00" * 64_000)
        msg = ws.receive_json()
        assert msg["event"] == "error" and msg["data"]["code"] == "audio_too_long"
        ws.send_json({"type": "audio_end", "turn_id": "long"})
        # The next utterance is a fresh buffer.
        _speak(ws, "next")
        events = _until(ws, "state_change", turn_id="next")
    assert "final_transcript" in _names(events)
    assert voice.get_transcriber().calls == 1  # type: ignore[attr-defined]


def test_one_frame_over_the_limit_is_refused(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_bytes(b"\x00" * (voice.MAX_AUDIO_BYTES + 2))
        assert ws.receive_json()["data"]["code"] == "audio_too_long"


def test_a_very_long_json_message_is_refused(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "x" * (voice.MAX_TEXT_FRAME_CHARS + 1)})
        assert ws.receive_json()["data"]["code"] == "bad_message"


def test_too_many_turns_in_a_minute_are_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(voice, "MAX_TURNS_PER_MINUTE", 2)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        for _ in range(2):
            ws.send_json({"type": "text", "text": "હા"})
            _until(ws, "state_change")
        ws.send_json({"type": "text", "text": "હા"})
        assert ws.receive_json()["data"]["code"] == "rate_limited"


def test_an_unknown_audio_format_is_refused(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid, audio="opus")
        assert ws.receive_json()["data"]["code"] == "bad_message"


def test_a_foreign_origin_is_still_refused(client: TestClient):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/voice", headers={"origin": "https://evil.example.com"}):
            pass


# --- V-2: the hint, the filler, the check-in -----------------------------------------------


def test_agent_text_says_what_kind_of_answer_comes_next(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})  # consent: the name is asked
        asked = _one(_until(ws, "state_change"), "agent_text")
        ws.send_json({"type": "text", "text": "રમેશભાઈ પટેલ"})  # read back: yes or no
        read_back = _one(_until(ws, "state_change"), "agent_text")
    assert asked["current_field"] == "full_name" and asked["expect"] == "name"
    assert read_back["needs_confirm"] is True and read_back["expect"] == "yes_no"


@pytest.mark.parametrize(
    ("field_type", "field_id", "needs_confirm", "expected"),
    [
        (FieldType.MOBILE_IN, "mobile", False, "digits"),
        (FieldType.AADHAAR, "aadhaar_no", False, "digits"),
        (FieldType.PINCODE, "address_pincode", False, "digits"),
        (FieldType.INR_AMOUNT, "amount", False, "digits"),
        (FieldType.NAME, "full_name", False, "name"),
        (FieldType.TEXT, "address_line_1", False, "address"),
        (FieldType.TEXT, "perm_line_2", False, "address"),
        (FieldType.TEXT, "landline", False, "free"),
        (FieldType.TEXT, "occupation", False, "free"),
        (FieldType.BOOL, "sms_alert", False, "yes_no"),
        (FieldType.MOBILE_IN, "mobile", True, "yes_no"),
        (FieldType.DATE, "dob", False, "free"),
        (FieldType.PAN, "pan", False, "free"),
        (None, None, False, "free"),
    ],
)
def test_expect_kind(field_type: FieldType | None, field_id: str | None, needs_confirm: bool, expected: str):
    assert hints.expect_kind(field_type, field_id, needs_confirm) == expected
    assert expected in hints.EXPECT_KINDS


def _slow_turns(monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    real = voice.orchestrator.run_turn

    def slow(*args: Any, **kwargs: Any):
        threading.Event().wait(seconds)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice.orchestrator, "run_turn", slow)


def test_a_slow_turn_gets_one_moment_once_from_the_cache(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(voice, "FILLER_AFTER_S", 0.05)
    _slow_turns(monkeypatch, 0.6)
    tts = FakeTts(audio=b"\x05" * 1000)
    voice.set_synthesizer(tts)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)  # the line is synthesised now, before it is needed
        ws.send_json({"type": "text", "text": "હા", "turn_id": "slow"})
        events = _until(ws, "audio_chunk", last=True, filler=None)
    names = _names(events)
    fillers = [e["data"] for e in events if e["event"] == "audio_chunk" and e["data"].get("filler")]
    assert len(fillers) == 1 and fillers[0]["last"] is True and fillers[0]["turn_id"] == "slow"
    filler_at = next(i for i, e in enumerate(events) if e["data"].get("filler"))
    assert filler_at < names.index("agent_text")
    assert tts.texts.count(t("one_moment", "gu-IN")) == 1


def test_a_fast_turn_gets_no_filler(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "fast"})
        events = _until(ws, "audio_chunk", last=True)
    assert not [e for e in events if e["data"].get("filler")]


def test_a_slow_turn_without_server_voice_asks_the_browser_to_say_one_moment(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(voice, "FILLER_AFTER_S", 0.05)
    _slow_turns(monkeypatch, 0.6)
    voice.set_synthesizer(None)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_json({"type": "text", "text": "હા", "turn_id": "slow"})
        events = _until(ws, "speak_in_browser", filler=None)
    fillers = [e["data"] for e in events if e["event"] == "speak_in_browser" and e["data"].get("filler")]
    assert len(fillers) == 1 and fillers[0]["text"] == t("one_moment", "gu-IN")


def test_an_old_client_never_gets_a_filler(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(voice, "FILLER_AFTER_S", 0.05)
    _slow_turns(monkeypatch, 0.4)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _start(ws, sid)
        ws.send_json({"type": "text", "text": "હા"})
        events = _until(ws, "state_change")
    assert set(_names(events)) <= {"final_transcript", "provider_used", "agent_text", "form_update", "state_change"}


def test_the_check_in_line_is_spoken_and_the_session_is_untouched(client: TestClient):
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_json({"type": "say", "key": "still_there", "turn_id": "check"})
        events = _until(ws, "audio_chunk", last=True)
        assert all(e["data"]["turn_id"] == "check" for e in events)
        # A line the server does not own is refused: the socket is not a speech service.
        ws.send_json({"type": "playback_done", "turn_id": "check"})
        ws.send_json({"type": "say", "key": "anything else"})
        assert ws.receive_json()["data"]["code"] == "bad_message"
    assert voice.get_synthesizer().texts[-1] == t("still_there", "gu-IN")  # type: ignore[union-attr]
    assert _engine_turns(client, sid) == 0
    assert client.get(f"/api/sessions/{sid}").status_code == 200


def test_the_check_in_line_without_server_voice(client: TestClient):
    voice.set_synthesizer(None)
    sid = _session(client)
    with client.websocket_connect("/ws/voice") as ws:
        _voice_start(ws, sid)
        ws.send_json({"type": "say", "key": "still_there", "turn_id": "check"})
        msg = ws.receive_json()
    assert msg["event"] == "speak_in_browser"
    assert msg["data"] == {"text": t("still_there", "gu-IN"), "language": "gu-IN", "turn_id": "check"}


@pytest.mark.parametrize("key", ["one_moment", "still_there"])
@pytest.mark.parametrize("language", ["gu-IN", "hi-IN", "en-IN"])
def test_the_new_lines_exist_in_three_languages(key: str, language: str):
    from app.agent.strings import S

    assert S[key][language[:2]].strip()


# --- the router-backed seams ---------------------------------------------------------------


class _Providers:
    """The part of the provider router the seams use."""

    def __init__(self, value: Any = None, error: Exception | None = None) -> None:
        self.value, self.error = value, error
        self.seen: list[tuple[str, str, Any]] = []

    async def acall(self, capability: str, language: str, fn: Any) -> CallResult[Any]:
        if self.error is not None:
            raise self.error

        class _Provider:
            def transcribe(_, audio: bytes, lang: str):  # noqa: N805
                self.seen.append(("stt", lang, audio))
                return self.value

            def synthesize(_, text: str, lang: str):  # noqa: N805
                self.seen.append(("tts", lang, text))
                return self.value

        return CallResult(fn(_Provider()), "sarvam", 12)


def test_pcm_becomes_a_16k_mono_wav():
    wav = pcm16_to_wav(FRAME + b"\x09")  # an odd byte at the end is dropped
    with wave.open(io.BytesIO(wav), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 16_000)
        assert w.readframes(w.getnframes()) == FRAME


def test_router_transcriber_returns_the_provider_with_the_result():
    providers = _Providers(value=("નમસ્તે", "gu-IN", 0))
    heard = asyncio.run(RouterTranscriber(providers).transcribe(FRAME, "gu-IN"))
    assert heard == ("નમસ્તે", "gu-IN", "sarvam")
    capability, language, audio = providers.seen[0]
    assert (capability, language) == ("stt", "gu-IN") and audio[:4] == b"RIFF"
    assert not hasattr(RouterTranscriber(providers), "provider_name")


@pytest.mark.parametrize("error", [ClientSideFallback("stt", "gu-IN", []), AllProvidersFailed("stt", "gu-IN", [])])
def test_router_seams_say_unavailable_when_no_provider_serves(error: Exception):
    with pytest.raises(SpeechUnavailable):
        asyncio.run(RouterTranscriber(_Providers(error=error)).transcribe(FRAME, "gu-IN"))
    with pytest.raises(SpeechUnavailable):
        asyncio.run(RouterSynthesizer(_Providers(error=error)).synthesize("hello", "en-IN"))


def test_router_synthesizer_returns_audio_mime_and_provider():
    providers = _Providers(value=(b"abc", "audio/wav", 0))
    assert asyncio.run(RouterSynthesizer(providers).synthesize("hello", "en-IN")) == (b"abc", "audio/wav", "sarvam")


def test_with_no_key_the_app_wires_seams_that_send_the_client_to_the_browser(mock_packs):
    """The real wiring of main.py, keyless: the socket says use_browser_stt and speak_in_browser."""
    with TestClient(create_app(settings=Settings.from_env({}), packs_dir=mock_packs)) as c:
        assert isinstance(voice.get_transcriber(), RouterTranscriber)
        assert isinstance(voice.get_synthesizer(), RouterSynthesizer)
        sid = c.post("/api/sessions").json()["session_id"]
        with c.websocket_connect("/ws/voice") as ws:
            _voice_start(ws, sid)
            assert ws.receive_json()["data"]["code"] == "use_browser_stt"
            ws.send_json({"type": "text", "text": "હા", "source": "voice", "turn_id": "typed"})
            events = _until(ws, "speak_in_browser")
    assert _one(events, "final_transcript")["source"] == "voice"
