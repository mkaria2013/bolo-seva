"""The doors of the phone channel (``app.channels.phone``).

* ``GET|POST /api/telephony/{provider}/answer``  a call has arrived: which socket takes its sound?
* ``WS       /ws/phone/{session_id}``            the sound of one call
* ``GET|POST /api/telephony/{provider}/status``  a call has ended
* ``GET|POST /api/telephony/{provider}/missed``  a missed call: call the number back
* ``GET      /api/telephony/ready``              is the channel set up? (no secret in the answer)

Both GET and POST, because providers differ and Exotel's applets use GET.

Anyone on the internet can call these addresses. Each call must prove where it
comes from before a byte of it is used, and with no secret configured every
door stays shut: an open door would let a stranger start conversations, run up
speech and telephone costs, and make us ring other people's phones.

The socket address is signed by us when a call is answered, is valid for two
minutes and is used once. The caller's number is held in memory from the
answer until the call ends, so the form can be sent to it; what is stored is
only its hash (``channel_sessions``), so a dropped call can be continued.

Nothing here logs a number, a sound, a transcript or a key press.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import threading
import time
import urllib.parse
from pathlib import Path
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request, Response, WebSocket
from starlette.websockets import WebSocketDisconnect

from app.agent.orchestrator import SessionNotFound
from app.api.limits import RateGuard
from app.channels.phone import (
    FIXED,
    RESUME_HOURS,
    CallbackLimiter,
    PhoneCall,
    PhoneSpeech,
    RouterSpeech,
    _cut,
    _for_voice,
    caller_hash,
    caller_mobile,
    fixed_sentences,
    greeting_text,
    live_recently,
    make_ready,
)
from app.forms.models import AgentState, Language
from app.telephony.base import (
    DTMF,
    MEDIA,
    OTHER,
    SOCKET_SIG_SECONDS,
    START,
    STOP,
    TelephonyProvider,
    check_socket_sig,
    provider_from,
    sign_socket,
)

log = logging.getLogger(__name__)

# The paths are written in full: the HTTP doors live under /api, the socket under /ws
# (nginx proxies /ws straight to the application), and one router carries both.
router = APIRouter(tags=["telephony"])

MAX_BODY = 64 * 1024  # a webhook call is a few hundred bytes of form fields
MAX_SOCKET_MESSAGE = 256 * 1024  # one message of sound is far smaller
MAX_LIVE_CALLS = 20  # every live call costs speech and telephone money
ANSWERS_PER_MINUTE = 12  # from one number
CALLBACK_DELAY_S = 5.0  # let the caller's own call end before theirs rings; well inside 30 s
MAX_LINGER_S = 60.0
PACE_LEAD_S = 1.0  # how far ahead of real time sound is written to the line
PCM_RATE = 16_000  # the rate of the sound the call logic hands over
SEEN_CALLS = 500
_KNOWN_STATUS = {"completed", "failed", "busy", "no-answer", "canceled", "in-progress"}
_UNSET = object()


@dataclass
class Waiting:
    """A call that was answered and has not opened its socket yet."""

    caller: str | None  # country code and digits; memory only, gone when the call ends
    key: str | None
    resume: bool
    until: float


@dataclass
class PhoneDesk:
    """What the phone doors share. A test replaces the clocks and the waits."""

    limiter: CallbackLimiter
    now: Callable[[], float] = time.time  # signs and checks the socket address
    clock: Callable[[], float] = time.monotonic  # measures the length of a call
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep  # the last words, before the line closes
    wait: Callable[[float], None] = time.sleep  # before a callback is placed
    waiting: dict[str, Waiting] = field(default_factory=dict)
    live: set[str] = field(default_factory=set)
    seen: OrderedDict[str, None] = field(default_factory=OrderedDict)
    guard: RateGuard = field(default_factory=lambda: RateGuard(ANSWERS_PER_MINUTE))
    lock: threading.Lock = field(default_factory=threading.Lock)

    def expect(self, session_id: str, entry: Waiting) -> None:
        with self.lock:
            now = self.now()
            for stale in [k for k, v in self.waiting.items() if v.until < now]:
                del self.waiting[stale]
            self.waiting[session_id] = entry

    def take(self, session_id: str) -> Waiting | None:
        """The call this socket belongs to. Once: a second socket on the same address gets nothing."""
        with self.lock:
            entry = self.waiting.pop(session_id, None)
        return entry if entry is not None and entry.until >= self.now() else None

    def first_time(self, call_id: str) -> bool:
        """False for a call id already handled: providers repeat a webhook that was slow."""
        if not call_id:
            return True
        with self.lock:
            if call_id in self.seen:
                return False
            self.seen[call_id] = None
            while len(self.seen) > SEEN_CALLS:
                self.seen.popitem(last=False)
            return True


def desk(app: Any) -> PhoneDesk:
    found = getattr(app.state, "phone", None)
    if found is None:
        limit = app.state.settings.phone_callback_daily_limit
        found = app.state.phone = PhoneDesk(limiter=CallbackLimiter(daily_limit=limit))
    return found


def telephony(app: Any) -> TelephonyProvider | None:
    """The application's telephony provider, made once. None: the phone channel is off."""
    found = getattr(app.state, "telephony", _UNSET)
    if found is _UNSET:
        found = app.state.telephony = provider_from(app.state.settings)
    return found  # type: ignore[return-value]


