"""WebSocket server for /ws/voice..

One socket carries one conversation. The browser sends typed text or
16 kHz PCM16 mono audio. The server runs one agent turn at a time and
streams ``WsEvent`` objects back. Event names come from ``WsEventName``.

The module calls ``orchestrator.run_turn``. It does not know the state machine.
The module never logs user text, an Aadhaar number or a PAN.

Protocol (V-1). Every field added since the first version is optional, so an
old client keeps working unchanged.

Client, JSON text frames ``{"type": ...}``:

* ``start{session_id, language_hint?, tts?, audio?}``  ``tts: true`` asks for the
  agent's voice on this socket. ``audio: "pcm16_16k"`` says the client streams
  its microphone and expects the server to transcribe it.
* binary frames: PCM16, 16 kHz, mono. At most 30 seconds for one turn.
* ``audio_end{turn_id?}``  the customer stopped speaking: transcribe, then run a turn.
* ``text{text, source?, turn_id?}``  a typed (or browser-transcribed) answer.
* ``barge_in``  the customer interrupts: the agent's voice stops. The turn does not.
* ``playback_done{turn_id?}``  the client finished playing the agent's voice.
* ``say{key: "still_there", turn_id?}``  speak a fixed line (the silence check-in).
* ``ping{t?}``

Server, ``{"event": ..., "data": {...}}``. Every event of a turn has ``turn_id``
in its data (the client's id, or one the server made up):

* ``provider_used{stage, provider, latency_ms}``, ``final_transcript{text, language, source}``,
  ``language_change{language}``, ``agent_text{text, language, current_field, needs_confirm,
  expect, replayed?}``, ``form_update{...}``, ``state_change{...}``, ``error{code, message}``
* ``audio_chunk{seq, mime, data_b64, last, filler?}``  the agent's voice, in order.
* ``speak_in_browser{text, language, filler?}``  no server voice: the browser speaks.
* ``pong{t?}``

Half-duplex (decision D8): while the agent's voice plays, microphone frames are
dropped, until ``playback_done`` or ``barge_in``.

The same ``turn_id`` twice is the same turn: the stored reply comes back
(``replayed: true``) and nothing is answered a second time.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import time
import uuid
from collections import deque
from typing import Any, Protocol, runtime_checkable

from fastapi import APIRouter, WebSocket
from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect

from app.agent import orchestrator
from app.agent.strings import t
from app.api.limits import refuse_foreign_origin
from app.forms.models import Language, TurnRequest, TurnResponse, WsEvent, WsEventName
from app.language.place_speech import for_speech
from app.ws.hints import FREE, YES_NO, expect_kind
from app.ws.transcriber import SpeechUnavailable

log = logging.getLogger("app.ws.voice")

router = APIRouter(tags=["voice"])

SAMPLE_RATE = 16_000
BYTES_PER_SAMPLE = 2
MAX_AUDIO_SECONDS = 30
# The audio buffer limit in bytes: 30 s of 16 kHz PCM16 mono.
MAX_AUDIO_BYTES = MAX_AUDIO_SECONDS * SAMPLE_RATE * BYTES_PER_SAMPLE
# One JSON message. The longest answer is 2000 characters.
MAX_TEXT_FRAME_CHARS = 16_000
# One answer is one turn. 40 a minute is far above a real conversation (same as REST speech).
MAX_TURNS_PER_MINUTE = 40
MAX_TURN_ID_CHARS = 64
# One audio_chunk carries at most this much base64 text.
MAX_CHUNK_B64 = 192 * 1024
# A multiple of 3 bytes, so every chunk is complete base64 by itself.
CHUNK_BYTES = MAX_CHUNK_B64 // 4 * 3
# The same limit as POST /api/speech/tts. A longer reply is spoken by the browser.
MAX_TTS_CHARS = 1500
# A turn slower than this gets a short "one moment", once.
FILLER_AFTER_S = 1.5
# The client says when playback ended. If it never does, the microphone opens again after this.
PLAYBACK_TIMEOUT_S = 60.0
# Lines the client may ask for by key. Never free text: the socket is not a speech service.
SAY_KEYS = ("still_there",)
FILLER_KEY = "one_moment"


# ---------------------------------------------------------------------------
# Speech-to-text seam
# ---------------------------------------------------------------------------


@runtime_checkable
class TranscriberProtocol(Protocol):
    """The speech-to-text seam. This module does not call a provider itself.

    Return ``(text, detected_language)`` or ``(text, detected_language, provider)``.
    An empty text means "no transcript". With two values, an optional
    ``provider_name`` attribute names the provider for the ``provider_used``
    event. Raise ``SpeechUnavailable`` when no server provider can listen.
    """

    async def transcribe(self, pcm16: bytes, language_hint: str | None) -> tuple[str, ...]: ...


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
# app.main does it with ``app.ws.transcriber.RouterTranscriber``.
_transcriber: TranscriberProtocol = BrowserTranscriber()


def set_transcriber(transcriber: TranscriberProtocol) -> None:
    """Replace the transcriber for all new turns."""
    global _transcriber
    _transcriber = transcriber


def get_transcriber() -> TranscriberProtocol:
    return _transcriber


def _stt_available(language_hint: str | None) -> bool:
    """Can the server transcribe audio now? Read from configuration, no network call."""
    transcriber = get_transcriber()
    if isinstance(transcriber, BrowserTranscriber):
        return False
    check = getattr(transcriber, "available", None)
    return bool(check(language_hint)) if callable(check) else True


# ---------------------------------------------------------------------------
# Text-to-speech seam
# ---------------------------------------------------------------------------


@runtime_checkable
class SynthesizerProtocol(Protocol):
    """The text-to-speech seam: ``(audio, mime, provider)``.

    Raise ``SpeechUnavailable`` when no server provider can speak. An optional
    ``available(language)`` says so without a call.
    """

    async def synthesize(self, text: str, language: str) -> tuple[bytes, str, str]: ...


# None: the server has no voice, and the browser speaks every reply.
_synthesizer: SynthesizerProtocol | None = None
# The fixed lines ("one moment"), synthesised once for each language. Memory only.
_canned: dict[tuple[str, str], tuple[bytes, str]] = {}


def set_synthesizer(synthesizer: SynthesizerProtocol | None) -> None:
    """Replace the synthesizer. The cached fixed lines belonged to the old one."""
    global _synthesizer
    _synthesizer = synthesizer
    _canned.clear()


def get_synthesizer() -> SynthesizerProtocol | None:
    return _synthesizer


def _tts_available(language: str) -> bool:
    synthesizer = get_synthesizer()
    if synthesizer is None:
        return False
    check = getattr(synthesizer, "available", None)
    return bool(check(language)) if callable(check) else True


async def _canned_audio(key: str, language: str) -> tuple[bytes, str] | None:
    """The audio of a fixed line, from the cache or synthesised now. None: no server voice."""
    cached = _canned.get((key, language))
    if cached is not None:
        return cached
    synthesizer = get_synthesizer()
    if synthesizer is None:
        return None
    try:
        audio, mime, _ = await synthesizer.synthesize(t(key, language), language)
    except SpeechUnavailable:
        return None
    if not audio:
        return None
    _canned[(key, language)] = (audio, mime)
    return audio, mime


def chunk_audio(audio: bytes) -> list[str]:
    """Split audio into base64 pieces of at most ``MAX_CHUNK_B64`` characters each.

    Each piece is valid base64 by itself. Decoded and joined in order, the
    pieces are the audio again.
    """
    return [
        base64.b64encode(audio[at : at + CHUNK_BYTES]).decode("ascii")
        for at in range(0, len(audio), CHUNK_BYTES)
    ]


def _expect_for(session_id: str, result: TurnResponse) -> str:
    """The kind of answer the next question waits for (app/ws/hints.py). Never raises."""
    if result.needs_confirm:
        return YES_NO
    if not result.current_field:
        return FREE
    try:
        engine = orchestrator.get_engine()
        session = engine.get(session_id)
        pack = engine.packs.get(session.form_id) if session.form_id else None
        field = pack.fieldmap.get(result.current_field) if pack is not None else None
        return expect_kind(field.type if field is not None else None, result.current_field, False)
    except Exception:  # noqa: BLE001 - a hint must never cost the customer the reply
        return FREE


# ---------------------------------------------------------------------------
# One connection
# ---------------------------------------------------------------------------


class _Filler:
    """The "one moment" timer of one turn. Stopped when the reply is ready."""

    def __init__(self) -> None:
        self.task: asyncio.Task[None] | None = None
        self.sending = False


class _Connection:
    """The state of one WebSocket. One turn runs at a time."""

    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.session_id: str | None = None
        self.language_hint: str | None = None
        self.language: str | None = None
        # The language to speak fixed lines in, before the first reply names one.
        self.session_language: str = Language.GU.value
        self.audio = bytearray()
        self.overflowed = False
        self.turn_task: asyncio.Task[None] | None = None
        self.closed = False
        # V-1: the client asked for the agent's voice; the client streams its microphone.
        self.tts = False
        self.pcm_client = False
        self.tts_task: asyncio.Task[None] | None = None
        # The turn whose voice the client is playing now, and when that is given up.
        self.speaking_turn: str | None = None
        self.speaking_until = 0.0
        self.filler = _Filler()
        self.background: set[asyncio.Task[Any]] = set()
        self.turn_times: deque[float] = deque()
        # A turn task, the voice task and the receive loop all send.
        self.send_lock = asyncio.Lock()

    # -- sending ------------------------------------------------------------

    async def send(
        self, name: WsEventName, data: dict[str, Any] | None = None, turn_id: str | None = None
    ) -> None:
        """Send one event. A closed socket is not an error."""
        if self.closed:
            return
        payload = dict(data or {})
        if turn_id is not None:
            payload["turn_id"] = turn_id
        event = WsEvent(event=name, data=payload)
        try:
            async with self.send_lock:
                await self.ws.send_json(event.model_dump(mode="json"))
        except (WebSocketDisconnect, RuntimeError):
            self.closed = True

    async def error(self, code: str, message: str, turn_id: str | None = None) -> None:
        await self.send(WsEventName.ERROR, {"code": code, "message": message}, turn_id)

    async def provider_used(
        self, stage: str, provider: str, started: float, turn_id: str | None = None
    ) -> None:
        latency_ms = int((time.perf_counter() - started) * 1000)
        await self.send(
            WsEventName.PROVIDER_USED,
            {"stage": stage, "provider": provider, "latency_ms": latency_ms},
            turn_id,
        )

    # -- state --------------------------------------------------------------

    @property
    def busy(self) -> bool:
        return self.turn_task is not None and not self.turn_task.done()

    @property
    def speaking(self) -> bool:
        """True while the client plays the agent's voice (half-duplex, decision D8)."""
        if self.speaking_turn is None:
            return False
        if time.monotonic() >= self.speaking_until:
            self.speaking_turn = None  # the client never said it finished: listen again
            return False
        return True

    def reset_audio(self) -> None:
        self.audio.clear()
        self.overflowed = False

    def _mark_speaking(self, turn_id: str) -> None:
        self.speaking_turn = turn_id
        self.speaking_until = time.monotonic() + PLAYBACK_TIMEOUT_S

    def stop_voice(self) -> None:
        """Stop the agent's voice. The turn that produced it is never touched."""
        task = self.tts_task
        self.tts_task = None
        if task is not None and not task.done():
            task.cancel()
        self.speaking_turn = None

    def _spawn(self, coro: Any) -> asyncio.Task[Any]:
        task = asyncio.create_task(coro)
        self.background.add(task)
        task.add_done_callback(self.background.discard)
        return task

    @property
    def speech_language(self) -> str:
        return self.language or self.language_hint or self.session_language

    # -- client messages ----------------------------------------------------

    async def on_text_frame(self, raw: str) -> None:
        if len(raw) > MAX_TEXT_FRAME_CHARS:
            await self.error("bad_message", "The message is too long.")
            return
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
            await self.on_audio_end(msg)
        elif kind == "barge_in":
            # Only the voice stops. A turn that has started finishes and is saved.
            self.stop_voice()
            self.reset_audio()
        elif kind == "playback_done":
            done = msg.get("turn_id")
            if done is None or done == self.speaking_turn:
                self.speaking_turn = None
        elif kind == "say":
            await self.on_say(msg)
        elif kind == "ping":
            stamp = msg.get("t")
            ok = isinstance(stamp, (int, float)) and not isinstance(stamp, bool)
            await self.send(WsEventName.PONG, {"t": stamp} if ok else {})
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
        audio_format = msg.get("audio")
        if audio_format is not None and audio_format != "pcm16_16k":
            await self.error("bad_message", "The only audio format is pcm16_16k.")
            return
        try:
            session = orchestrator.get_engine().get(session_id)
        except orchestrator.SessionNotFound:
            await self.error("not_found", "No session has this id.")
            return
        except Exception:  # noqa: BLE001 - the client gets a safe message only
            log.exception("Session lookup failed.")
            await self.error("internal_error", "Something went wrong on the server.")
            return
        self.stop_voice()
        self.session_id = session_id
        self.language_hint = hint
        self.language = None
        self.session_language = str(getattr(session.language, "value", session.language))
        self.tts = msg.get("tts") is True
        self.pcm_client = audio_format == "pcm16_16k"
        self.reset_audio()
        if self.pcm_client and not _stt_available(hint):
            # Said now, before the customer speaks: the client goes to its other microphone.
            await self.error("use_browser_stt", "The server cannot listen. Use the browser's speech engine.")
        if self.tts and _tts_available(self.speech_language):
            self._spawn(self._warm(FILLER_KEY, self.speech_language))

    async def on_text(self, msg: dict[str, Any]) -> None:
        ok, client_id = await self._read_turn_id(msg)
        if not ok or not await self._can_start_turn(client_id):
            return
        source = "voice" if msg.get("source") == "voice" else "typed"
        text = msg.get("text")
        self.stop_voice()  # an answer while the agent speaks: the agent stops
        turn_id = client_id or uuid.uuid4().hex
        self.turn_task = asyncio.create_task(
            self._guarded(self._typed_turn(text, source, turn_id, client_id), turn_id)
        )

    async def on_audio_end(self, msg: dict[str, Any] | None = None) -> None:
        ok, client_id = await self._read_turn_id(msg or {})
        if not ok or not await self._can_start_turn(client_id):
            return
        if self.overflowed:
            # The overflow error went out already. Drop the rest of the utterance.
            self.reset_audio()
            if client_id:
                # A client that waits for this turn must hear that it will not come.
                await self.error(
                    "audio_too_long", f"The audio is longer than {MAX_AUDIO_SECONDS} seconds.", client_id
                )
            return
        pcm16 = bytes(self.audio)
        self.reset_audio()
        if not pcm16:
            await self.error("no_audio", "No audio was received.", client_id)
            return
        self.stop_voice()
        turn_id = client_id or uuid.uuid4().hex
        self.turn_task = asyncio.create_task(
            self._guarded(self._audio_turn(pcm16, turn_id, client_id), turn_id)
        )

    async def on_audio_frame(self, data: bytes) -> None:
        if self.busy or self.session_id is None or self.overflowed:
            return  # Drop the frame. A busy turn owns the connection.
        if self.speaking:
            return  # Half-duplex: the agent is speaking. A barge_in opens the microphone.
        if len(self.audio) + len(data) > MAX_AUDIO_BYTES:
            self.audio.clear()
            self.overflowed = True
            await self.error(
                "audio_too_long", f"The audio is longer than {MAX_AUDIO_SECONDS} seconds."
            )
            return
        self.audio.extend(data)

    async def on_say(self, msg: dict[str, Any]) -> None:
        """Speak one fixed line (the silence check-in). The session is not touched."""
        ok, client_id = await self._read_turn_id(msg)
        if not ok or not await self._can_start_turn(client_id):
            return
        key = msg.get("key")
        if key not in SAY_KEYS:
            await self.error("bad_message", "The line is not known.", client_id)
            return
        self.stop_voice()
        turn_id = client_id or uuid.uuid4().hex
        self._mark_speaking(turn_id)
        self.tts_task = asyncio.create_task(self._voice_guarded(self._say(key, turn_id)))

    async def _read_turn_id(self, msg: dict[str, Any]) -> tuple[bool, str | None]:
        """The client's id for this turn. Missing is fine; a bad one is refused."""
        turn_id = msg.get("turn_id")
        if turn_id is None:
            return True, None
        if not isinstance(turn_id, str) or not 1 <= len(turn_id) <= MAX_TURN_ID_CHARS:
            await self.error("bad_message", "The turn_id must be 1 to 64 characters.")
            return False, None
        return True, turn_id

    async def _can_start_turn(self, turn_id: str | None = None) -> bool:
        if self.session_id is None:
            await self.error("not_started", "Send a start message first.", turn_id)
            return False
        if self.busy:
            await self.error("turn_in_progress", "A turn is already running.", turn_id)
            return False
        now = time.monotonic()
        while self.turn_times and now - self.turn_times[0] > 60:
            self.turn_times.popleft()
        if len(self.turn_times) >= MAX_TURNS_PER_MINUTE:
            await self.error("rate_limited", "Too many turns. Wait a moment.", turn_id)
            return False
        self.turn_times.append(now)
        return True

    # -- turns --------------------------------------------------------------

    async def _guarded(self, coro: Any, turn_id: str | None = None) -> None:
        """Run a turn. Send a safe error on any failure. Never raise."""
        self.filler = self._start_filler(turn_id)
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except orchestrator.SessionNotFound:
            await self.error("not_found", "No session has this id.", turn_id)
        except Exception:  # noqa: BLE001 - never leak the detail
            log.exception("Voice turn failed.")  # The log has a trace but no user text.
            await self.error("internal_error", "Something went wrong on the server.", turn_id)
        finally:
            task = self.filler.task
            if task is not None and not task.done():
                task.cancel()

    async def _stop_filler(self) -> None:
        """The reply is ready. A filler that is being sent is finished first, never cut in half."""
        task = self.filler.task
        if task is None or task.done():
            return
        if self.filler.sending:
            with contextlib.suppress(Exception):
                await task
        else:
            task.cancel()

    async def _typed_turn(self, text: Any, source: str, turn_id: str, client_id: str | None) -> None:
        if client_id and await self._replay(turn_id):
            return
        await self._run_agent(text, source, None, turn_id, client_id)

    async def _audio_turn(self, pcm16: bytes, turn_id: str, client_id: str | None) -> None:
        if client_id and await self._replay(turn_id):
            return  # this turn ran already: no second transcription, no second answer
        transcriber = get_transcriber()
        name = str(getattr(transcriber, "provider_name", "unknown"))
        started = time.perf_counter()
        try:
            heard = await transcriber.transcribe(pcm16, self.language_hint)
        except SpeechUnavailable:
            heard = None
        if heard is None or (self.pcm_client and isinstance(transcriber, BrowserTranscriber)):
            await self.provider_used("stt", "browser", started, turn_id)
            if self.pcm_client:
                await self.error(
                    "use_browser_stt", "The server cannot listen. Use the browser's speech engine.", turn_id
                )
            else:
                await self.error("empty_transcript", "No speech was recognised.", turn_id)
            return
        text, detected = heard[0], heard[1]
        if len(heard) > 2 and heard[2]:
            name = str(heard[2])  # the provider comes with the result, not from shared state
        await self.provider_used("stt", name, started, turn_id)
        if not text or not text.strip():
            await self.error("empty_transcript", "No speech was recognised.", turn_id)
            return
        await self._run_agent(text, "voice", detected or None, turn_id, client_id)

    async def _replay(self, turn_id: str) -> bool:
        """Send the stored reply when this turn id ran already. True when it did."""
        assert self.session_id is not None
        session = await asyncio.to_thread(orchestrator.get_engine().get, self.session_id)
        stored = getattr(session, "last_turn_response", None)
        if getattr(session, "last_turn_id", None) != turn_id or stored is None:
            return False
        await self._emit_result(stored, turn_id, replayed=True)
        return True

    async def _run_agent(
        self,
        text: Any,
        source: str,
        transcript_language: str | None,
        turn_id: str | None = None,
        client_id: str | None = None,
    ) -> None:
        assert self.session_id is not None
        try:
            request = TurnRequest(text=text, language_hint=self.language_hint, source=source)  # type: ignore[arg-type]
        except ValidationError:
            # Do not echo the input. It can hold an Aadhaar or a PAN.
            await self.error("validation_error", "The text must have 1 to 2000 characters.", turn_id)
            return
        await self.send(
            WsEventName.FINAL_TRANSCRIPT,
            {
                "text": request.text,
                "language": transcript_language or self.language_hint,
                "source": request.source,
            },
            turn_id,
        )
        started = time.perf_counter()
        args: tuple[Any, ...] = (
            self.session_id,
            request.text,
            request.language_hint.value if request.language_hint else None,
            request.source,
        )
        if client_id:
            args += (client_id,)  # the engine keeps the reply under the client's id
        # run_turn is synchronous. A thread keeps the event loop free. If this task is
        # cancelled (the socket closed), the thread still finishes and saves the turn.
        result: TurnResponse = await asyncio.to_thread(orchestrator.run_turn, *args)
        await self.provider_used("agent", "orchestrator", started, turn_id)
        await self._emit_result(result, turn_id)

    async def _emit_result(
        self, result: TurnResponse, turn_id: str | None = None, *, replayed: bool = False
    ) -> None:
        await self._stop_filler()
        language = result.language.value
        if self.language is not None and self.language != language:
            await self.send(WsEventName.LANGUAGE_CHANGE, {"language": language}, turn_id)
        self.language = language
        if result.error is not None:
            await self.error(result.error.code, result.error.message, turn_id)
        assert self.session_id is not None
        agent_text: dict[str, Any] = {
            "text": result.agent_text,
            "language": language,
            "current_field": result.current_field,
            "needs_confirm": result.needs_confirm,
            # V-2: how long a pause ends the next answer (app/ws/hints.py).
            "expect": await asyncio.to_thread(_expect_for, self.session_id, result),
        }
        if replayed:
            agent_text["replayed"] = True
        await self.send(WsEventName.AGENT_TEXT, agent_text, turn_id)
        for update in result.form_updates:
            await self.send(WsEventName.FORM_UPDATE, update.model_dump(mode="json"), turn_id)
        await self.send(
            WsEventName.STATE_CHANGE,
            {
                "state": result.state.value,
                "language": language,
                "current_field": result.current_field,
                "needs_confirm": result.needs_confirm,
                "progress": result.progress.model_dump(mode="json"),
            },
            turn_id,
        )
        if self.tts and turn_id is not None and not self.closed:
            # Its own task: barge_in cancels the voice and nothing else.
            self.stop_voice()
            self._mark_speaking(turn_id)
            self.tts_task = asyncio.create_task(
                self._voice_guarded(self._speak(turn_id, result.agent_text, language))
            )

    # -- the agent's voice ----------------------------------------------------

    async def _voice_guarded(self, coro: Any) -> None:
        """Run a voice task. A failure is silence, never an error for the customer."""
        try:
            await coro
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - the reply text is already on the screen
            log.exception("Voice output failed.")  # A trace, no text.

    async def _speak(self, turn_id: str, text: str, language: str) -> None:
        """Synthesise one reply and stream it. No server voice: the browser speaks it."""
        text = for_speech(text, language)  # "RAJKOT, GUJARAT" said as "રાજકોટ, ગુજરાત"
        synthesizer = get_synthesizer()
        started = time.perf_counter()
        audio, mime, provider = b"", "", ""
        if synthesizer is not None and text.strip() and len(text) <= MAX_TTS_CHARS:
            try:
                audio, mime, provider = await synthesizer.synthesize(text, language)
            except SpeechUnavailable:
                audio = b""
        if not audio:
            await self.send(WsEventName.SPEAK_IN_BROWSER, {"text": text, "language": language}, turn_id)
            return
        await self.provider_used("tts", provider, started, turn_id)
        await self._send_audio(turn_id, audio, mime)

    async def _send_audio(self, turn_id: str | None, audio: bytes, mime: str, *, filler: bool = False) -> None:
        parts = chunk_audio(audio)
        for seq, part in enumerate(parts):
            data: dict[str, Any] = {"seq": seq, "mime": mime, "data_b64": part, "last": seq == len(parts) - 1}
            if filler:
                data["filler"] = True
            await self.send(WsEventName.AUDIO_CHUNK, data, turn_id)
            await asyncio.sleep(0)  # a barge_in can stop the voice between two chunks
        if not filler and turn_id is not None and self.speaking_turn == turn_id:
            self._mark_speaking(turn_id)  # the playback starts now: count the wait from here

    async def _say(self, key: str, turn_id: str) -> None:
        language = self.speech_language
        found = await _canned_audio(key, language) if self.tts else None
        if found is None:
            await self.send(WsEventName.SPEAK_IN_BROWSER, {"text": t(key, language), "language": language}, turn_id)
            return
        await self._send_audio(turn_id, found[0], found[1])

    async def _warm(self, key: str, language: str) -> None:
        """Synthesise a fixed line ahead of its first use. A failure is not an error."""
        with contextlib.suppress(Exception):
            await _canned_audio(key, language)

    def _start_filler(self, turn_id: str | None) -> _Filler:
        filler = _Filler()
        if self.tts and turn_id is not None:
            filler.task = asyncio.create_task(self._voice_guarded(self._filler(filler, turn_id)))
        return filler

    async def _filler(self, filler: _Filler, turn_id: str) -> None:
        """ "One moment", once, when the turn is slow. Only from the cache: it must not wait itself."""
        await asyncio.sleep(FILLER_AFTER_S)
        filler.sending = True
        language = self.speech_language
        if not _tts_available(language):
            await self.send(
                WsEventName.SPEAK_IN_BROWSER,
                {"text": t(FILLER_KEY, language), "language": language, "filler": True},
                turn_id,
            )
            return
        cached = _canned.get((FILLER_KEY, language))
        if cached is None:
            self._spawn(self._warm(FILLER_KEY, language))  # ready for the next slow turn
            return
        await self._send_audio(turn_id, cached[0], cached[1], filler=True)

    # -- shutdown -----------------------------------------------------------

    async def shutdown(self) -> None:
        """Cancel the tasks and wait for them. Swallow their errors.

        A cancelled turn task does not undo the turn: the engine runs in a
        thread, finishes, and saves under the turn id. The client that
        reconnects and resends that id gets the stored reply.
        """
        self.closed = True
        tasks = [self.turn_task, self.tts_task, self.filler.task, *self.background]
        for task in tasks:
            if task is not None and not task.done():
                task.cancel()
        for task in tasks:
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task


@router.websocket("/ws/voice")
async def voice(ws: WebSocket) -> None:
    """One conversation. See the module docstring for the protocol."""
    # Before anything else: a page from another website must not open a conversation.
    if await refuse_foreign_origin(ws, os.environ.get("ALLOWED_ORIGINS", "")):
        return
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
