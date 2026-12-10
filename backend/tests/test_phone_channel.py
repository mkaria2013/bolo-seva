"""C2: a whole phone call, without a telephone.

A fake provider stands in for the telephone company, a fake voice for
speech-to-text and text-to-speech, and a recording account for WhatsApp. The
caller's "speech" is a tone; what it "says" is scripted, as in the WhatsApp
bot's tests.
"""

from __future__ import annotations

import io
import json
import logging
import struct
from collections import deque
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from starlette.websockets import WebSocketDisconnect

from app.agent.strings import t
from app.api import telephony as doors
from app.channels import phone as phone_channel
from app.channels.phone import PhoneCall, _sentences, caller_hash
from app.config import Settings
from app.forms.models import AgentState, Language
from app.main import create_app
from app.notify.service import Notifier
from app.providers.notify_base import SendResult, failed
from app.telephony.base import FakeStream, FakeTelephony, sign_socket
from app.telephony.exotel import ExotelTelephony

SECRET = "s3cret"
CALLER = "+919825012345"  # the phone that calls
CALLER_DIGITS = "919825012345"
FORM_MOBILE = "9876543210"  # the number written in the form: another one, on purpose
GU = Language.GU

QUIET_16K = b"\x00\x00" * 320  # 20 ms
LOUD_16K = struct.pack("<320h", *([9000] * 8 + [-9000] * 8) * 20)
QUIET_8K = b"\x00\x00" * 160
LOUD_8K = struct.pack("<160h", *([9000] * 4 + [-9000] * 4) * 20)


class Voice:
    """Speech in both directions. It "hears" the next scripted line, and notes what it is asked to say."""

    def __init__(self) -> None:
        self.script: deque[str | None] = deque()
        self.said: list[str] = []
        self.heard = 0
        self.mute = False

    def ready(self, language: str) -> bool:
        return True

    def transcribe(self, pcm16_16k: bytes, language: str) -> str | None:
        self.heard += 1
        return self.script.popleft() if self.script else None

    def synthesize(self, text: str, language: str) -> bytes | None:
        if self.mute:
            return None
        self.said.append(text)
        return b"\x00\x00" * 160  # 10 ms: the test does not wait for long sentences


class Account:
    """A WhatsApp account that records what is sent."""

    name = "recording"

    def __init__(self, result: SendResult | None = None) -> None:
        self.documents: list[dict] = []
        self.result = result

    def ready(self) -> bool:
        return True

    def send_text(self, to, text) -> SendResult:
        return SendResult(ok=True, provider=self.name)

    def send_document(self, to, pdf, filename, caption, language) -> SendResult:
        self.documents.append({"to": to, "pdf": pdf, "caption": caption})
        return self.result or SendResult(ok=True, provider=self.name)


# --- a call driven directly: no socket, no provider --------------------------------------------