def speech(app: Any) -> PhoneSpeech:
    found = getattr(app.state, "phone_speech", None)
    if found is None:
        found = app.state.phone_speech = RouterSpeech(getattr(app.state, "providers", None))
    return found


def warm_greeting(app: Any) -> None:
    """Make the greeting's sound before the first call, in the background.

    Every call opens with the same words. Made when the call arrives, the
    caller hears the first sentence, then waits while the next is made. Made
    here, they play without a pause. Nothing about any caller is in them.
    A failure costs nothing: the call makes them itself, as before.
    """

    def work() -> None:
        try:
            settings = app.state.settings
            if telephony(app) is None:
                return
            voice = speech(app)
            lang = Language(settings.primary_language)
            if not voice.ready(lang.value):
                return
            can_send = bool(_notifier(app).channels().get("whatsapp"))
            text = greeting_text(
                app.state.engine,
                lang,
                can_send=can_send,
                talk_over=settings.phone_barge_in,
                minutes=max(1, settings.phone_max_call_minutes),
            )
            _keep_fixed_lines(app, lang, text)
            log.info("Phone greeting made ready: %d piece(s).", make_ready(voice, text, lang.value))
            _make_fixed_lines(voice, lang)
        except Exception as exc:  # no provider, no network: the call still works, a little slower
            log.info("Phone greeting not made ready: %s", type(exc).__name__)

    threading.Thread(target=work, name="phone-greeting", daemon=True).start()


# The settings the sound of a sentence depends on. A change of voice must not play the old one.
_VOICE_SETTINGS = ("TTS_CHAIN", "GNANI_TTS_VOICE", "GNANI_TTS_MODEL", "SARVAM_TTS_MODEL", "SARVAM_TTS_SPEAKERS")
QUIET_BEFORE_MAKING_S = 20.0  # no call has spoken for this long
BETWEEN_LINES_S = 1.2  # the voice service takes one request a second


def _keep_fixed_lines(app: Any, lang: Language, greeting: str) -> None:
    """Name the sentences whose sound is kept. Only with PHONE_VOICE_DIR set; without it nothing changes."""
    directory = os.environ.get("PHONE_VOICE_DIR", "").strip()
    if not directory:
        FIXED.configure(None, "")
        return
    identity = "|".join(os.environ.get(name, "") for name in _VOICE_SETTINGS)
    FIXED.configure(Path(directory), identity)
    FIXED.register(lang.value, fixed_sentences(app.state.packs, lang))
    FIXED.register(lang.value, [_for_voice(sentence) for sentence in _cut(greeting)])


def _make_fixed_lines(voice: Any, lang: Language) -> None:
    """Make the sound of the fixed sentences not made yet, one at a time, never while a call speaks."""
    if not FIXED.on:
        return
    waiting = FIXED.pending(lang.value)
    made = failed = 0
    for text in waiting:
        while live_recently(QUIET_BEFORE_MAKING_S):
            time.sleep(2.0)
        if voice.synthesize(text, lang.value) is None:
            failed += 1
            if failed >= 5:
                break  # the voice service is down: the next start goes on from here
        else:
            made += 1
        time.sleep(BETWEEN_LINES_S)
    log.info("Phone fixed lines: %d made now, %d still to make.", made, len(waiting) - made)


