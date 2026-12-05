"""C2: the telephone network behind one interface.

No test reaches a telephone. The sound code is checked against G.711's own
numbers, the detector against the same cases as the browser's
(``frontend/src/lib/vad.test.ts``), and the Exotel adapter against what
Exotel's documentation says: it has never been run against Exotel.
"""

from __future__ import annotations

import base64
import datetime as dt
import json
import math
import struct
import urllib.parse

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.channels.phone import CallbackLimiter, caller_hash, caller_mobile
from app.config import Settings
from app.main import create_app
from app.telephony import audio, vad
from app.telephony.base import (
    DTMF,
    MEDIA,
    OTHER,
    START,
    STOP,
    FakeStream,
    FakeTelephony,
    check_socket_sig,
    provider_from,
    sign_socket,
)
from app.telephony.exotel import ExotelStream, ExotelTelephony

# --- mu-law ---------------------------------------------------------------------------------


def _pcm(*samples: int) -> bytes:
    return struct.pack(f"<{len(samples)}h", *samples)


def _ints(pcm: bytes) -> list[int]:
    return list(struct.unpack(f"<{len(pcm) // 2}h", pcm))


def test_mu_law_matches_the_g711_numbers() -> None:
    # Sample -> code, from the G.711 mu-law table.
    known = {0: 0xFF, -1: 0x7F, 8: 0xFE, 100: 0xF2, 1000: 0xCE, -1000: 0x4E, 32767: 0x80, -32768: 0x00}
    for sample, code in known.items():
        assert audio.pcm16_to_ulaw(_pcm(sample)) == bytes([code]), sample
    # Code -> sample.
    assert _ints(audio.ulaw_to_pcm16(bytes([0xFF, 0x7F, 0x80, 0x00, 0xCE, 0x4E]))) == [0, 0, 32124, -32124, 988, -988]