class Line:
    """The caller's side of ``PhoneCall``: sound in 20 ms frames, keys, and the jobs run at once."""

    def __init__(self, call: PhoneCall, voice: Voice) -> None:
        self.call, self.voice = call, voice
        self.sent: list[bytes] = []

    def _run(self, job) -> bool:
        if job is not None:
            job()
        return job is not None

    def quiet(self, ms: int) -> bool:
        ran = False
        for _ in range(ms // 20):
            ran = self._run(self.call.on_audio(QUIET_16K)) or ran
        return ran

    def say(self, text: str | None) -> str:
        """Speak one answer; returns what the agent said back."""
        self.voice.script.append(text)
        before = len(self.voice.said)
        self.quiet(400)  # our own words finish playing
        for _ in range(20):
            self._run(self.call.on_audio(LOUD_16K))
        for _ in range(100):
            if self._run(self.call.on_audio(QUIET_16K)):
                break
        return " ".join(self.voice.said[before:])

    def press(self, keys: str) -> str:
        before = len(self.voice.said)
        for key in keys:
            self._run(self.call.on_dtmf(key))
        return " ".join(self.voice.said[before:])


@pytest.fixture(autouse=True)
def _replies_noted_whole(monkeypatch):
    """A reply is spoken in pieces, the first as soon as it is made. These tests read
    what was said, so the pieces of one reply are noted as the one reply they are.
    The pieces themselves have their own tests, at the end of this file."""
    say = PhoneCall._say

    def whole(self, text, *, remember=True):
        said = getattr(self._speech, "said", None)
        before = len(said) if said is not None else 0
        send, sound = self._send, []
        self._send = sound.append
        try:
            say(self, text, remember=remember)
        finally:
            self._send = send
        if sound:
            send(b"".join(sound))  # one reply, one message: the fake exchange waits for exactly one
        if said is not None and len(said) > before + 1:
            said[before:] = [" ".join(said[before:])]

    monkeypatch.setattr(PhoneCall, "_say", whole)


@pytest.fixture
def phone(client):
    """(make a call, the voice, the WhatsApp account, the engine)."""
    voice, account = Voice(), Account()
    engine = client.app.state.engine
    notifier = Notifier(client.app.state.settings, account, None, sleep=lambda _s: None)
    client.app.state.notifier = notifier
    engine.notifier = notifier

    def make(caller: str | None = CALLER_DIGITS, *, session_id: str | None = None, resume: bool = False, notify=notifier, **kwargs) -> Line:
        sid = session_id or engine.create_session(language=GU, channel="phone").session_id
        line = Line(None, voice)  # type: ignore[arg-type]
        call = PhoneCall(
            engine, notify, sid, voice, line.sent.append,
            caller=caller, key=caller_hash(caller) if caller else None, resume=resume, **kwargs,
        )
        line.call = call
        call.start()()
        return line

    return make, voice, account, engine


def _fill_until_mobile(line: Line) -> str:
    for answer in ("હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ"):
        line.say(answer)
    asked = line.say("હા")  # the agent now comes to the mobile number
    if line.call.stage == "own_number":
        asked = line.press("2")  # "this same number?" No: the form's own question follows
    return asked


def _fill_to_the_end(line: Line) -> str:
    _fill_until_mobile(line)
    line.press(FORM_MOBILE + "#")
    line.say("હા")
    # No read-back of the section follows: each value was read out alone and agreed to.
    return line.say("હા, ફોર્મ બનાવો")


def test_the_greeting_says_how_long_and_that_nothing_is_recorded(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    greeting = voice.said[0]
    assert t("phone_intro", GU, minutes=20) in greeting and "રેકોર્ડ થતો નથી" in greeting
    assert t("consent_ask", GU) in greeting and t("phone_keys", GU) in greeting
    assert t("phone_no_send_now", GU) not in greeting  # WhatsApp is ready in this test
    state = engine.get(line.call.session_id)
    assert state.channel == "phone" and state.consent is False and state.turns == 0
    assert line.sent and len(line.sent[0]) % 2 == 0


def test_a_form_is_filled_by_voice_and_keys_and_sent_to_the_callers_whatsapp(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    closing = _fill_to_the_end(line)
    # The form is made; the caller's own number is offered, by its last four digits only.
    assert line.call.stage == "offer" and t("phone_offer_caller", GU, digits="૨ ૩ ૪ ૫") in closing
    assert CALLER_DIGITS[2:] not in " ".join(voice.said)
    assert not account.documents  # nothing leaves before the yes
    last = line.press("1")
    assert len(account.documents) == 1 and account.documents[0]["to"] == CALLER_DIGITS
    reader = PdfReader(io.BytesIO(account.documents[0]["pdf"]))
    assert reader.is_encrypted and reader.decrypt("17041991") != 0
    assert t("phone_sent", GU, digits="૨ ૩ ૪ ૫") in last and t("send_rule_dob", GU) in last and t("phone_bye", GU) in last
    assert line.call.over and line.call.form_done
    # The desk's "which number?" question never ran: the engine went straight to the form.
    state = engine.get(line.call.session_id)
    assert state.state is AgentState.RENDER_PDF and state.delivery_stage is None
    assert not any(t("deliver_ask_mobile", GU) in said for said in voice.said)
    assert state.voice_turns == 9 and state.turns == 10  # the mobile number came by keys


def test_keys_reach_the_engine_as_typed_digits(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    asked = _fill_until_mobile(line)
    # That keys work was said in the greeting, once. It is not said again at every number.
    assert t("phone_type_digits", GU) not in asked and t("phone_keys", GU) in voice.said[0]
    heard_before = voice.heard
    state = engine.get(line.call.session_id)
    turns, voice_turns = state.turns, state.voice_turns
    assert line.press(FORM_MOBILE) == ""  # nothing happens until "#"
    reply = line.press("#")
    state = engine.get(line.call.session_id)
    assert state.pending is not None and state.pending.value == FORM_MOBILE
    assert (state.turns, state.voice_turns) == (turns + 1, voice_turns)  # a typed turn, not a voice turn
    assert voice.heard == heard_before  # speech-to-text was not asked
    assert reply  # the number is read back
    assert line.press("1")  # "1" is yes
    assert engine.get(line.call.session_id).values["mobile"] == FORM_MOBILE


def test_star_clears_the_keys_and_a_pause_ends_them(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _fill_until_mobile(line)
    line.press("123*" + FORM_MOBILE)  # a slip, then "*" to start the number again
    assert engine.get(line.call.session_id).pending is None
    before = len(voice.said)
    line.quiet(6000)  # no "#": five seconds without a key is taken as the end
    assert engine.get(line.call.session_id).pending.value == FORM_MOBILE and len(voice.said) == before + 1


def test_a_date_of_birth_can_be_typed_as_ddmmyyyy_and_two_is_no(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    line.say("રમેશભાઈ પટેલ")
    asked = line.say("હા")
    assert t("phone_type_date", GU) in asked
    line.press("17041991#")
    assert engine.get(line.call.session_id).pending.value == "1991-04-17"
    line.press("2")  # no: that is not my date of birth
    state = engine.get(line.call.session_id)
    assert state.pending is None and "dob" not in state.values
    line.press("18041991#1")
    assert engine.get(line.call.session_id).values["dob"] == "1991-04-18"


def test_a_key_during_our_words_stops_them(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(clear=lambda: cleared.append(1))
    line.press("1")  # yes to the consent, before the greeting has finished
    assert cleared == [1] and engine.get(line.call.session_id).consent is True


def test_a_hidden_number_is_asked_for_a_mobile_and_hears_it_back(phone) -> None:
    make, voice, account, engine = phone
    line = make(None)
    closing = _fill_to_the_end(line)
    assert line.call.stage == "ask_mobile" and t("phone_ask_mobile", GU) in closing
    assert t("phone_bad_mobile", GU) in line.press("12345#")  # not a mobile number
    read_back = line.press("9825012345#")
    assert t("phone_confirm_mobile", GU, digits="૯ ૮ ૨ ૫ ૦ ૧ ૨ ૩ ૪ ૫") == read_back
    assert not account.documents
    line.press("2")  # wrong: type it again
    assert line.call.stage == "ask_mobile"
    line.press("9825012345#")
    last = line.press("1")
    assert account.documents[0]["to"] == CALLER_DIGITS and t("phone_sent", GU, digits="૨ ૩ ૪ ૫") in last
    # A caller whose number we cannot see is not told "call again from the same number".
    assert not any(t("phone_call_again", GU) in said for said in voice.said)


def test_the_caller_can_choose_another_number_by_voice(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _fill_to_the_end(line)
    assert t("phone_ask_mobile", GU) in line.say("ના")
    assert "૯ ૮ ૭ ૬ ૫ ૪ ૩ ૨ ૧ ૦" in line.say("9876543210")
    line.say("હા")
    assert account.documents[0]["to"] == "919876543210"


def test_without_whatsapp_the_caller_is_told_the_truth_twice(phone, client) -> None:
    make, voice, account, engine = phone
    nothing = Notifier(client.app.state.settings, None, None)  # no way to send anything
    line = make(notify=nothing)
    assert t("phone_no_send_now", GU) in voice.said[0]  # before the first question
    closing = _fill_to_the_end(line)
    assert t("phone_cannot_send", GU) in closing and t("phone_bye", GU) in closing
    assert line.call.over and not account.documents
    everything = " ".join(voice.said)
    assert t("phone_sent", GU, digits="૨ ૩ ૪ ૫") not in everything and t("phone_offer_caller", GU, digits="૨ ૩ ૪ ૫") not in everything


def test_a_number_that_is_not_on_whatsapp_gets_one_more_try_then_the_truth(phone, client) -> None:
    make, voice, account, engine = phone
    account.result = failed("whatsapp", "not_on_whatsapp")
    line = make()
    _fill_to_the_end(line)
    again = line.press("1")
    assert t("phone_not_on_whatsapp", GU) in again and line.call.stage == "ask_mobile"
    line.press("9876543210#")
    last = line.press("1")
    assert t("phone_send_failed", GU) in last and t("phone_cannot_send", GU) in last and line.call.over


def test_the_call_ends_at_the_limit_with_a_warning_before(phone) -> None:
    make, voice, account, engine = phone
    now = [0.0]
    line = make(max_minutes=20, clock=lambda: now[0])
    line.say("હા")
    now[0] = 18 * 60 + 1  # two minutes left
    assert line.say("રમેશભાઈ પટેલ").startswith(t("phone_time_warning", GU))
    assert not line.say("હા").startswith(t("phone_time_warning", GU))  # said once
    now[0] = 20 * 60
    before = len(voice.said)
    line.quiet(40)
    assert line.call.over
    assert voice.said[before:] == [f"{t('phone_time_up', GU)} {t('phone_call_again', GU)}"]
    assert line.call.on_audio(LOUD_16K) is None and line.call.on_dtmf("1") is None  # nothing more
    assert line.call.linger_s > 0  # the socket waits for these last words


def test_silence_three_times_ends_the_call(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.quiet(9000)
    assert voice.said[-1].startswith(t("phone_still_there", GU)) and not line.call.over
    line.say(None)  # a noise: speech-to-text finds no words
    assert voice.said[-1].startswith(t("phone_not_heard", GU))
    line.quiet(9000)
    assert line.call.over and t("phone_bye_silent", GU) in voice.said[-1]
    assert engine.get(line.call.session_id).turns == 0  # silence is never an answer


def test_with_no_voice_the_call_ends_instead_of_staying_silent(phone) -> None:
    make, voice, account, engine = phone
    voice.mute = True
    line = make()
    assert line.call.over and line.sent == []


def test_after_two_misses_the_form_is_chosen_with_a_key() -> None:
    """All the real packs: the engine asks which bank, and cannot place the answer."""
    with TestClient(create_app(settings=Settings.from_env({}))) as client:
        engine, voice = client.app.state.engine, Voice()
        sid = engine.create_session(language=GU, channel="phone").session_id
        line = Line(None, voice)  # type: ignore[arg-type]
        line.call = PhoneCall(engine, None, sid, voice, line.sent.append, caller=CALLER_DIGITS)
        line.call.start()()
        line.say("હા")
        assert engine.get(sid).state is AgentState.BANK_PICK
        assert t("phone_menu", GU) not in line.say("ખબર નથી કઈ")  # the first miss: asked again in words
        menu = line.say("પેલી મોટી")  # the second miss
        assert menu.startswith(t("phone_menu", GU))
        assert t("phone_menu_option", GU, name="બેંક ઓફ બરોડા", n=1) in menu and "૨ દબાવો" in menu
        assert t("phone_menu", GU) in line.press("9")  # no such choice: the menu again
        line.press("1")
        state = engine.get(sid)
        assert state.state is not AgentState.BANK_PICK and (state.bank_code or state.form_id)


# --- the doors and the socket, with the fake provider -------------------------------------------


@pytest.fixture
def exchange(mock_packs):
    """An application with a fake telephone company attached."""
    settings = Settings.from_env({"TELEPHONY_WEBHOOK_SECRET": SECRET, "PUBLIC_BASE_URL": "https://bolo.example"})
    with TestClient(create_app(settings=settings, packs_dir=mock_packs)) as client:
        app = client.app
        fake, voice, account = FakeTelephony(SECRET), Voice(), Account()
        notifier = Notifier(settings, account, None, sleep=lambda _s: None)
        app.state.notifier = notifier
        app.state.engine.notifier = notifier
        app.state.telephony = fake
        app.state.phone_speech = voice
        desk = doors.desk(app)

        async def no_sleep(_seconds: float) -> None:
            return None

        desk.sleep = no_sleep
        desk.wait = lambda _seconds: None
        yield client, fake, voice, account


def _hit(client, fake, door: str, caller: str = CALLER, call_id: str = "c1", **extra: str):
    params = {"from": caller, "call_id": call_id, **extra}
    return client.get(f"/api/telephony/fake/{door}", params=params, headers={"X-Fake-Signature": fake.signature(params)})


def _answer(client, fake, caller: str = CALLER, call_id: str = "c1") -> tuple[str, str]:
    """(socket path with its signature, session id)."""
    response = _hit(client, fake, "answer", caller, call_id)
    assert response.status_code == 200 and response.headers["content-type"].startswith("application/json")
    url = urlsplit(response.json()["url"])
    assert (url.scheme, url.netloc) == ("wss", "bolo.example")
    return f"{url.path}?{url.query}", url.path.rsplit("/", 1)[-1]


def _agent(ws) -> None:
    """Wait until the agent has spoken: its sound arrives as a media message."""
    while True:
        if json.loads(ws.receive_text())["event"] == "media":
            return


def _speak(ws, voice: Voice, text: str) -> None:
    voice.script.append(text)
    frames = [QUIET_8K] * 25 + [LOUD_8K] * 20 + [QUIET_8K] * 60
    for frame in frames:
        ws.send_text(FakeStream.media(frame))
    _agent(ws)


def _press(ws, keys: str, *, wait: bool = True) -> None:
    for key in keys:
        ws.send_text(FakeStream.dtmf(key))
    if wait:
        _agent(ws)


def test_a_whole_call_through_the_fake_exchange(exchange, caplog) -> None:
    client, fake, voice, account = exchange
    caplog.set_level(logging.DEBUG)
    path, sid = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)  # the greeting
        for answer in ("હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા"):
            _speak(ws, voice, answer)
        _press(ws, FORM_MOBILE + "#")  # the mobile number, on the keypad
        for answer in ("હા", "હા, ફોર્મ બનાવો"):
            _speak(ws, voice, answer)
        _press(ws, "1")  # yes: send it to the number I am calling from
        with pytest.raises(WebSocketDisconnect):  # the agent says goodbye and hangs up
            while True:
                ws.receive_text()
    assert len(account.documents) == 1 and account.documents[0]["to"] == CALLER_DIGITS
    reader = PdfReader(io.BytesIO(account.documents[0]["pdf"]))
    assert reader.is_encrypted and reader.decrypt("17041991") != 0
    assert t("phone_sent", GU, digits="૨ ૩ ૪ ૫") in voice.said[-1]
    engine = client.app.state.engine
    state = engine.get(sid)
    assert state.channel == "phone" and state.state is AgentState.RENDER_PDF and state.delivery_stage is None
    assert state.values["mobile"] == FORM_MOBILE

    # Nothing about the caller's number is kept, except its hash.
    store = engine.store
    assert store.channel_session(caller_hash(CALLER_DIGITS)) is None  # the form is done: the link is dropped
    rows = store._db.execute("SELECT id, state_json FROM sessions").fetchall() + store._db.execute(
        "SELECT sender_hash, session_id FROM channel_sessions"
    ).fetchall()
    stored = json.dumps(rows, ensure_ascii=False)
    assert "9825012345" not in stored and "XXXXXXXX2345" in stored  # the delivery note is masked
    assert doors.desk(client.app).waiting == {} and doors.desk(client.app).live == set()
    # Nor is it logged: no number, no answer.
    logged = "\n".join(record.getMessage() for record in caplog.records if not record.name.startswith("httpx"))
    for private in ("9825012345", FORM_MOBILE, "રમેશભાઈ", "RAMESHBHAI", "17041991"):
        assert private not in logged


def test_the_socket_needs_our_signature(exchange) -> None:
    client, fake, voice, account = exchange
    path, sid = _answer(client, fake)
    for bad in (f"/ws/phone/{sid}?sig=1.2", f"/ws/phone/{sid}?sig=", f"/ws/phone/other?{path.split('?')[1]}"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(bad):
                pass
    # No signature on the address: the first message must carry it, or the line is closed unheard.
    with client.websocket_connect(f"/ws/phone/{sid}") as ws:
        ws.send_text(FakeStream.start())
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    with client.websocket_connect(f"/ws/phone/{sid}") as ws:
        ws.send_text(FakeStream.media(LOUD_8K))  # sound before any proof
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    assert voice.said == [] and client.app.state.engine.get(sid).turns == 0
    # Signed, but for a session that no call was answered with.
    orphan = sign_socket(SECRET, "nobody", doors.desk(client.app).now())
    with client.websocket_connect(f"/ws/phone/nobody?sig={orphan}") as ws:
        ws.send_text(FakeStream.start())
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    assert voice.said == []


def test_the_signature_may_arrive_in_the_first_message_and_works_once(exchange) -> None:
    client, fake, voice, account = exchange
    path, sid = _answer(client, fake)
    sig = path.split("sig=")[1]
    with client.websocket_connect(f"/ws/phone/{sid}") as ws:
        ws.send_text(json.dumps({"event": "connected"}))
        ws.send_text(FakeStream.start(sig=sig))
        _agent(ws)
        ws.send_text(FakeStream.stop())
    assert len(voice.said) == 1
    with client.websocket_connect(path) as ws:  # the same address again: it was used
        ws.send_text(FakeStream.start())
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()
    assert len(voice.said) == 1


def test_an_expired_address_is_refused(exchange) -> None:
    client, fake, voice, account = exchange
    path, sid = _answer(client, fake)
    desk = doors.desk(client.app)
    real = desk.now
    desk.now = lambda: real() + 600
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path):
            pass


def test_webhooks_must_be_signed(exchange) -> None:
    client, fake, voice, account = exchange
    params = {"from": CALLER, "call_id": "c1"}
    for door in ("answer", "status", "missed"):
        assert client.get(f"/api/telephony/fake/{door}", params=params).status_code == 401
        wrong = {"X-Fake-Signature": "0" * 64}
        assert client.get(f"/api/telephony/fake/{door}", params=params, headers=wrong).status_code == 401
        other = {"X-Fake-Signature": fake.signature({**params, "from": "+911111111111"})}
        assert client.post(f"/api/telephony/fake/{door}", data=params, headers=other).status_code == 401
        assert client.get(f"/api/telephony/exotel/{door}", params=params).status_code == 404  # not the provider in use
    assert _hit(client, fake, "status", status="completed").status_code == 200
    assert fake.placed == [] and voice.said == []
    client.app.state.telephony = FakeTelephony("")  # the provider has no secret: nothing gets in
    closed = client.app.state.telephony
    assert _hit(client, closed, "answer").status_code == 401


def test_no_speech_provider_means_no_call(exchange) -> None:
    client, fake, voice, account = exchange
    voice.ready = lambda language: False  # type: ignore[method-assign]
    assert _hit(client, fake, "answer").status_code == 503


def test_exotels_answer_gives_a_signed_socket_address(mock_packs) -> None:
    env = {"TELEPHONY_PROVIDER": "exotel", "TELEPHONY_WEBHOOK_SECRET": SECRET, "PUBLIC_BASE_URL": "https://bolo.example"}
    with TestClient(create_app(settings=Settings.from_env(env), packs_dir=mock_packs)) as client:
        client.app.state.phone_speech = Voice()
        assert isinstance(doors.telephony(client.app), ExotelTelephony)
        # What the Voicebot applet sends, as its documentation lists it; the secret is in the address we configured.
        params = {
            "secret": SECRET, "CallSid": "abc123", "CallFrom": "09825012345", "CallTo": "07912345678",
            "Direction": "incoming", "From": "09825012345", "To": "07912345678",
        }
        response = client.get("/api/telephony/exotel/answer", params=params)
        assert response.status_code == 200 and response.headers["content-type"].startswith("application/json")
        url = urlsplit(response.json()["url"])
        assert url.scheme == "wss" and url.netloc == "bolo.example" and url.path.startswith("/ws/phone/")
        assert len(url.query) <= 256 and url.query.count("=") <= 3  # Exotel's limits on the address's parameters
        sid = url.path.rsplit("/", 1)[-1]
        assert client.app.state.engine.get(sid).channel == "phone"
        assert doors.desk(client.app).waiting[sid].caller == CALLER_DIGITS
        assert CALLER_DIGITS[2:] not in response.text and SECRET not in response.text


# --- coming back ----------------------------------------------------------------------------------


def test_a_dropped_call_is_continued_by_the_callers_number(exchange) -> None:
    client, fake, voice, account = exchange
    engine = client.app.state.engine
    path, first = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        _speak(ws, voice, "હા")
        _speak(ws, voice, "રમેશભાઈ પટેલ")
        _speak(ws, voice, "હા")
    # The line dropped. The same number calls again.
    assert engine.store.channel_session(caller_hash(CALLER_DIGITS)) == first
    question = engine.get(first).last_agent_text
    path, second = _answer(client, fake, call_id="c2")
    assert second == first
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        assert voice.said[-1] == t("phone_resume_ask", GU)
        _press(ws, "1")  # continue
        assert voice.said[-1] == f"{t('phone_resume_go', GU)} {question}"
        _press(ws, "17041991#")
        ws.send_text(FakeStream.stop())
    state = engine.get(first)
    assert state.values["full_name"] and state.pending is not None and state.pending.value == "1991-04-17"
    # Another number is another person: a new form.
    _, stranger = _answer(client, fake, caller="+919000000001", call_id="c3")
    assert stranger != first


def test_start_again_erases_the_old_answers(exchange) -> None:
    client, fake, voice, account = exchange
    engine = client.app.state.engine
    path, first = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        _speak(ws, voice, "હા")
        _speak(ws, voice, "રમેશભાઈ પટેલ")
    path, same = _answer(client, fake, call_id="c2")
    assert same == first
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        _speak(ws, voice, "ના")  # start again, said aloud
        assert t("phone_intro", GU, minutes=20) in voice.said[-1]
        ws.send_text(FakeStream.stop())
    assert engine.store.get(first) is None
    fresh = engine.store.channel_session(caller_hash(CALLER_DIGITS))
    assert fresh and fresh != first and engine.get(fresh).consent is False


def test_a_caller_who_only_heard_the_greeting_starts_fresh_and_a_hidden_number_is_never_resumed(exchange) -> None:
    client, fake, voice, account = exchange
    path, first = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
    _, second = _answer(client, fake, call_id="c2")
    assert second != first  # no consent was given: nothing to continue
    _, hidden_a = _answer(client, fake, caller="", call_id="c3")
    _, hidden_b = _answer(client, fake, caller="anonymous", call_id="c4")
    assert hidden_a != hidden_b
    store = client.app.state.engine.store
    assert store._db.execute("SELECT COUNT(*) FROM channel_sessions").fetchone()[0] == 1  # only the known caller


def test_two_calls_at_once_from_one_number_are_two_conversations(exchange) -> None:
    client, fake, voice, account = exchange
    path, first = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        _speak(ws, voice, "હા")
        _, second = _answer(client, fake, call_id="c2")  # while the first is on the line
        assert second != first


def test_a_finished_form_is_not_offered_again(exchange) -> None:
    client, fake, voice, account = exchange
    engine = client.app.state.engine
    path, first = _answer(client, fake)
    with client.websocket_connect(path) as ws:
        ws.send_text(FakeStream.start())
        _agent(ws)
        for answer in ("હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"):
            _speak(ws, voice, answer)
        # The caller hangs up before saying where to send it.
    _, second = _answer(client, fake, call_id="c2")
    assert second != first and engine.get(second).consent is False


# --- the missed call ------------------------------------------------------------------------------


def test_a_missed_call_is_called_back_once(exchange) -> None:
    client, fake, voice, account = exchange
    assert _hit(client, fake, "missed", call_id="m1").status_code == 200
    assert fake.placed == [CALLER]  # the number in E.164, to the provider only
    assert _hit(client, fake, "missed", call_id="m1").status_code == 200  # the provider repeats the webhook
    assert fake.placed == [CALLER]
    # The callback then arrives like any call, and the caller's session is found by the same hash.
    path, sid = _answer(client, fake, call_id="out-1")
    assert client.app.state.engine.get(sid).channel == "phone"


def test_the_daily_limit_and_the_five_call_rule(exchange) -> None:
    client, fake, voice, account = exchange
    limiter = doors.desk(client.app).limiter
    assert limiter.daily_limit == 3 and limiter.max_calls == 5  # PHONE_CALLBACK_DAILY_LIMIT's default
    for n in range(5):
        assert _hit(client, fake, "missed", call_id=f"m{n}").status_code == 200
    assert fake.placed == [CALLER] * 3  # three callbacks a day, then none
    # A number that rings more than five times in a day is not called back again that day,
    # even with a limit that would allow it.
    limiter.daily_limit = 100
    other = "+919000000002"
    for n in range(9):
        assert _hit(client, fake, "missed", caller=other, call_id=f"x{n}").status_code == 200
    assert fake.placed.count(other) == 5
    # Only hashes and counts are kept.
    rows = json.dumps(limiter._rows, default=str)
    assert "9825012345" not in rows and "9000000002" not in rows
    assert set(limiter._rows) == {caller_hash(CALLER_DIGITS), caller_hash("919000000002")}


def test_no_callback_to_a_hidden_number_or_without_credentials(exchange) -> None:
    client, fake, voice, account = exchange
    for n, caller in enumerate(("", "anonymous", "02642123456", "+14155550123")):
        assert _hit(client, fake, "missed", caller=caller, call_id=f"h{n}").status_code == 200
    assert fake.placed == []
    client.app.state.telephony = unable = FakeTelephony(SECRET, can_call=False)
    assert _hit(client, unable, "missed", call_id="n1").status_code == 200
    assert unable.placed == [] and doors.desk(client.app).limiter._rows == {}


def test_a_callback_that_fails_does_not_use_up_the_day(exchange) -> None:
    client, fake, voice, account = exchange
    from app.telephony.base import PlacedCall

    client.app.state.telephony = failing = FakeTelephony(SECRET, on_call=lambda to: PlacedCall(False, "http_500"))
    for n in range(4):
        assert _hit(client, failing, "missed", call_id=f"f{n}").status_code == 200
    assert len(failing.placed) == 4  # each was tried: none of them rang
    assert doors.desk(client.app).limiter._rows[caller_hash(CALLER_DIGITS)][2] == 0


def test_the_callback_waits_a_few_seconds_first(exchange) -> None:
    client, fake, voice, account = exchange
    waits: list[float] = []
    doors.desk(client.app).wait = waits.append
    _hit(client, fake, "missed", call_id="w1")
    assert waits == [doors.CALLBACK_DELAY_S] and 0 < doors.CALLBACK_DELAY_S <= 30


# --- talking over the agent, and not saying everything twice -----------------------------------

LONG_WORDS = b"\x00\x00" * (16000 * 3)  # three seconds of our own speech, so there is time to cut in
ECHO_16K = struct.pack("<320h", *([1000] * 8 + [-1000] * 8) * 20)  # loud enough to be speech, not enough to be a caller


def _long_voiced(voice: Voice) -> None:
    """Make the fake voice answer with three seconds of sound instead of ten milliseconds."""
    said = voice.said

    def synthesize(text: str, language: str) -> bytes | None:
        said.append(text)
        return LONG_WORDS

    voice.synthesize = synthesize  # type: ignore[method-assign]


def _talk_over(line: Line, frame: bytes, ms: int) -> None:
    for _ in range(ms // 20):
        job = line.call.on_audio(frame)
        if job is not None:
            job()


def test_a_caller_who_talks_over_the_agent_is_heard_when_barge_in_is_on(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    _long_voiced(voice)
    line.say("હા")  # a new question, now three seconds long
    assert line.call.linger_s > 1.5  # the agent is still talking

    _talk_over(line, LOUD_16K, 2000)

    assert cleared, "what was still queued should have been dropped"
    assert line.call.linger_s == 0.0, "the agent should have stopped talking"


def test_the_agent_is_not_interrupted_by_voice_unless_it_is_asked_for(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(clear=lambda: cleared.append(1))  # barge_in defaults to off
    _long_voiced(voice)
    line.say("હા")
    _talk_over(line, LOUD_16K, 2000)

    assert not cleared and line.call.linger_s > 0.0


def test_the_agent_hearing_its_own_voice_back_does_not_interrupt_itself(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    _long_voiced(voice)
    line.say("હા")
    # A phone on speakerphone: our own words come back through its microphone.
    _talk_over(line, ECHO_16K, 2500)

    assert not cleared and line.call.linger_s > 0.0


def test_the_opening_words_of_a_question_are_always_heard_out(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    _long_voiced(voice)
    line.say("હા")
    _talk_over(line, LOUD_16K, 600)  # shouting from the first moment

    assert not cleared, "the question must be understood before it can be cut off"


def test_a_missed_word_does_not_play_a_whole_readback_again(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")  # consent given: before that, nothing is shortened
    line.call._prompt = (
        "તમારું નામ રમેશભાઈ પટેલ છે. જન્મ તારીખ સત્તર એપ્રિલ ઓગણીસસો એકાણું છે. "
        "જાતિ પુરુષ છે. મોબાઈલ નંબર નવ આઠ સાત છ પાંચ ચાર ત્રણ બે એક શૂન્ય છે. આ બધું સાચું છે?"
    )
    again = line.call._re_ask()

    assert again.endswith("આ બધું સાચું છે?"), "the question itself must be asked again"
    assert len(_sentences(again)) == 2, "the readback is cut to its end"
    assert "રમેશભાઈ" not in again, "what was already heard is not said twice"


def test_a_short_question_is_asked_again_in_full(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    line.call._prompt = "તમારું નામ શું છે?"

    assert line.call._re_ask() == "તમારું નામ શું છે?"


def test_the_consent_question_is_never_shortened(phone) -> None:
    """It names what the details are used for. That is the question, not a preamble."""
    make, voice, account, engine = phone
    line = make()
    assert engine.get(line.call.session_id).consent is False
    line.call._prompt = t("consent_ask", GU)

    assert len(_sentences(t("consent_ask", GU))) > 2, "the fixture must be long enough to be cut"
    assert line.call._re_ask() == t("consent_ask", GU)


def test_a_key_menu_is_read_again_in_full_because_the_options_are_the_question(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.call._menu = ["એક", "બે", "ત્રણ"]
    line.call._prompt = (
        "કઈ બેંક? એક દબાવો સ્ટેટ બેંક માટે. બે દબાવો બેંક ઓફ બરોડા માટે. "
        "ત્રણ દબાવો પંજાબ નેશનલ બેંક માટે. હવે નંબર દબાવો."
    )

    assert line.call._re_ask() == line.call._prompt


# --- a call that does not make the caller wait ------------------------------------------------
#
# Found on a live call: a reply was made whole before its first word was played (17 seconds of
# silence once), the caller could not answer until every option had been said, and ten digits
# were asked for though the caller's own number was known.


def test_a_reply_is_cut_so_its_first_piece_is_one_sentence() -> None:
    text = "ભલે. જાતિ: પુરુષ. " + "આ એક લાંબું વાક્ય છે. " * 30 + "મોબાઇલ નંબર કહો."
    pieces = phone_channel._stream_pieces(text)
    assert pieces[0] == "ભલે."  # the quickest thing to make is said first
    assert " ".join(pieces) == " ".join(text.split())  # nothing lost, nothing said twice
    assert len(pieces[1]) <= 160 and all(len(piece) <= phone_channel.SPEECH_PIECE_CHARS for piece in pieces)
    assert phone_channel._stream_pieces("મોબાઇલ નંબર કહો.") == ["મોબાઇલ નંબર કહો."]


def test_each_piece_of_a_reply_goes_out_as_soon_as_it_is_made(phone, monkeypatch) -> None:
    monkeypatch.undo()  # the real way of speaking, piece by piece
    make, voice, account, engine = phone
    order: list[str] = []
    made = voice.synthesize

    def synthesize(text: str, language: str) -> bytes | None:
        order.append(f"made {len(order) // 2}")
        return made(text, language)

    voice.synthesize = synthesize  # type: ignore[method-assign]
    line = Line(None, voice)  # type: ignore[arg-type]
    sid = engine.create_session(language=GU, channel="phone").session_id
    line.call = PhoneCall(engine, None, sid, voice, lambda pcm: (order.append(f"sent {len(order) // 2}"), line.sent.append(pcm)))
    line.call.start()()
    assert voice.said[0] == "નમસ્તે, હું બોલો સેવા." and len(voice.said) > 1
    # Made, sent, made, sent: never "all made, then all sent".
    assert order == [word for i in range(len(voice.said)) for word in (f"made {i}", f"sent {i}")]
    assert line.call.linger_s > 0


def test_a_caller_who_answers_while_the_rest_of_a_reply_is_being_made_is_heard(phone, monkeypatch) -> None:
    monkeypatch.undo()
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    line.say("હા")
    sent_before, heard_before = len(line.sent), voice.heard

    def synthesize(text: str, language: str) -> bytes | None:
        voice.said.append(text)
        if not text.startswith("એક"):
            # The first sentence is playing; the rest is still being made. The caller answers now.
            for _ in range(100):
                line.call.overheard(LOUD_16K)
        return LONG_WORDS

    voice.synthesize = synthesize  # type: ignore[method-assign]
    voice.script.append("પુરુષ")
    line.call._say("એક. બે. ત્રણ.")
    assert cleared and len(line.sent) == sent_before + 1  # "one" went out; the rest never did
    assert line.quiet(1500) and voice.heard == heard_before + 1  # and what they said is taken as the answer


def test_a_key_stops_a_reply_that_is_still_being_made(phone, monkeypatch) -> None:
    monkeypatch.undo()
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(clear=lambda: cleared.append(1))  # barge-in by voice is off; a key always works
    sent_before = len(line.sent)

    def synthesize(text: str, language: str) -> bytes | None:
        if not text.startswith("એક"):
            line.call.hush()
        return LONG_WORDS

    voice.synthesize = synthesize  # type: ignore[method-assign]
    line.call._say("એક. બે. ત્રણ.")
    assert cleared and len(line.sent) == sent_before + 1 and line.call.linger_s == 0.0


def _until_the_mobile_question(line: Line) -> str:
    for answer in ("હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ"):
        line.say(answer)
    return line.say("હા")


def test_the_callers_own_number_is_offered_for_the_form(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    asked = _until_the_mobile_question(line)
    assert line.call.stage == "own_number" and t("phone_own_number", GU, digits="૨ ૩ ૪ ૫") in asked
    assert CALLER_DIGITS[2:] not in " ".join(voice.said)  # only its last four digits are ever said
    assert "mobile" not in engine.get(line.call.session_id).values  # nothing is written before the yes
    after = line.press("1")
    state = engine.get(line.call.session_id)
    assert state.values["mobile"] == CALLER_DIGITS[-10:] and state.pending is None
    assert t("confirm_digits", GU, digits="").split(":")[0] not in after  # not read back digit by digit as well
    assert line.call.stage == "talk"


def test_no_to_the_own_number_asks_the_forms_question(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _until_the_mobile_question(line)
    asked = line.say("ના")
    assert line.call.stage == "talk" and "મોબાઇલ" in asked and "mobile" not in engine.get(line.call.session_id).values
    line.press(FORM_MOBILE + "#")
    assert engine.get(line.call.session_id).pending.value == FORM_MOBILE


def test_another_number_may_be_said_instead_of_yes_or_no(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _until_the_mobile_question(line)
    read_back = line.say("9876543210")
    assert engine.get(line.call.session_id).pending.value == "9876543210"
    assert "૯ ૮ ૭ ૬ ૫, ૪ ૩ ૨ ૧ ૦" in read_back  # in two halves, with a pause between


def test_a_hidden_number_is_never_offered(phone) -> None:
    make, voice, account, engine = phone
    line = make(None)
    asked = _until_the_mobile_question(line)
    assert line.call.stage == "talk" and t("phone_own_number", GU, digits="").split(",")[0] not in asked


def test_a_value_agreed_to_alone_is_not_read_out_again_at_the_end(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _until_the_mobile_question(line)
    after = line.press("1")
    lead = t("read_back", GU, items="").split(":")[0]
    assert lead not in after and lead not in " ".join(voice.said)
    assert engine.get(line.call.session_id).state is AgentState.FINAL_CONFIRM


def test_wait_holds_the_line_without_counting_the_silence(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    line.say("રમેશભાઈ પટેલ")
    question = line.say("હા")  # the date of birth
    turns = engine.get(line.call.session_id).turns
    assert t("phone_holding", GU) in line.say("એક મિનિટ")
    before = len(voice.said)
    assert not line.quiet(30000) and len(voice.said) == before  # half a minute: not a word, not a strike
    assert engine.get(line.call.session_id).turns == turns  # the engine never heard "one minute" as an answer
    again = line.say("મળી ગયું")
    assert "જન્મ તારીખ" in again and "જન્મ તારીખ" in question  # "found it" is not a date: the question again
    line.say("17 એપ્રિલ 1991")
    assert engine.get(line.call.session_id).pending.value == "1991-04-17"


def test_a_long_answer_with_minute_in_it_is_an_answer(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    assert not line.call._asks_to_wait("મારું ઘર સ્ટેશનથી એક મિનિટ દૂર આવેલું છે ભાઈ")
    assert line.call._asks_to_wait("એક મિનિટ ઊભા રહો")
    line.call._holds = phone_channel.MAX_HOLDS
    assert not line.call._asks_to_wait("એક મિનિટ")  # a held line costs money: not without end


def test_go_back_opens_the_box_answered_last(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    line.say("રમેશભાઈ પટેલ")
    line.say("હા")  # the name is written; the date of birth is asked
    assert engine.get(line.call.session_id).values.get("full_name")
    line.say("પાછા")
    state = engine.get(line.call.session_id)
    assert "full_name" not in state.values and "dob" not in state.values
    line.say("મહેશભાઈ પટેલ")
    assert engine.get(line.call.session_id).pending.field_id == "full_name"


def test_a_language_named_at_the_greeting_starts_the_call_again_in_it(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    assert t("phone_other_language", GU) in voice.said[0]
    again = line.say("હિન્દી")
    state = engine.get(line.call.session_id)
    assert state.language is Language.HI and state.consent is False and state.turns == 0
    assert t("phone_intro", Language.HI, minutes=20) in again and t("consent_ask", Language.HI) in again
    assert t("phone_other_language", Language.HI) not in again
    line.say("हाँ")
    assert engine.get(line.call.session_id).consent is True


def test_a_language_named_later_is_left_to_the_engine(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    assert line.call._language_asked("હિન્દી") is None


def test_the_caller_is_told_once_when_few_questions_are_left(phone) -> None:
    make, voice, account, engine = phone
    line = make()

    class Reply:
        agent_text = "ભલે. જાતિ: પુરુષ. મોબાઇલ નંબર કહો."
        needs_confirm = False
        state = AgentState.FILLING

        def __init__(self, filled: int, required: int) -> None:
            self.progress = type("P", (), {"filled": filled, "required": required})()

    assert line.call._with_what_is_left(Reply(1, 4)) == Reply.agent_text  # a short form: nothing to say
    assert line.call._with_what_is_left(Reply(2, 9)) == Reply.agent_text  # seven left: not yet
    said = line.call._with_what_is_left(Reply(6, 9))
    assert said == f"ભલે. જાતિ: પુરુષ. {t('phone_left_3', GU)} મોબાઇલ નંબર કહો."  # before the question, not after
    assert line.call._with_what_is_left(Reply(7, 9)) == Reply.agent_text  # once


def test_numbers_are_said_in_groups_on_a_call_and_unchanged_on_a_screen() -> None:
    from app.agent.confirm import confirmation_text
    from app.forms.models import FieldDef, FieldType

    mobile = FieldDef.model_construct(id="mobile", type=FieldType.MOBILE_IN)
    account_no = FieldDef.model_construct(id="account_no", type=FieldType.TEXT)
    house = FieldDef.model_construct(id="house_no", type=FieldType.TEXT)
    assert "૯ ૮ ૭ ૬ ૫, ૪ ૩ ૨ ૧ ૦" in confirmation_text(mobile, "9876543210", GU, heard_only=True)
    assert "૯ ૮ ૭ ૬ ૫ ૪ ૩ ૨ ૧ ૦" in confirmation_text(mobile, "9876543210", GU)
    assert "૧ ૨ ૩ ૪, ૫ ૬ ૭ ૮, ૯ ૦ ૧ ૨" in confirmation_text(account_no, "123456789012", GU, heard_only=True)
    assert "123456789012" in confirmation_text(account_no, "123456789012", GU)
    assert "42" in confirmation_text(house, "42", GU, heard_only=True)  # a short number is said as a number


def test_first_and_last_name_said_together_fill_both_boxes() -> None:
    from app.agent.handlers.answer import _first_and_last
    from app.forms.models import FieldDef, FieldType

    def box(field_id: str) -> FieldDef:
        return FieldDef.model_construct(id=field_id, type=FieldType.NAME)

    first, last = box("applicant_first_name"), box("applicant_last_name")
    assert _first_and_last(first, "મારું નામ રમેશ પટેલ છે", [last]) == ("રમેશ", [("applicant_last_name", "પટેલ")])
    assert _first_and_last(first, "રમેશ", [last]) == ("રમેશ", [])
    # Three words: the middle one may be a father's name. Left as it was.
    assert _first_and_last(first, "રમેશ મહેશભાઈ પટેલ", [last])[1] == []
    # Another person's surname, or no surname box coming: nothing is split.
    assert _first_and_last(first, "રમેશ પટેલ", [box("father_last_name")])[1] == []
    assert _first_and_last(box("full_name"), "રમેશ પટેલ", [last])[1] == []


def test_speech_with_its_natural_dips_still_interrupts(phone) -> None:
    """The first live call: a caller answered over the options and was not heard, because
    one quiet moment between two syllables started the count again."""
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    _long_voiced(voice)
    line.say("હા")
    _talk_over(line, QUIET_16K, 1300)  # the opening words are heard out
    for _ in range(6):  # "પ-રિ-ણી-ત": 80 ms of voice, 60 ms of nearly nothing, again and again
        _talk_over(line, LOUD_16K, 80)
        _talk_over(line, QUIET_16K, 60)
    assert cleared and line.call.linger_s == 0.0


def test_a_cough_does_not_interrupt(phone) -> None:
    make, voice, account, engine = phone
    cleared: list[int] = []
    line = make(barge_in=True, clear=lambda: cleared.append(1))
    _long_voiced(voice)
    line.say("હા")
    _talk_over(line, QUIET_16K, 1300)
    _talk_over(line, LOUD_16K, 160)  # one short loud sound
    _talk_over(line, QUIET_16K, 400)
    _talk_over(line, LOUD_16K, 160)  # and, later, another
    assert not cleared and line.call.linger_s > 0.0


def test_english_can_be_asked_for_at_the_greeting(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    assert "ઇંગ્લિશ" in voice.said[0]
    again = line.say("ઇંગ્લિશ")
    assert engine.get(line.call.session_id).language is Language.EN
    assert t("phone_intro", Language.EN, minutes=20) in again


def test_the_greeting_is_made_ready_before_a_call(phone) -> None:
    """The first live call with spoken pieces: "hello, I am Bolo Seva", a pause while the next
    piece was made, then the rest. Made beforehand, the pieces are there when the call comes."""
    make, voice, account, engine = phone
    text = phone_channel.greeting_text(engine, GU, can_send=True, talk_over=True, minutes=20)
    assert t("phone_talk_over", GU) in text and t("phone_no_send_now", GU) not in text
    pieces = phone_channel._stream_pieces(text)
    assert phone_channel.make_ready(voice, text, GU.value) == len(pieces) and voice.said == pieces
    # The first two pieces are one sentence each: there is never a long wait behind a short sentence.
    assert pieces[0] == "નમસ્તે, હું બોલો સેવા." and len(_sentences(pieces[1])) == 1
    voice.mute = True
    assert phone_channel.make_ready(voice, text, GU.value) == 0  # no voice: nothing made, nothing raised


def test_a_name_is_read_back_with_its_spelling_on_a_call(phone) -> None:
    """Asked after a live call: "RAMESHBHAI (રમેશભાઈ)" is heard as the name said twice."""
    from app.language.spelling import spell, spoken_letters

    assert spoken_letters("RAMESH PATEL", "gu-IN") == "આર એ એમ ઈ એસ એચ, પી એ ટી ઈ એલ"
    assert spoken_letters("RAM", "hi-IN") == "आर ए एम" and spoken_letters("RAM", "en-IN") == "R A M"
    assert spoken_letters("VIJAY", "mr-IN").split()[0] == "व्ही"  # Marathi's own name for V
    # What we say is what we understand when it is said back: every letter, in every language.
    for language in ("gu-IN", "hi-IN", "mr-IN", "en-IN"):
        assert spell(spoken_letters("ABCDEFGHIJKLMNOPQRSTUVWXYZ", language)) == "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    read_back = line.say("રમેશભાઈ પટેલ")
    assert "રમેશભાઈ પટેલ. સ્પેલિંગ: આર એ એમ ઈ એસ એચ બી એચ એ આઈ, પી એ ટી ઈ એલ. બરાબર?" in read_back
    assert "RAMESHBHAI" not in read_back
    line.say("હા")
    assert engine.get(line.call.session_id).values["full_name"] == "RAMESHBHAI PATEL"


def test_on_a_screen_a_name_is_read_back_as_before() -> None:
    from app.agent.confirm import confirmation_text
    from app.forms.models import FieldDef, FieldType

    name = FieldDef.model_construct(id="full_name", type=FieldType.NAME)
    assert confirmation_text(name, "RAMESH", GU, "રમેશ") == t("confirm_name", GU, value="RAMESH (રમેશ)")


# --- an email address on a call ---------------------------------------------------------------
#
# Reported after a live call: "@gmail.com" was never understood. The form's email box had its
# own, older reader; the good one was used only for "where shall I send the form".


def test_the_forms_email_box_reads_what_speech_to_text_writes() -> None:
    from app.agent.extract import extract
    from app.forms.models import FieldDef, FieldType

    box = FieldDef.model_construct(id="email", type=FieldType.TEXT, options=None, label=None)
    for heard, address in (
        ("મારું ઈમેલ રમેશ પટેલ 123@gmail.com છે.", "RAMESHPATEL123@GMAIL.COM"),
        ("રમેશ dot પટેલ @ gmail.com.", "RAMESH.PATEL@GMAIL.COM"),
        ("મહેશ_પટેલ @ the rate outlook.com.", "MAHESH_PATEL@OUTLOOK.COM"),
        ("રમેશ પટેલ 1238 the rate gmail.com", "RAMESHPATEL123@GMAIL.COM"),  # "at the rate" heard as "8 the rate"
        ("રમેશ એક બે ત્રણ એટ ધ રેટ જીમેલ ડોટ કોમ", "RAMESH123@GMAIL.COM"),
        ("ramesh dot patel at gmail dot com", "RAMESH.PATEL@GMAIL.COM"),
    ):
        got = extract(box, heard)
        assert got.ok and got.value == address, (heard, got)
    assert not extract(box, "મને ખબર નથી").ok


def test_the_two_halves_of_an_address() -> None:
    from app.language.email_speech import join_address, spoken_email, spoken_local_part, spoken_mail_host

    assert spoken_local_part("રમેશ પટેલ એક બે ત્રણ") == "rameshpatel123"
    assert spoken_local_part("મારું ઈમેલ રમેશ ડોટ પટેલ છે") == "ramesh.patel"
    assert spoken_local_part("ramesh 99 at gmail dot com") == "ramesh99"  # more was said: the first half of it
    assert spoken_local_part("ડોટ") is None
    assert spoken_mail_host("જીમેલ") == "gmail.com" and spoken_mail_host("yahoo") == "yahoo.com"
    assert spoken_mail_host("યાહૂ ડોટ કો ડોટ ઇન") == "yahoo.co.in"
    assert spoken_mail_host("એટ ધ રેટ જીમેલ ડોટ કોમ") == "gmail.com"
    assert spoken_mail_host("ખબર નથી") is None
    assert join_address("rameshpatel123", "gmail.com") == "rameshpatel123@gmail.com"
    assert spoken_email("RAM12@GMAIL.COM", "gu-IN") == "આર એ એમ ૧ ૨, એટ ધ રેટ, જીમેલ ડોટ કોમ"
    assert spoken_email("a.b@yahoo.co.in", "en-IN") == "A dot B, at, yahoo dot co dot in"


def _call_at_the_email_question(phone, engine_reply: str = "ઈમેલ સરનામું કહો."):
    """A call whose engine asks for the email address, whatever is said."""
    make, voice, account, engine = phone
    line = make()
    line.say("હા")

    class Reply:
        language = GU
        state = AgentState.FILLING
        current_field = "email"
        agent_text = engine_reply
        progress = None

        def __init__(self, understood: bool) -> None:
            self.needs_confirm = understood  # an address it could read is read back for a yes

    turns: list[str] = []

    def run_turn(session_id, text, audio, source):
        turns.append(text)
        return Reply("@" in text)

    engine_run, engine.run_turn = engine.run_turn, run_turn
    return line, voice, turns, lambda: setattr(engine, "run_turn", engine_run)


def test_an_address_not_understood_whole_is_asked_for_in_two_halves(phone) -> None:
    line, voice, turns, restore = _call_at_the_email_question(phone)
    try:
        asked = line.say("ઈમેલ ઉમેરો")  # the engine asks for the address: its own question, the first time
        assert "ઈમેલ સરનામું કહો." in asked and line.call.stage == "talk"
        asked = line.say("કંઈક ન સમજાય એવું")  # not understood: the engine asks again
        assert line.call.stage == "email_name" and t("phone_email_name", GU) in asked
        asked = line.say("રમેશ પટેલ એક બે ત્રણ")
        assert line.call.stage == "email_host" and t("phone_email_host", GU) in asked
        before = len(turns)
        line.say("હા")  # it is Gmail
        assert turns[before:] == ["rameshpatel123@gmail.com"] and line.call.stage == "talk"
        assert line.call._email_local is None  # not kept once it is used
    finally:
        restore()


def test_another_mail_service_is_named_and_a_key_says_gmail(phone) -> None:
    line, voice, turns, restore = _call_at_the_email_question(phone)
    try:
        line.say("ઈમેલ ઉમેરો")
        line.say("ન સમજાયું")
        line.say("સીતા શાહ")
        line.say("યાહૂ")
        assert turns[-1] == "sitashah@yahoo.com"
        line.call._email_halves = 0
        line.call._email_asked = 1
        line.say("ફરી ન સમજાયું")
        line.say("મહેશ")
        line.press("1")
        assert turns[-1] == "mahesh@gmail.com"
    finally:
        restore()


def test_the_whole_address_said_at_the_first_half_is_taken(phone) -> None:
    line, voice, turns, restore = _call_at_the_email_question(phone)
    try:
        line.say("ઈમેલ ઉમેરો")
        line.say("ન સમજાયું")
        line.say("રમેશ 99 @ gmail.com")
        assert turns[-1] == "ramesh99@gmail.com" and line.call.stage == "talk"
    finally:
        restore()


def test_two_halves_not_understood_either_go_back_to_the_engine(phone) -> None:
    line, voice, turns, restore = _call_at_the_email_question(phone)
    try:
        line.say("ઈમેલ ઉમેરો")
        line.say("ન સમજાયું")
        again = line.say("ડોટ")
        assert t("phone_email_again", GU) in again and line.call.stage == "email_name"
        line.say("ડોટ")
        assert turns[-1] == "ડોટ"  # the engine hears it, and offers to leave the box for later
    finally:
        restore()


def test_an_email_address_is_read_back_by_its_letters_on_a_call() -> None:
    from app.agent.confirm import confirmation_text
    from app.forms.models import FieldDef, FieldType

    box = FieldDef.model_construct(id="email", type=FieldType.TEXT)
    said = confirmation_text(box, "RAM12@GMAIL.COM", GU, heard_only=True)
    assert said == t("confirm_email_spoken", GU, address="આર એ એમ ૧ ૨, એટ ધ રેટ, જીમેલ ડોટ કોમ")
    assert "RAM12@GMAIL.COM" in confirmation_text(box, "RAM12@GMAIL.COM", GU)  # on a screen: as it is written


def test_the_greeting_says_how_to_go_back(phone) -> None:
    make, voice, account, engine = phone
    make()
    assert t("phone_back_hint", GU) in voice.said[0]


# --- found in the recording of a 13-minute live call (9 December 2026) ------------------------


def test_what_the_recording_showed_about_words() -> None:
    from app.agent.yesno import YesNo, read_yes_no
    from app.channels.phone import _for_voice
    from app.language.email_speech import parse_spoken_email
    from app.language.translit import to_latin_caps

    assert to_latin_caps("પ્રજ્ઞેશ") == "PRAGNESH"  # was PRAJNESH
    assert read_yes_no("હા વાંધો નહીં") is YesNo.YES  # was written into the address box
    assert read_yes_no("ના") is YesNo.NO and read_yes_no("વાંધો છે") is YesNo.UNCLEAR
    assert parse_spoken_email("પ્રજ્ઞેશ એટ ધ રેટ જીમેલ ડોટ કોમ") == "pragnesh@gmail.com"
    assert parse_spoken_email("પી આર એ જી એન ઈ એસ એચ એટ ધ રેટ જીમેલ ડોટ કોમ") == "pragnesh@gmail.com"
    assert _for_voice("શહેર RAJKOT, GUJARAT. SMS, SBIN0001234") == "શહેર Rajkot, Gujarat. SMS, SBIN0001234"


def test_say_it_again_repeats_the_question_and_is_not_an_answer(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    asked = line.say("હા")
    turns: list[str] = []
    run, engine.run_turn = engine.run_turn, lambda *a, **k: turns.append(a[1]) or run(*a, **k)
    try:
        again = line.say("ફરીથી બોલો")
    finally:
        engine.run_turn = run
    assert not turns and again and again in asked


def test_go_back_in_a_sentence_needs_the_word_question(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    call = line.call
    call._asked = ["a", "b"]
    words: list[str] = []
    for said in ("પાછળનો સવાલ પાછો પૂછો", "પહેલો સવાલ શું હતો", "હનુમાન મંદિર પાછળ સ્ટેશન રોડ રાજકોટ"):
        text = " ".join(__import__("app.language.normalize", fromlist=["tokens"]).tokens(said))
        long = len(text.split()) > 3
        asks = any(w in text for w in ("સવાલ", "પ્રશ્ન"))
        words.append("back" if (not long or asks) else "answer")
    assert words == ["back", "back", "answer"]
    assert call._back_to("હનુમાન મંદિર પાછળ સ્ટેશન રોડ રાજકોટ") is None


def test_the_caller_is_not_left_in_silence_while_the_form_is_made_and_sent(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    _fill_to_the_end(line)
    assert any(t("phone_making", GU) in said for said in voice.said)
    sent = line.press("1")
    assert t("phone_sending", GU) in sent


def test_the_ways_a_caller_asks_to_hear_again_or_to_change_the_answer_before(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    _fill_until_mobile(line)
    call = line.call
    assert len(call._asked) >= 2
    for said in ("પાછું બોલો", "રિપીટ કરો", "ફરીથી કહો", "સંભળાયું નહીં"):
        assert call._asks_again(said), said
    call._expects_yes_no = False
    for said in ("પાછા", "આની પહેલાનું શું હતું", "પહેલાનું બદલવું છે", "બદલવું છે", "આગળનો જવાબ સુધારવો છે", "ભૂલ થઈ"):
        asked = call._back_to(said)
        assert asked and asked.endswith(t("phone_change_word", GU)), said
    for said in ("હનુમાન મંદિર પાછળ સ્ટેશન રોડ રાજકોટ", "રમેશભાઈ પટેલ", "હા"):
        assert call._back_to(said) is None and not call._asks_again(said), said
    call._expects_yes_no = True  # a value is being read back
    assert call._back_to("બદલવું છે") == t("no", GU)


def test_a_piece_with_no_words_is_not_sent_to_the_voice(phone, monkeypatch) -> None:
    """Both voice services refuse "?" alone; on a live call that ended the call."""
    monkeypatch.undo()
    from app.agent.intents import IntentKind, detect_intent

    make, voice, account, engine = phone
    line = make()
    before = len(voice.said)
    line.call._say("દેશ: ભારત. ? — . બરાબર?", remember=False)
    said = voice.said[before:]
    assert said and all(any(ch.isalnum() for ch in piece) for piece in said) and not line.call.over
    assert detect_intent("શું?", [], answering=True).kind is IntentKind.REPEAT


def test_which_box_says_the_names_and_a_choice_is_said_without_its_examples(phone) -> None:
    from app.agent.confirm import heard_choice
    from app.forms.models import FieldDef, FieldType

    choice = FieldDef.model_construct(id="occupation", type=FieldType.ENUM)
    assert heard_choice(choice, "વ્યાવસાયિક (ડૉક્ટર, વકીલ)") == "વ્યાવસાયિક"
    make, voice, account, engine = phone
    line = make()
    line.say("હા")
    _fill_until_mobile(line)
    session = engine.get(line.call.session_id)
    pack = engine.packs.get(session.form_id)
    from app.db.models import Awaiting

    session.awaiting = Awaiting.FIELD_CHOICE
    engine.store.save(session, force=True)
    asked = line.say("કંઈક ન સમજાય એવું")
    names = t("correction_which_names", GU, names="X").split("X")[0]
    assert names in asked  # not "which box?" over and over: the names to choose from
    assert pack is not None and line.say("બરાબર") and engine.get(line.call.session_id).awaiting is Awaiting.NOTHING


def test_on_a_call_a_choice_is_never_said_with_its_examples() -> None:
    from app.agent.confirm import confirmation_text, options_text
    from app.forms.models import FieldDef, FieldType

    from app.forms.pack import load_all

    del FieldDef, FieldType
    box = load_all().get("bob_aof_individual").fieldmap.get("occupation")
    assert "ડૉક્ટર" not in options_text(box, GU, heard_only=True) and "વ્યાવસાયિક" in options_text(box, GU, heard_only=True)
    assert "ડૉક્ટર" in options_text(box, GU)  # on a screen the examples help
    assert "ડૉક્ટર" not in confirmation_text(box, "professional", GU, heard_only=True)


def test_what_the_second_recording_showed() -> None:
    """ "હલો" was printed as an address and "હા હા, શું શું પૂછ્યું તમે?" as a country."""
    from app.agent.intents import IntentKind, detect_intent, match_field_by_label
    from app.forms.pack import load_all
    from app.language.normalize import tokens

    for said in ("હલો", "હેલો હેલો", "હા હલો", "હા હા, શું શું પૂછ્યું તમે?", "શું પૂછ્યું?"):
        assert detect_intent(said, [], answering=True).kind is IntentKind.REPEAT, said
    for said in ("શ્રી યમુને કૈલાસબાગ ભાટિયાવાડી શેરી", "હા", "ના", "રમેશ"):
        assert detect_intent(said, [], answering=True).kind is IntentKind.NONE, said
    pack = load_all().get("bob_aof_individual")
    boxes = [pack.fieldmap.get(i) for i in pack.services["savings_regular"].require]
    assert match_field_by_label(tokens("સરનામું"), boxes)[0] is None  # three boxes share the word
    assert match_field_by_label(tokens("સરનામું"), boxes, loose=True)[0] == "address_line_1"
    assert match_field_by_label(tokens("પત્રવ્યવહાર"), boxes, loose=True)[0] == "comm_line_1"
    for service in pack.services.values():
        forced = getattr(service, "force", {}) or {}
        assert forced.get("perm_country") == "INDIA" and forced.get("comm_country") == "INDIA"  # never asked


# --- the fixed sentences, kept as sound ---------------------------------------------------------
#
# Measured on live calls: the voice service took 2 to 8 seconds a sentence, after every answer.


class _Served:
    def __init__(self, provider: str) -> None:
        from app.telephony.audio import pcm_to_wav

        self.value = (pcm_to_wav(bytes([1, 0]) * 800), "audio/wav")
        self.provider = provider


class _Providers:
    """A provider chain that counts its calls and says which provider served."""

    def __init__(self, served_by: str = "main") -> None:
        self.asked: list[str] = []
        self.served_by = served_by

    def call(self, capability, language, fn):
        self.asked.append(capability)
        return _Served(self.served_by)

    def chain(self, capability):
        return [("main", None), ("backup", None)]


@pytest.fixture
def kept_voice(tmp_path):
    phone_channel.FIXED.configure(tmp_path / "voice", "voice-a")
    phone_channel.FIXED.register(GU.value, ["અટક કહો.", "સરસ."])
    yield phone_channel.FIXED
    phone_channel.FIXED.configure(None, "")
    phone_channel._SPOKEN.clear()


def test_with_no_folder_a_reply_is_cut_exactly_as_before() -> None:
    assert not phone_channel.FIXED.on
    text = "સરસ. જાતિ: પુરુષ. અટક કહો. RAJKOT બરાબર?"
    speech = phone_channel.RouterSpeech(_Providers())
    # The cut is the old one. Only a place in capitals is said in Gujarati ("RAJKOT" -> "રાજકોટ").
    said = phone_channel.for_speech(text, GU.value)
    assert "રાજકોટ" in said
    assert phone_channel.voice_pieces(speech, text, GU.value) == [
        phone_channel._for_voice(piece) for piece in phone_channel._stream_pieces(said)
    ]


def test_a_fixed_sentence_stands_alone_and_its_sound_is_made_once(kept_voice) -> None:
    providers = _Providers()
    speech = phone_channel.RouterSpeech(providers)
    pieces = phone_channel.voice_pieces(speech, "સરસ. જાતિ: પુરુષ લખી લીધું. અટક કહો.", GU.value)
    assert pieces == ["સરસ.", "જાતિ: પુરુષ લખી લીધું.", "અટક કહો."]
    first = speech.synthesize("અટક કહો.", GU.value)
    again = phone_channel.RouterSpeech(_Providers()).synthesize("અટક કહો.", GU.value)  # as after a restart
    assert first and again == first and len(providers.asked) == 1
    assert kept_voice.pending(GU.value) == ["સરસ."]


def test_a_sentence_with_the_callers_words_is_never_kept_on_disk(kept_voice, tmp_path) -> None:
    speech = phone_channel.RouterSpeech(_Providers())
    assert speech.synthesize("રમેશ. સ્પેલિંગ: આર એ એમ ઈ એસ એચ.", GU.value)
    assert not list((tmp_path / "voice").glob("*.pcm"))


def test_the_backup_voice_is_not_kept_and_a_new_voice_does_not_play_the_old(kept_voice, tmp_path) -> None:
    assert phone_channel.RouterSpeech(_Providers("backup")).synthesize("અટક કહો.", GU.value)
    assert not list((tmp_path / "voice").glob("*.pcm"))  # spoken, not kept
    assert phone_channel.RouterSpeech(_Providers()).synthesize("અટક કહો.", GU.value)
    assert len(list((tmp_path / "voice").glob("*.pcm"))) == 1
    phone_channel.FIXED.configure(tmp_path / "voice", "voice-b")  # the voice setting changed
    phone_channel.FIXED.register(GU.value, ["અટક કહો."])
    assert phone_channel.FIXED.load(GU.value, "અટક કહો.") is None


def test_the_fixed_sentences_hold_no_slot_and_include_the_questions() -> None:
    from app.forms.pack import load_all

    sentences = phone_channel.fixed_sentences(load_all(), GU)
    assert len(sentences) > 100 and not any("{" in s or "}" in s for s in sentences)
    assert "અટક કહો." in sentences and t("phone_making", GU) in sentences


def test_the_trace_is_off_unless_asked_for_and_hides_every_digit(phone, caplog) -> None:
    make, voice, account, engine = phone
    with caplog.at_level(logging.INFO, logger="app.channels.phone"):
        line = make()
        line.say("હા")
        assert not [r for r in caplog.records if "Phone trace" in r.getMessage()]
        line.call._trace = True
        line.say("મારો નંબર 9876543210 અને ૯૮૭૬")
    lines = [r.getMessage() for r in caplog.records if "Phone trace" in r.getMessage()]
    assert any(" heard " in m for m in lines) and any(" said " in m for m in lines)
    assert not any(ch.isdigit() for m in lines for ch in m.split("]: ", 1)[1])



def test_the_engine_asking_its_long_question_again_says_only_the_end_of_it(phone) -> None:
    """A voice test: the account's whole explanation was said again after every unclear answer."""
    long_question = "પહેલું વાક્ય. બીજું વાક્ય. ત્રીજું વાક્ય. ચોથું વાક્ય. આ ખાતું ખોલવું છે?"
    line, voice, turns, restore = _call_at_the_email_question(phone, long_question)
    try:
        first = line.say("કંઈક")
        assert "પહેલું વાક્ય" in first  # the first time, all of it
        line.call.engine.run_turn = lambda *a, **k: type(
            "R", (), {"language": GU, "state": AgentState.FILLING, "current_field": None,
                      "agent_text": "કૃપા કરીને 'હા' કે 'ના' કહો. " + long_question,
                      "progress": None, "needs_confirm": False})()
        again = line.say("કંઈક બીજું")
        assert "'હા' કે 'ના'" in again and "આ ખાતું ખોલવું છે?" in again
        assert "પહેલું વાક્ય" not in again
        assert "પહેલું વાક્ય" in line.call._prompt  # "repeat" still says all of it
    finally:
        restore()


def test_a_short_question_asked_again_is_said_whole(phone) -> None:
    line, voice, turns, restore = _call_at_the_email_question(phone, "અટક કહો.")
    try:
        line.say("કંઈક")
        line.call.engine.run_turn = lambda *a, **k: type(
            "R", (), {"language": GU, "state": AgentState.FILLING, "current_field": None,
                      "agent_text": "ફરીથી કહો. અટક કહો.", "progress": None, "needs_confirm": False})()
        assert "ફરીથી કહો. અટક કહો." in line.say("કંઈક બીજું")
    finally:
        restore()