def _secret(app: Any) -> str:
    value = app.state.settings.telephony_webhook_secret
    return value.get_secret_value() if value is not None else ""


def socket_url(public_base_url: str, session_id: str, sig: str) -> str:
    """``https://host`` -> ``wss://host/ws/phone/<id>?sig=...``."""
    scheme = "wss" if public_base_url.lower().startswith("https") else "ws"
    host = public_base_url.split("://", 1)[-1].rstrip("/")
    return f"{scheme}://{host}/ws/phone/{session_id}?sig={sig}"


async def _params(request: Request, body: bytes) -> dict[str, str]:
    """The fields of a webhook call: the address's query, then the body's form or JSON."""
    params = {k: v for k, v in request.query_params.items()}
    kind = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    try:
        if kind == "application/json" and body:
            data = json.loads(body)
            if isinstance(data, dict):
                params.update({str(k): str(v) for k, v in data.items() if isinstance(v, (str, int, float))})
        elif kind == "multipart/form-data":
            form = await request.form()
            params.update({k: v for k, v in form.items() if isinstance(v, str)})
        elif body:
            params.update(dict(urllib.parse.parse_qsl(body.decode("utf-8", "replace"))))
    except Exception:  # a body that cannot be read adds nothing; the signature decides
        pass
    return params


async def _genuine(request: Request, provider: str) -> tuple[TelephonyProvider, dict[str, str]] | Response:
    """The provider and the fields of a call that proved itself, or the refusal to send back."""
    found = telephony(request.app)
    if found is None or found.name != provider:
        return Response(status_code=404)
    body = await request.body()
    if len(body) > MAX_BODY:
        return Response(status_code=413)
    params = await _params(request, body)
    headers = {k.lower(): v for k, v in request.headers.items()}
    if not found.ready() or not found.verify_request(headers, params, body):
        return Response(status_code=401)
    return found, params


# --- a call arrives ------------------------------------------------------------------


def _session_for(app: Any, key: str | None) -> tuple[str, bool]:
    """(session id, resume?) for a caller: the form they left unfinished, else a new one."""
    engine, phone = app.state.engine, desk(app)
    if key:
        earlier = engine.store.channel_session(key, RESUME_HOURS)
        # A second call from the same number while the first is on the line is another conversation.
        if earlier and earlier not in phone.live and earlier not in phone.waiting:
            try:
                state = engine.get(earlier)
            except SessionNotFound:
                state = None
            if (
                state is not None
                and state.channel == "phone"
                and state.consent
                and not state.confirmed
                and state.state is not AgentState.RENDER_PDF
            ):
                return earlier, True
    try:
        language = Language(app.state.settings.primary_language)
    except ValueError:
        language = Language.GU
    return engine.create_session(language=language, channel="phone").session_id, False


# The three webhook doors are called by a telephony provider, not by our own pages: they
# are left out of the OpenAPI document (one function serving GET and POST also has one id).
@router.api_route("/api/telephony/{provider}/answer", methods=["GET", "POST"], include_in_schema=False)
async def answer(provider: str, request: Request) -> Response:
    """Tell the provider which socket takes this call's sound."""
    checked = await _genuine(request, provider)
    if isinstance(checked, Response):
        return checked
    found, params = checked
    app, phone = request.app, desk(request.app)
    secret = _secret(app)
    if not secret:
        return Response(status_code=401)  # the socket address could not be signed
    call = found.read_webhook(params)
    number = caller_mobile(call.caller, app.state.settings.default_country_code)
    key = caller_hash(number) if number else None
    if not phone.guard.allow(key or "hidden"):
        return Response(status_code=429)
    if len(phone.live) + len(phone.waiting) >= MAX_LIVE_CALLS:
        return Response(status_code=503)
    if not speech(app).ready(app.state.settings.primary_language):
        # No server voice: a call would be silence. Better the provider's own "not available".
        log.info("Phone call refused: no speech provider.")
        return Response(status_code=503)
    session_id, resume = _session_for(app, key)
    phone.expect(session_id, Waiting(number, key, resume, phone.now() + SOCKET_SIG_SECONDS))
    url = socket_url(app.state.settings.public_base_url, session_id, sign_socket(secret, session_id, phone.now()))
    body, content_type = found.answer_response(url)
    return Response(content=body, media_type=content_type, headers={"Cache-Control": "no-store"})


# --- the sound of a call ---------------------------------------------------------------