def test_mu_law_round_trip_keeps_every_code_and_stays_close() -> None:
    codes = bytes(range(256))
    back = audio.pcm16_to_ulaw(audio.ulaw_to_pcm16(codes))
    # 0x7F is "minus zero": it decodes to 0, which encodes as 0xFF. Every other code survives.
    assert [b for a, b in zip(codes, back) if a != b] == [0xFF] and codes.index(0x7F) == 127
    assert all(a == b for a, b in zip(codes, back) if a != 0x7F)
    for sample in (-30000, -5000, -300, -7, 0, 5, 250, 4000, 20000, 32000):
        decoded = _ints(audio.ulaw_to_pcm16(audio.pcm16_to_ulaw(_pcm(sample))))[0]
        assert abs(decoded - sample) <= max(4, abs(sample) // 16), sample  # within one step of the scale


def test_mu_law_sizes_and_an_odd_byte() -> None:
    assert len(audio.ulaw_to_pcm16(b"\xff" * 160)) == 320
    assert len(audio.pcm16_to_ulaw(b"\x00" * 320)) == 160
    assert len(audio.pcm16_to_ulaw(b"\x00" * 321)) == 160  # a stray byte is dropped, not an error
    assert audio.pcm16_to_ulaw(b"") == b"" and audio.ulaw_to_pcm16(b"") == b""


# --- resampling -----------------------------------------------------------------------------


def _tone(rate: int, ms: int, hz: float = 440.0, amplitude: int = 10000) -> bytes:
    count = rate * ms // 1000
    return _pcm(*(int(amplitude * math.sin(2 * math.pi * hz * i / rate)) for i in range(count)))


def test_resampling_in_frames_gives_the_same_sound_as_all_at_once() -> None:
    sound = _tone(8000, 200)
    whole = audio.resample(sound, 8000, 16000)
    for frame in (320, 160, 46, 2):  # 20 ms, 10 ms, an odd size, one sample at a time
        stream = audio.Resampler(8000, 16000)
        pieces = b"".join(stream.process(sound[i : i + frame]) for i in range(0, len(sound), frame))
        assert pieces == whole, frame
    down_whole = audio.resample(whole, 16000, 8000)
    stream = audio.Resampler(16000, 8000)
    assert b"".join(stream.process(whole[i : i + 640]) for i in range(0, len(whole), 640)) == down_whole


def test_resampler_lengths_stay_exact_over_many_frames() -> None:
    up = audio.Resampler(8000, 16000)
    sizes = [len(up.process(b"\x00\x00" * 160)) // 2 for _ in range(50)]
    # The first frame is one input sample short (its last sample waits for the next frame).
    assert sizes[0] == 318 and set(sizes[1:]) == {320}
    down = audio.Resampler(16000, 8000)
    assert sum(len(down.process(b"\x00\x00" * 320)) // 2 for _ in range(50)) in (7999, 8000)
    odd = audio.Resampler(24000, 16000)
    total = sum(len(odd.process(b"\x00\x00" * 480)) // 2 for _ in range(50))
    assert abs(total - 16000) <= 1
    assert audio.Resampler(16000, 16000).process(b"\x01\x00\x02\x00") == b"\x01\x00\x02\x00"
    assert up.process(b"") == b""


def test_resampler_has_no_click_at_a_frame_joint() -> None:
    # A straight ramp must stay a straight ramp across joints: a lost or doubled sample would show.
    ramp = _pcm(*range(0, 4000, 10))
    stream = audio.Resampler(8000, 16000)
    out = _ints(b"".join(stream.process(ramp[i : i + 40]) for i in range(0, len(ramp), 40)))
    assert out[0] == 0 and all(b - a == 5 for a, b in zip(out, out[1:]))


def test_a_tone_survives_the_trip_to_16k_and_back() -> None:
    sound = _tone(8000, 100, hz=300.0)
    back = _ints(audio.resample(audio.resample(sound, 8000, 16000), 16000, 8000))
    original = _ints(sound)
    # The smoothing on the way down delays by about one 16 kHz sample; compare loudness, not samples.
    assert abs(audio.level(_pcm(*back)) - audio.level(_pcm(*original))) < 0.02
    with pytest.raises(ValueError):
        audio.Resampler(0, 8000)


def test_level_and_wav() -> None:
    assert audio.level(b"") == 0.0 and audio.level(b"\x00\x00" * 10) == 0.0
    assert audio.level(_pcm(16384, -16384, 16384, -16384)) == pytest.approx(0.5)
    sound = _tone(16000, 50)
    assert audio.wav_to_pcm16(audio.pcm_to_wav(sound)) == sound
    at_8k = audio.pcm_to_wav(_tone(8000, 50), 8000)
    assert abs(len(audio.wav_to_pcm16(at_8k)) - len(sound)) <= 4  # raised to 16 kHz
    assert audio.wav_to_pcm16(b"ID3\x03 an mp3, not a wav") is None  # cannot be played on a call
    assert audio.wav_to_pcm16(b"") is None


# --- the detector: the same cases as frontend/src/lib/vad.test.ts -----------------------------


def _run(detector: vad.Vad, level: float, ms: int, clock: dict[str, int]) -> str:
    """Feed a level every 50 ms for ``ms``; return the last state."""
    state = "waiting"
    end = clock["t"] + ms
    while clock["t"] < end:
        state = detector.feed(level, clock["t"])
        clock["t"] += 50
    return state


def test_vad_is_done_after_speech_and_then_1_2_s_of_quiet() -> None:
    detector, clock = vad.Vad(), {"t": 0}
    assert _run(detector, 0.001, 300, clock) == "waiting"
    assert _run(detector, 0.2, 800, clock) == "speaking"
    assert _run(detector, 0.001, 1000, clock) == "speaking"  # a pause between words
    assert _run(detector, 0.001, 400, clock) == "done"


def test_vad_keeps_listening_through_short_pauses() -> None:
    detector, clock = vad.Vad(), {"t": 0}
    _run(detector, 0.2, 500, clock)
    _run(detector, 0.001, 700, clock)
    assert _run(detector, 0.2, 500, clock) == "speaking"


def test_vad_ignores_a_click_shorter_than_the_speech_time() -> None:
    detector, clock = vad.Vad(), {"t": 0}
    _run(detector, 0.001, 300, clock)
    _run(detector, 0.3, 100, clock)
    assert detector.spoke is False
    assert _run(detector, 0.001, 2000, clock) == "waiting"


def test_vad_gives_up_when_nobody_speaks() -> None:
    assert _run(vad.Vad(vad.VadOptions(no_speech_ms=3000)), 0.001, 3100, {"t": 0}) == "done"


def test_vad_rises_above_the_noise_of_a_busy_branch() -> None:
    detector, clock = vad.Vad(), {"t": 0}
    assert _run(detector, 0.05, 2000, clock) == "waiting"  # steady noise is not speech
    assert _run(detector, 0.3, 400, clock) == "speaking"


def test_vad_stops_at_the_time_limit() -> None:
    assert _run(vad.Vad(vad.VadOptions(max_ms=3000)), 0.3, 3100, {"t": 0}) == "done"


def test_vad_measures_rms() -> None:
    assert vad.rms([0.5, -0.5, 0.5, -0.5]) == pytest.approx(0.5)
    assert vad.rms([]) == 0


def test_vad_defaults_are_the_browsers() -> None:
    o = vad.VadOptions()
    assert (o.speech_level, o.speech_ms, o.silence_ms, o.no_speech_ms, o.max_ms) == (0.02, 150, 1200, 7000, 20000)


# --- the signature on the socket address ------------------------------------------------------


def test_the_socket_signature_is_for_one_session_and_two_minutes() -> None:
    sig = sign_socket("s3cret", "abc", now=1000.0)
    assert check_socket_sig("s3cret", "abc", sig, now=1000.0)
    assert check_socket_sig("s3cret", "abc", sig, now=1119.0)
    assert not check_socket_sig("s3cret", "abc", sig, now=1121.0)  # expired
    assert not check_socket_sig("s3cret", "other", sig, now=1000.0)  # another call
    assert not check_socket_sig("wrong", "abc", sig, now=1000.0)
    assert not check_socket_sig("", "abc", sign_socket("", "abc", 1000.0), now=1000.0)  # no secret: never
    for bad in (None, "", "nodot", "x.y", "9999999999." + "0" * 40):
        assert not check_socket_sig("s3cret", "abc", bad, now=1000.0)
    later = sig.split(".")[0].replace("1120", "9120") + "." + sig.split(".")[1]
    assert not check_socket_sig("s3cret", "abc", later, now=1000.0)  # the expiry cannot be pushed out
    assert len(f"sig={sig}") < 100  # providers limit the address's parameters (Exotel: 256 characters)


# --- the fake provider -----------------------------------------------------------------------


def test_the_fake_provider_verifies_like_a_careful_one() -> None:
    fake = FakeTelephony("s3cret")
    params = {"from": "+919876543210", "call_id": "c1"}
    good = {"x-fake-signature": fake.signature(params)}
    assert fake.verify_request(good, params, b"")
    assert not fake.verify_request({}, params, b"")
    assert not fake.verify_request(good, {**params, "from": "+911111111111"}, b"")  # the fields are signed
    assert not fake.verify_request(good, params, b"extra")
    closed = FakeTelephony("")
    assert not closed.ready()
    assert not closed.verify_request({"x-fake-signature": closed.signature(params)}, params, b"")


def test_the_fake_stream_carries_sound_keys_and_the_end() -> None:
    stream = FakeStream()
    start = stream.parse_media(FakeStream.start("+919876543210", "c1", sig="x"))
    assert (start.kind, start.caller, start.call_id, dict(start.params)) == (START, "+919876543210", "c1", {"sig": "x"})
    media = stream.parse_media(FakeStream.media(_tone(8000, 20)))
    assert media.kind == MEDIA and len(media.pcm) in (636, 640) and audio.level(media.pcm) > 0.1
    assert stream.parse_media(FakeStream.dtmf("#")).digit == "#"
    assert stream.parse_media(FakeStream.dtmf("A")).kind == OTHER
    assert stream.parse_media(FakeStream.stop()).kind == STOP
    for junk in ("not json", "[]", json.dumps({"event": "media", "payload": "***"}), json.dumps({"event": "hello"})):
        assert stream.parse_media(junk).kind == OTHER
    out = stream.encode_media(_tone(16000, 100))
    assert len(out) == 1 and len(base64.b64decode(json.loads(out[0])["payload"])) in (799, 800)  # mu-law at 8 kHz
    assert stream.encode_media(b"") == []


# --- Exotel, as its documentation describes it ------------------------------------------------


def _exotel(**kwargs) -> ExotelTelephony:
    defaults = dict(
        webhook_secret="s3cret", api_key="key", api_token="token", account_sid="acme1", caller_id="07912345678", app_id="4242"
    )
    return ExotelTelephony(**{**defaults, **kwargs})


def test_exotel_refuses_everything_without_the_shared_secret() -> None:
    closed = _exotel(webhook_secret=None)
    assert not closed.ready()
    assert not closed.verify_request({}, {"secret": ""}, b"")
    assert not closed.verify_request({"x-telephony-secret": ""}, {}, b"")
    door = _exotel()
    assert door.ready()
    assert not door.verify_request({}, {"CallSid": "x"}, b"")  # unsigned
    assert not door.verify_request({}, {"secret": "wrong"}, b"")
    assert door.verify_request({}, {"secret": "s3cret", "CallSid": "x"}, b"")
    assert door.verify_request({"x-telephony-secret": "s3cret"}, {}, b"")
    # The shape Exotel's page warns about: key and value merged into one key.
    assert door.verify_request({}, {"secret=s3cret": ""}, b"")
    assert not door.verify_request({}, {"secret=nope": ""}, b"")


def test_exotel_reads_its_webhook_fields() -> None:
    door = _exotel()
    call = door.read_webhook({"CallSid": "abc", "From": "09876543210", "CallFrom": "09876543210", "To": "07912345678"})
    assert (call.caller, call.call_id) == ("09876543210", "abc")
    assert door.read_webhook({"CallFrom": "+919876543210"}).caller == "+919876543210"
    assert door.read_webhook({"CallSid": "abc", "Status": "Completed"}).status == "completed"
    assert door.read_webhook({}).caller == ""


def test_exotels_answer_is_the_socket_address_as_json() -> None:
    body, content_type = _exotel().answer_response("wss://bolo.example/ws/phone/abc?sig=1.2")
    assert content_type == "application/json"
    assert json.loads(body) == {"url": "wss://bolo.example/ws/phone/abc?sig=1.2"}


def _start(rate: int | str | None = None, **custom: str) -> str:
    start = {
        "stream_sid": "S1",
        "call_sid": "C1",
        "account_sid": "acme1",
        "from": "09876543210",
        "to": "07912345678",
        "custom_parameters": custom,
        "media_format": {"encoding": "raw/slin", "bit_rate": "128kbps"},
    }
    if rate is not None:
        start["media_format"]["sample_rate"] = rate
    return json.dumps({"event": "start", "sequence_number": 1, "stream_sid": "S1", "start": start})


def _media(pcm: bytes) -> str:
    payload = base64.b64encode(pcm).decode()
    return json.dumps(
        {"event": "media", "sequence_number": 3, "stream_sid": "S1", "media": {"chunk": 2, "timestamp": "20", "payload": payload}}
    )


def test_exotel_stream_messages_are_read() -> None:
    stream = ExotelStream()
    assert stream.parse_media(json.dumps({"event": "connected"})).kind == OTHER
    start = stream.parse_media(_start("8000", sig="12.ab"))
    assert (start.kind, start.caller, start.call_id, dict(start.params)) == (START, "09876543210", "C1", {"sig": "12.ab"})
    assert stream.stream_sid == "S1" and stream.rate == 8000
    media = stream.parse_media(_media(_tone(8000, 100)))  # raw 16-bit PCM at 8 kHz, in base64
    assert media.kind == MEDIA and abs(len(media.pcm) - 3200) <= 4 and audio.level(media.pcm) > 0.1
    key = json.dumps({"event": "dtmf", "stream_sid": "S1", "dtmf": {"duration": "100", "digit": "5"}})
    assert (stream.parse_media(key).kind, stream.parse_media(key).digit) == (DTMF, "5")
    stop = {"event": "stop", "stream_sid": "S1", "stop": {"call_sid": "C1", "reason": "callended"}}
    assert stream.parse_media(json.dumps(stop)).kind == STOP
    assert stream.parse_media(json.dumps({"event": "mark", "mark": {"name": "x"}})).kind == OTHER
    for junk in ("", "{", "[1]", json.dumps({"event": "media", "media": {"payload": "%%%"}}), json.dumps({"event": "dtmf"})):
        assert stream.parse_media(junk).kind == OTHER


def test_exotel_stream_follows_the_rate_the_start_message_names() -> None:
    stream = ExotelStream()
    stream.parse_media(_start(16000))  # a number here, text above: both are read
    assert stream.rate == 16000
    media = stream.parse_media(_media(_tone(16000, 100)))
    assert len(media.pcm) == 3200  # already 16 kHz: passed through
    missing = ExotelStream()
    missing.parse_media(_start(None))
    assert missing.rate == 8000  # the documented default


def test_exotel_sound_out_follows_the_chunk_rules() -> None:
    stream = ExotelStream()
    stream.parse_media(_start("8000"))
    for ms in (10, 100, 990, 1000, 1010, 1100, 3456):
        messages = [json.loads(m) for m in stream.encode_media(_tone(16000, ms))]
        sizes = [len(base64.b64decode(m["media"]["payload"])) for m in messages]
        assert all(size % 320 == 0 and 3200 <= size <= 100_000 for size in sizes), (ms, sizes)
        assert sum(sizes) >= ms * 16 - 8  # nothing is cut off; the end is filled with silence
        assert all(m["event"] == "media" and m["stream_sid"] == "S1" for m in messages)
    # Only what Exotel's own sample bots send: extra fields ended the first live calls at once.
    for message in stream.encode_media(_tone(16000, 2500)):
        sent = json.loads(message)
        assert set(sent) == {"event", "stream_sid", "media"} and set(sent["media"]) == {"payload"}
    assert stream.encode_media(b"") == []
    assert json.loads(stream.clear_message()) == {"event": "clear", "stream_sid": "S1"}


def test_exotel_places_a_call_into_the_flow() -> None:
    sent: list[tuple[str, dict[str, list[str]], dict[str, str]]] = []

    def post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
        sent.append((url, urllib.parse.parse_qs(body.decode()), headers))
        return 200, json.dumps({"Call": {"Sid": "out1", "Status": "in-progress"}}).encode()

    door = _exotel(post=post, status_url="https://bolo.example/api/telephony/exotel/status?secret=s3cret", max_call_seconds=1260)
    placed = door.place_call("+919876543210")
    assert placed.ok and placed.call_id == "out1"
    url, form, headers = sent[0]
    assert url == "https://api.exotel.com/v1/Accounts/acme1/Calls/connect.json"
    assert form["From"] == ["+919876543210"] and form["CallerId"] == ["07912345678"]
    assert form["Url"] == ["http://my.exotel.com/acme1/exoml/start_voice/4242"]
    assert form["TimeLimit"] == ["1260"] and form["StatusCallback"][0].endswith("/status?secret=s3cret")
    assert headers["Authorization"] == "Basic " + base64.b64encode(b"key:token").decode()
    assert headers["Content-Type"] == "application/x-www-form-urlencoded"


def test_exotel_call_failures_come_back_as_codes() -> None:
    assert not _exotel(app_id=None).can_call()
    assert _exotel(app_id=None, post=lambda *a: pytest.fail("must not call")).place_call("+919876543210").code == "not_configured"
    assert _exotel(post=lambda *a: (401, b"")).place_call("+919876543210").code == "http_401"

    def down(*_a):
        raise OSError("no network")

    assert _exotel(post=down).place_call("+919876543210").code == "network"
    # Placed, though the answer was not JSON: the ".json" suffix is an assumption.
    assert _exotel(post=lambda *a: (200, b"<TwilioResponse/>")).place_call("+919876543210").ok


def test_the_settings_choose_the_provider() -> None:
    assert provider_from(Settings.from_env({})) is None  # "mock": the phone channel is off
    env = {
        "TELEPHONY_PROVIDER": "Exotel",
        "TELEPHONY_WEBHOOK_SECRET": "s3cret",
        "EXOTEL_API_KEY": "key",
        "EXOTEL_API_TOKEN": "token",
        "EXOTEL_ACCOUNT_SID": "acme1",
        "EXOTEL_CALLER_ID": "07912345678",
        "EXOTEL_APP_ID": "4242",
        "PHONE_MAX_CALL_MINUTES": "15",
        "PHONE_CALLBACK_DAILY_LIMIT": "1",
    }
    settings = Settings.from_env(env)
    assert (settings.phone_max_call_minutes, settings.phone_callback_daily_limit) == (15, 1)
    assert "s3cret" not in repr(settings) and "token" not in repr(settings.exotel_api_token)
    found = provider_from(settings)
    assert isinstance(found, ExotelTelephony) and found.ready() and found.can_call()
    defaults = Settings.from_env({"PHONE_MAX_CALL_MINUTES": "zero", "PHONE_CALLBACK_DAILY_LIMIT": "-1"})
    assert (defaults.telephony_provider, defaults.phone_max_call_minutes, defaults.phone_callback_daily_limit) == ("mock", 20, 3)
    half = provider_from(Settings.from_env({"TELEPHONY_PROVIDER": "exotel"}))
    assert half is not None and not half.ready() and not half.can_call()


# --- who may be called back --------------------------------------------------------------------


def test_callers_are_known_by_a_mobile_number_or_not_at_all() -> None:
    for raw in ("+919876543210", "09876543210", "9876543210", "919876543210", "+91 98765-43210"):
        assert caller_mobile(raw) == "919876543210", raw
    for raw in ("", None, "anonymous", "02642123456", "+14155550123", "12345"):  # hidden, landline, abroad
        assert caller_mobile(raw) is None, raw
    assert "9876543210" not in caller_hash("919876543210") and len(caller_hash("919876543210")) == 64


def test_the_callback_limiter_counts_by_day() -> None:
    now = [dt.datetime(2026, 12, 2, 6, 0, tzinfo=dt.timezone.utc)]
    limiter = CallbackLimiter(daily_limit=2, max_calls=5, now=lambda: now[0])
    assert [limiter.allow("a") for _ in range(4)] == [True, True, False, False]  # the daily limit
    assert limiter.allow("b")  # another number has its own count
    now[0] += dt.timedelta(days=1)
    assert limiter.allow("a")  # a new day
    # More than five missed calls in a day: not called back again that day, whatever the limit.
    eager = CallbackLimiter(daily_limit=100, max_calls=5, now=lambda: now[0])
    assert [eager.allow("c") for _ in range(8)] == [True] * 5 + [False] * 3
    # A callback that was never placed gives its turn back.
    one = CallbackLimiter(daily_limit=1, now=lambda: now[0])
    assert one.allow("d") and not one.allow("d")
    one.refund("d")
    assert one.allow("d")
    # The day turns at midnight in India, not in UTC.
    late = [dt.datetime(2026, 12, 2, 18, 0, tzinfo=dt.timezone.utc)]  # 23:30 in India
    india = CallbackLimiter(daily_limit=1, now=lambda: late[0])
    assert india.allow("e") and not india.allow("e")
    late[0] += dt.timedelta(hours=1)  # 00:30 in India, still 2 December in UTC
    assert india.allow("e")


# --- the doors ---------------------------------------------------------------------------------


def _app(**env: str):
    return create_app(settings=Settings.from_env(env))


def test_with_no_provider_the_phone_doors_do_not_exist() -> None:
    with TestClient(_app()) as client:
        for door in ("answer", "status", "missed"):
            assert client.post(f"/api/telephony/exotel/{door}").status_code == 404
            assert client.get(f"/api/telephony/fake/{door}").status_code == 404
        state = client.get("/api/telephony/ready").json()
        assert state["provider"] == "mock" and state["answers_calls"] is False and state["calls_back"] is False
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/phone/abc?sig=1.2"):
                pass


def test_exotels_doors_stay_shut_without_the_secret_and_open_with_it() -> None:
    params = {"CallSid": "c1", "From": "09876543210", "CallFrom": "09876543210"}
    with TestClient(_app(TELEPHONY_PROVIDER="exotel")) as client:  # no secret configured: never open
        for door in ("answer", "status", "missed"):
            assert client.get(f"/api/telephony/exotel/{door}", params=params).status_code == 401
            assert client.get(f"/api/telephony/exotel/{door}", params={**params, "secret": ""}).status_code == 401
    env = {"TELEPHONY_PROVIDER": "exotel", "TELEPHONY_WEBHOOK_SECRET": "s3cret", "PUBLIC_BASE_URL": "https://bolo.example"}
    with TestClient(_app(**env)) as client:
        for door in ("answer", "status", "missed"):
            assert client.get(f"/api/telephony/exotel/{door}", params=params).status_code == 401  # unsigned
            assert client.get(f"/api/telephony/exotel/{door}", params={**params, "secret": "nope"}).status_code == 401
            assert client.post(f"/api/telephony/exotel/{door}", data={**params, "secret": "nope"}).status_code == 401
        assert client.get("/api/telephony/fake/answer", params={**params, "secret": "s3cret"}).status_code == 404
        assert client.get("/api/telephony/exotel/status", params={"CallSid": "c1", "Status": "completed", "secret": "s3cret"}).status_code == 200
        # The status call is a POST with form fields; the secret is in the address we gave Exotel.
        assert client.post("/api/telephony/exotel/status?secret=s3cret", data={"CallSid": "c1", "Status": "busy"}).status_code == 200
        assert client.post("/api/telephony/exotel/status?secret=s3cret", json={"CallSid": "c1", "Status": "busy"}).status_code == 200
        # No callback credentials: a missed call is accepted and nothing is placed.
        assert client.get("/api/telephony/exotel/missed", params={**params, "secret": "s3cret"}).status_code == 200
        ready = client.get("/api/telephony/ready").json()
        assert ready["provider"] == "exotel" and ready["answers_calls"] is True and ready["calls_back"] is False
        assert "s3cret" not in json.dumps(ready)
