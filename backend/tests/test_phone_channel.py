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
    return line.say("હા")  # the agent now asks for the mobile number


def _fill_to_the_end(line: Line) -> str:
    _fill_until_mobile(line)
    line.press(FORM_MOBILE + "#")
    line.say("હા")
    line.say("હા")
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
    assert state.voice_turns == 10 and state.turns == 11  # the mobile number came by keys


def test_keys_reach_the_engine_as_typed_digits(phone) -> None:
    make, voice, account, engine = phone
    line = make()
    asked = _fill_until_mobile(line)
    assert t("phone_type_digits", GU) in asked  # the caller is told the keypad works here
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
        for answer in ("હા", "હા", "હા, ફોર્મ બનાવો"):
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