@router.websocket("/ws/phone/{session_id}")
async def phone_socket(ws: WebSocket, session_id: str) -> None:
    """One call. The address must carry our signature, on the address or in the first message."""
    app = ws.app
    found, phone, secret = telephony(app), desk(app), _secret(app)
    given = ws.query_params.get("sig")
    if found is None or not found.ready() or not secret:
        await ws.close(code=1008)
        return
    if given is not None and not check_socket_sig(secret, session_id, given, phone.now()):
        await ws.close(code=1008)
        return
    await ws.accept()
    # Some providers hand the address's parameters over in their first message instead of
    # in the handshake. Until the signature is seen, nothing is listened to and nothing is said.
    proven = given is not None
    unproven_messages = 0

    stream = found.open_stream()
    loop = asyncio.get_running_loop()
    call: PhoneCall | None = None
    job: asyncio.Future[None] | None = None
    keys: deque[str] = deque(maxlen=40)
    incoming: asyncio.Future[Any] | None = None

    # Sound goes out a little ahead of real time, not all at once: on the first live calls
    # Exotel closed the socket (code 1006) the moment a 40-second greeting arrived in one burst.
    outbox: deque[tuple[str, float]] = deque()  # (message, seconds of sound in it)
    wake = asyncio.Event()
    pace = {"until": 0.0, "generation": 0}  # "until": loop time when all sound sent so far has been played

    async def drain() -> None:
        while True:
            while not outbox:
                wake.clear()
                await wake.wait()
            message, seconds = outbox.popleft()
            generation = pace["generation"]
            ahead = pace["until"] - loop.time()
            if ahead > PACE_LEAD_S:
                await asyncio.sleep(ahead - PACE_LEAD_S)
                if generation != pace["generation"]:
                    continue  # cleared while waiting: these words are no longer wanted
            await ws.send_text(message)
            pace["until"] = max(pace["until"], loop.time()) + seconds

    drainer = asyncio.ensure_future(drain())
    drainer.add_done_callback(lambda f: f.cancelled() or f.exception())

    def send(pcm: bytes) -> None:
        """Called from the job's thread: queue the sound; ``drain`` writes it at the pace of speech."""
        messages = stream.encode_media(pcm)
        if not messages:
            return
        seconds = len(pcm) / (2 * PCM_RATE) / len(messages)

        def put() -> None:
            outbox.extend((message, seconds) for message in messages)
            wake.set()

        loop.call_soon_threadsafe(put)

    def clear() -> None:
        def stop_talking() -> None:
            outbox.clear()
            pace["generation"] += 1
            pace["until"] = loop.time()
            message = stream.clear_message()
            if message:
                asyncio.ensure_future(ws.send_text(message)).add_done_callback(lambda f: f.cancelled() or f.exception())

        loop.call_soon_threadsafe(stop_talking)

    def running() -> bool:
        return job is not None and not job.done()

    def run(work: Callable[[], None] | None) -> None:
        nonlocal job
        if work is not None:
            job = asyncio.ensure_future(asyncio.to_thread(work))

    try:
        while True:
            if call is not None and not running():
                while keys and not running() and not call.over:
                    run(call.on_dtmf(keys.popleft()))  # keys pressed while we were busy
                if call.over and not running():
                    await phone.sleep(min(call.linger_s, MAX_LINGER_S))  # let the last words be heard
                    break
            if incoming is None:
                incoming = asyncio.ensure_future(ws.receive())
            await asyncio.wait({incoming, job} if running() else {incoming}, return_when=asyncio.FIRST_COMPLETED)
            if not incoming.done():
                continue
            message, incoming = incoming.result(), None
            if message["type"] == "websocket.disconnect":
                break
            raw = message.get("text") if message.get("text") is not None else message.get("bytes")
            if raw is None or len(raw) > MAX_SOCKET_MESSAGE:
                continue
            event = stream.parse_media(raw)
            if not proven:
                unproven_messages += 1
                if event.kind == START and check_socket_sig(secret, session_id, event.params.get("sig"), phone.now()):
                    proven = True
                elif event.kind == OTHER and unproven_messages <= 3:
                    continue
                else:
                    await ws.close(code=1008)
                    return
            if event.kind == START and call is None:
                expected = phone.take(session_id)
                if expected is None:  # never answered by us, too late, or the address used twice
                    await ws.close(code=1008)
                    return
                call = PhoneCall(
                    app.state.engine,
                    _notifier(app),
                    session_id,
                    speech(app),
                    send,
                    caller=expected.caller,
                    key=expected.key,
                    resume=expected.resume,
                    max_minutes=app.state.settings.phone_max_call_minutes,
                    clock=phone.clock,
                    clear=clear,
                    barge_in=app.state.settings.phone_barge_in,
                    trace=os.environ.get("PHONE_TRACE", "").strip().lower() in ("on", "1", "true", "yes"),
                )
                phone.live.add(session_id)
                run(call.start())
            elif call is None:
                continue
            elif event.kind == MEDIA:
                if running():
                    call.overheard(event.pcm)
                else:
                    run(call.on_audio(event.pcm))
            elif event.kind == DTMF:
                if running():
                    call.hush()  # a key means "I know the answer": stop the words still going out
                    keys.append(event.digit)
                else:
                    run(call.on_dtmf(event.digit))
            elif event.kind == STOP:
                break
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        drainer.cancel()
        if incoming is not None:
            incoming.cancel()
        if call is not None:
            call.over = True  # a job still running says nothing more
            if job is not None and not job.done():
                with contextlib.suppress(Exception):
                    await asyncio.wait({job}, timeout=30)
            call.close()
        phone.live.discard(session_id)
        with contextlib.suppress(Exception):
            await ws.close()


