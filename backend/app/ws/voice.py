"""WebSocket server for /ws/voice. Task A5.5.

One socket carries one conversation. The browser sends typed text or
16 kHz PCM16 mono audio. The server runs one agent turn at a time and
streams ``WsEvent`` objects back. Event names come from ``WsEventName``.

The module calls ``orchestrator.run_turn``. It does not know the state machine.
The module never logs user text, an Aadhaar number or a PAN.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any, Protocol, runtime_checkable

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.agent import orchestrator
from app.forms.models import Language, TurnRequest, TurnResponse, WsEvent, WsEventName

log = logging.getLogger("app.ws.voice")

router = APIRouter(tags=["voice"])

SAMPLE_RATE = 16_000
BYTES_PER_SAMPLE = 2
MAX_AUDIO_SECONDS = 30
# The audio buffer limit in bytes: 30 s of 16 kHz PCM16 mono.
MAX_AUDIO_BYTES = MAX_AUDIO_SECONDS * SAMPLE_RATE * BYTES_PER_SAMPLE


# ---------------------------------------------------------------------------
# Speech-to-text seam
# ---------------------------------------------------------------------------


@runtime_checkable
class TranscriberProtocol(Protocol):
    """The speech-to-text seam. This module does not call a provider itself.

    Return ``(text, detected_language)``. An empty text means "no transcript".
    An implementation may set a ``provider_name`` string. The server reports
    it in the ``provider_used`` event.
    """

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str]: ...


class BrowserTranscriber:
    """The default. The browser already did the speech-to-text.

    It returns an empty transcript. The browser sends the words as a
    ``text`` message instead.
    """

    provider_name = "browser"

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, str]:
        return "", language_hint or ""


# INJECTION POINT (Lane 4 provider router).
# Call ``set_transcriber(router_backed_object)`` at startup to replace the default.
# The object needs ``async def transcribe(pcm16, language_hint) -> (text, language)``.
# Set an optional ``provider_name`` attribute for the ``provider_used`` event.
_transcriber: TranscriberProtocol = BrowserTranscriber()


def set_transcriber(transcriber: TranscriberProtocol) -> None:
    """Replace the transcriber for all new turns."""
    global _transcriber
    _transcriber = transcriber


def get_transcriber() -> TranscriberProtocol:
    return _transcriber


# ---------------------------------------------------------------------------
# One connection
# ---------------------------------------------------------------------------


class _Connection:
    """The state of one WebSocket. One turn runs at a time."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.session_id: str | None = None
        self.language_hint: str | None = None
        self.language: str | None = None
        self.audio = bytearray()
        self.overflowed = False
        self.turn_task: asyncio.Task[None] | None = None
        self.closed = False

    # -- sending ------------------------------------------------------------

    async def send(self, name: WsEventName, data: dict[str, Any] | None = None) -> None:
        """Send one event. A closed socket is not an error."""
        if self.closed:
            return
        event = WsEvent(event=name, data=data or {})
        try:
            await self.ws.send_json(event.model_dump(mode="json"))
        except (WebSocketDisconnect, RuntimeError):
            self.closed = True

    async def error(self, code: str, message: str) -> None:
        await self.send(WsEventName.ERROR, {"code": code, "message": message})

    async def provider_used(self, stage: str, provider: str, started: float) -> None:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await self.send(
            WsEventName.PROVIDER_USED,
            {"stage": stage, "provider": provider, "latency_ms": latency_ms},
        )

    # -- state --------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self.turn_task is not None and not self.turn_task.done()

    def reset_audio(self) -> None:
        self.audio.clear()
        self.overflowed = False

    # -- client messages ----------------------------------------------------

    async def on_text_frame(self, raw: str) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            await self.error("bad_message", "The message is not valid JSON.")
            return
        if not isinstance(msg, dict) or not isinstance(msg.get("type"), str):
            await self.error("bad_message", "The message needs a type.")
            return
        kind = msg["type"]
        if kind == "start":
            await self.on_start(msg)
        elif kind == "text":
            await self.on_text(msg)
        elif kind == "audio_end":
            await self.on_audio_end()
        elif kind == "barge_in":
            self.reset_audio()
        else:
            await self.error("unknown_type", "The message type is not known.")

    async def on_start(self, msg: dict[str, Any]) -> None:
        if self.busy:
            await self.error("turn_in_progress", "A turn is already running.")
            return
        session_id = msg.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            await self.error("bad_message", "The start message needs a session_id.")
            return
        hint = msg.get("language_hint")
        if hint is not None:
            try:
                hint = Language(hint).value
            except ValueError:
                await self.error("bad_language", "The language is not supported.")
                return
        try:
            orchestrator.get_engine().get(session_id)
        except orchestrator.SessionNotFound:
            await self.error("not_found", "No session has this id.")
            return
        except Exception:  # noqa: BLE001 - the client gets a safe message only
            log.exception("Session lookup failed.")
            await self.error("internal_error", "Something went wrong on the server.")
            return
        self.session_id = session_id
        self.language_hint = hint
        self.language = None
        self.reset_audio()

    async def on_text(self, msg: dict[str, Any]) -> None:
        if not await self._can_start_turn():
            return
        source = "voice" if msg.get("source") == "voice" else "typed"
        text = msg.get("text")
        self.turn_task = asyncio.create_task(self._guarded(self._typed_turn(text, source)))

    async def on_audio_end(self) -> None:
        if not await self._can_start_turn():
            return
        if self.overflowed:
            # The overflow error went out already. Drop the rest of the utterance.
            self.reset_audio()
            return
        pcm16 = bytes(self.audio)
        self.reset_audio()
        if not pcm16:
            await self.error("no_audio", "No audio was received.")
            return
        self.turn_task = asyncio.create_task(self._guarded(self._audio_turn(pcm16)))

    async def on_audio_frame(self, data: bytes) -> None:
        if self.busy or self.session_id is None or self.overflowed:
            return  # Drop the frame. A busy turn owns the connection.
        if len(self.audio) + len(data) > MAX_AUDIO_BYTES:
            self.audio.clear()
            self.overflowed = True
            await self.error(
                "audio_too_long", f"The audio is longer than {MAX_AUDIO_SECONDS} seconds."
            )
            return
        self.audio.extend(data)

    async def _can_start_turn(self) -> bool:
        if self.session_id is None:
            await self.error("not_started", "Send a start message first.")
            return False
        if self.busy:
            await self.error("turn_in_progress", "A turn is already running.")
            return False
        return True

    # -- turns --------------------------------------------------------------

    async def _guarded(self, coro: Any) -> None:
        """Run a turn. Send a safe error on any failure. Never raise."""
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except orchestrator.SessionNotFound:
            await self.error("not_found", "No session has this id.")
        except Exception:  # noqa: BLE001 - never leak the detail
            log.exception("Voice turn failed.")  # The log has a trace but no user text.
            await self.error("internal_error", "Something went wrong on the server.")

    async def _typed_turn(self, text: Any, source: str) -> None:
        await self._run_agent(text, source, transcript_language=None)

    async def _audio_turn(self, pcm16: bytes) -> None:
        transcriber = get_transcriber()
        name = str(getattr(transcriber, "provider_name", "unknown"))
        started = time.perf_counter()
        text, detected = await transcriber.transcribe(pcm16, self.language_hint)
        await self.provider_used("stt", name, started)
        if not text or not text.strip():
            await self.error("empty_transcript", "No speech was recognised.")
            return
        await self._run_agent(text, "voice", transcript_language=detected or None)

    async def _run_agent(self, text: Any, source: str, transcript_language: str | None) -> None:
        assert self.session_id is not None
        try:
            request = TurnRequest(text=text, language_hint=self.language_hint, source=source)  # type: ignore[arg-type]
        except ValidationError:
            # Do not echo the input. It can hold an Aadhaar or a PAN.
            await self.error("validation_error", "The text must have 1 to 2000 characters.")
            return
        await self.send(
            WsEventName.FINAL_TRANSCRIPT,
            {
                "text": request.text,
                "language": transcript_language or self.language_hint,
                "source": request.source,
            },
        )
        started = time.perf_counter()
        # run_turn is synchronous. A thread keeps the event loop free.
        result: TurnResponse = await asyncio.to_thread(
            orchestrator.run_turn,
            self.session_id,
            request.text,
            request.language_hint.value if request.language_hint else None,
            request.source,
        )
        await self.provider_used("agent", "orchestrator", started)
        await self._emit_result(result)

    async def _emit_result(self, result: TurnResponse) -> None:
        language = result.language.value
        if self.language is not None and self.language != language:
            await self.send(WsEventName.LANGUAGE_CHANGE, {"language": language})
        self.language = language
        if result.error is not None:
            await self.error(result.error.code, result.error.message)
        await self.send(
            WsEventName.AGENT_TEXT,
            {
                "text": result.agent_text,
                "language": language,
                "current_field": result.current_field,
                "needs_confirm": result.needs_confirm,
            },
        )
        for update in result.form_updates:
            await self.send(WsEventName.FORM_UPDATE, update.model_dump(mode="json"))
        await self.send(
            WsEventName.STATE_CHANGE,
            {
                "state": result.state.value,
                "language": language,
                "current_field": result.current_field,
                "needs_confirm": result.needs_confirm,
                "progress": result.progress.model_dump(mode="json"),
            },
        )

    # -- shutdown -----------------------------------------------------------

    async def shutdown(self) -> None:
        """Cancel the turn task and wait for it. Swallow its errors."""
        self.closed = True
        task = self.turn_task
        if task is not None and not task.done():
            task.cancel()
        if task is not None:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task


@router.websocket("/ws/voice")
async def voice(ws: WebSocket) -> None:
    """One conversation. See the module docstring for the protocol."""
    await ws.accept()
    conn = _Connection(ws)
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            try:
                if message.get("bytes") is not None:
                    await conn.on_audio_frame(message["bytes"])
                elif message.get("text") is not None:
                    await conn.on_text_frame(message["text"])
            except Exception:  # noqa: BLE001 - keep the socket open, hide the detail
                log.exception("Voice message handler failed.")
                await conn.error("internal_error", "Something went wrong on the server.")
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await conn.shutdown()