def _notifier(app: Any) -> Any:
    from app.api.delivery import notifier

    return notifier(app)


# --- a call ends ---------------------------------------------------------------------


@router.api_route("/api/telephony/{provider}/status", methods=["GET", "POST"], include_in_schema=False)
async def status(provider: str, request: Request) -> Response:
    """The provider says how a call ended. Only the kind of ending is noted."""
    checked = await _genuine(request, provider)
    if isinstance(checked, Response):
        return checked
    found, params = checked
    ending = found.read_webhook(params).status
    if ending in _KNOWN_STATUS:  # a fixed word, never a field of the request
        log.info("Phone call status: %s.", ending)
    return Response(status_code=200)


# --- a missed call: call back ----------------------------------------------------------


def _call_back(app: Any, found: TelephonyProvider, number: str, key: str) -> None:
    phone = desk(app)
    phone.wait(CALLBACK_DELAY_S)
    try:
        placed = found.place_call(f"+{number}")
    except Exception as exc:
        log.info("Callback not placed: %s", type(exc).__name__)
        placed = None
    if placed is None or not placed.ok:
        phone.limiter.refund(key)  # nothing rang: the day's allowance is not used
        log.info("Callback not placed: %s.", placed.code if placed is not None else "error")
    else:
        log.info("Callback placed.")


@router.api_route("/api/telephony/{provider}/missed", methods=["GET", "POST"], include_in_schema=False)
async def missed(provider: str, request: Request, background: BackgroundTasks) -> Response:
    """Someone rang and hung up: free for them. Ring them back, within limits.

    Always 200 once the call proved genuine, whatever is decided: a provider
    that gets an error repeats the webhook, and the answer must not tell an
    outsider whether a number is known.
    """
    checked = await _genuine(request, provider)
    if isinstance(checked, Response):
        return checked
    found, params = checked
    app, phone = request.app, desk(request.app)
    call = found.read_webhook(params)
    number = caller_mobile(call.caller, app.state.settings.default_country_code)
    # A hidden number, a landline, a number abroad: there is nobody we can ring back and send a form to.
    if number is None or not found.can_call() or not phone.first_time(call.call_id):
        return Response(status_code=200)
    key = caller_hash(number)
    if phone.limiter.allow(key):
        background.add_task(_call_back, app, found, number, key)
    return Response(status_code=200)


# --- is it set up? ---------------------------------------------------------------------


@router.get("/api/telephony/ready")
def ready(request: Request) -> dict[str, Any]:
    """What an operator needs to see. Names and yes/no only: never a key, a secret or a number."""
    app = request.app
    found = telephony(app)
    return {
        "provider": found.name if found is not None else "mock",
        "webhook_secret": bool(_secret(app)),
        "answers_calls": found is not None and found.ready() and bool(_secret(app)),
        "calls_back": found is not None and found.ready() and found.can_call(),
        "speech": speech(app).ready(app.state.settings.primary_language),
        "sends_form": bool(_notifier(app).channels().get("whatsapp")),
    }
