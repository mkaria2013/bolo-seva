"""What a telephony provider must do, and a fake one for the tests.

A provider (Exotel, or another later) differs from the next in four places
only: how a webhook call proves it is genuine, what answer tells it to connect
the call's sound to our socket, how sound and key presses look on that socket,
and how a call is placed. Everything else about a phone call is the same for
all of them and lives in ``app.channels.phone``.

The sound on the socket is a stream, and converting a stream needs memory
(the resampler's place, the provider's stream id). So a provider hands out one
``PhoneStream`` per call, and ``parse_media`` / ``encode_media`` live on it
rather than on the provider, which serves many calls at once.

Nothing here logs a number, a sound or a key press.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.telephony.audio import RATE, Resampler, pcm16_to_ulaw, ulaw_to_pcm16

START = "start"
MEDIA = "media"
DTMF = "dtmf"
STOP = "stop"
OTHER = "other"  # anything else the provider says on the socket; ignored

# How long the socket address in an answer stays valid. A call connects within
# seconds; an address copied from a log is useless soon after.
SOCKET_SIG_SECONDS = 120


@dataclass(frozen=True)
class PhoneEvent:
    """One thing that happened on a call's socket, out of the provider's own format."""

    kind: str  # START, MEDIA, DTMF, STOP or OTHER
    pcm: bytes = b""  # MEDIA: the caller's sound, PCM16 mono at 16 kHz
    digit: str = ""  # DTMF: one of 0-9, * or #
    caller: str = ""  # START: the caller's number as the provider gives it; may be empty
    call_id: str = ""  # START: the provider's id of the call
    params: Mapping[str, str] = field(default_factory=dict)  # START: what we put on the socket address


@dataclass(frozen=True)
class WebhookCall:
    """What a provider's webhook says about a call."""

    caller: str = ""  # as given: "+919876543210", "09876543210", "" when hidden
    call_id: str = ""
    status: str = ""  # for the status door: "completed", "busy", ...


@dataclass(frozen=True)
class PlacedCall:
    ok: bool
    code: str = ""  # why it failed: "not_configured", "http_401", "network", ...
    call_id: str = ""


class PhoneStream(Protocol):
    """The sound of one call, in both directions."""

    def parse_media(self, message: str | bytes) -> PhoneEvent: ...

    def encode_media(self, pcm16_16k: bytes) -> list[str]: ...

    def clear_message(self) -> str | None:
        """The message that drops sound already sent but not yet played. None: not supported."""
        ...


class TelephonyProvider(Protocol):
    name: str

    def ready(self) -> bool:
        """True when a genuine webhook call can be told from a forged one."""
        ...

    def can_call(self) -> bool:
        """True when ``place_call`` has what it needs."""
        ...

    def verify_request(self, headers: Mapping[str, str], params: Mapping[str, str], body: bytes) -> bool: ...

    def read_webhook(self, params: Mapping[str, str]) -> WebhookCall: ...

    def answer_response(self, session_ws_url: str) -> tuple[str, str]:
        """(body, content type): what tells the provider to connect the call to our socket."""
        ...

    def open_stream(self) -> PhoneStream: ...

    def place_call(self, to_e164: str) -> PlacedCall: ...


# --- the signature on the socket address ------------------------------------------------


def sign_socket(secret: str, session_id: str, now: float) -> str:
    """``"<expiry>.<mac>"`` for one session. Short, because providers limit the address length."""
    expires = int(now) + SOCKET_SIG_SECONDS
    mac = hmac.new(secret.encode(), f"phone-socket|{session_id}|{expires}".encode(), hashlib.sha256).hexdigest()[:40]
    return f"{expires}.{mac}"


def check_socket_sig(secret: str, session_id: str, sig: str | None, now: float) -> bool:
    """True when ``sig`` was made by us for this session and has not expired."""
    if not secret or not sig or "." not in sig:
        return False
    expires_text, mac = sig.split(".", 1)
    if not expires_text.isdigit() or int(expires_text) < now:
        return False
    expected = hmac.new(
        secret.encode(), f"phone-socket|{session_id}|{expires_text}".encode(), hashlib.sha256
    ).hexdigest()[:40]
    return hmac.compare_digest(mac, expected)


# --- a provider for tests ----------------------------------------------------------------


class FakeStream:
    """A made-up socket protocol: JSON messages, mu-law at 8 kHz in base64.

    Mu-law at 8 kHz is what most telephony streams carry, so the tests run the
    whole path a real call takes: decode, raise to 16 kHz, and back.
    """

    def __init__(self) -> None:
        self._up = Resampler(8_000, RATE)
        self._down = Resampler(RATE, 8_000)

    def parse_media(self, message: str | bytes) -> PhoneEvent:
        try:
            data = json.loads(message)
        except (ValueError, TypeError):
            return PhoneEvent(OTHER)
        if not isinstance(data, dict):
            return PhoneEvent(OTHER)
        kind = data.get("event")
        if kind == START:
            params = data.get("params") if isinstance(data.get("params"), dict) else {}
            return PhoneEvent(
                START,
                caller=str(data.get("from") or ""),
                call_id=str(data.get("call_id") or ""),
                params={str(k): str(v) for k, v in params.items()},
            )
        if kind == MEDIA:
            try:
                ulaw = base64.b64decode(str(data.get("payload") or ""), validate=True)
            except (binascii.Error, ValueError):
                return PhoneEvent(OTHER)
            return PhoneEvent(MEDIA, pcm=self._up.process(ulaw_to_pcm16(ulaw)))
        if kind == DTMF:
            digit = str(data.get("digit") or "")
            return PhoneEvent(DTMF, digit=digit) if len(digit) == 1 and digit in "0123456789*#" else PhoneEvent(OTHER)
        if kind == STOP:
            return PhoneEvent(STOP)
        return PhoneEvent(OTHER)

    def encode_media(self, pcm16_16k: bytes) -> list[str]:
        ulaw = pcm16_to_ulaw(self._down.process(pcm16_16k))
        return [json.dumps({"event": MEDIA, "payload": base64.b64encode(ulaw).decode("ascii")})] if ulaw else []

    def clear_message(self) -> str | None:
        return json.dumps({"event": "clear"})

    # What a test sends as the caller.

    @staticmethod
    def start(caller: str = "", call_id: str = "call-1", **params: str) -> str:
        return json.dumps({"event": START, "from": caller, "call_id": call_id, "params": params})

    @staticmethod
    def media(pcm16_8k: bytes) -> str:
        return json.dumps({"event": MEDIA, "payload": base64.b64encode(pcm16_to_ulaw(pcm16_8k)).decode("ascii")})

    @staticmethod
    def dtmf(digit: str) -> str:
        return json.dumps({"event": DTMF, "digit": digit})

    @staticmethod
    def stop() -> str:
        return json.dumps({"event": STOP})


class FakeTelephony:
    """A provider that exists only in tests. It signs like a careful provider would.

    Every webhook call carries ``X-Fake-Signature``: an HMAC-SHA256 of the
    parameters (sorted) and the body with the shared secret. ``place_call``
    places nothing and remembers what it was asked.
    """

    name = "fake"

    def __init__(self, secret: str = "", *, can_call: bool = True, on_call: Callable[[str], PlacedCall] | None = None) -> None:
        self.secret = secret
        self._can_call = can_call
        self._on_call = on_call
        self.placed: list[str] = []

    def ready(self) -> bool:
        return bool(self.secret)

    def can_call(self) -> bool:
        return self._can_call

    def signature(self, params: Mapping[str, str], body: bytes = b"") -> str:
        text = "&".join(f"{k}={params[k]}" for k in sorted(params))
        return hmac.new(self.secret.encode(), text.encode() + b"|" + body, hashlib.sha256).hexdigest()

    def verify_request(self, headers: Mapping[str, str], params: Mapping[str, str], body: bytes) -> bool:
        if not self.secret:
            return False  # no secret: nothing can be told apart, so nothing is let in
        given = headers.get("x-fake-signature", "")
        return hmac.compare_digest(given, self.signature(params, body))

    def read_webhook(self, params: Mapping[str, str]) -> WebhookCall:
        return WebhookCall(
            caller=str(params.get("from") or ""),
            call_id=str(params.get("call_id") or ""),
            status=str(params.get("status") or ""),
        )

    def answer_response(self, session_ws_url: str) -> tuple[str, str]:
        return json.dumps({"url": session_ws_url}), "application/json"

    def open_stream(self) -> FakeStream:
        return FakeStream()

    def place_call(self, to_e164: str) -> PlacedCall:
        if not self._can_call:
            return PlacedCall(False, "not_configured")
        self.placed.append(to_e164)
        if self._on_call is not None:
            return self._on_call(to_e164)
        return PlacedCall(True, call_id=f"out-{len(self.placed)}")


def provider_from(settings: Any) -> TelephonyProvider | None:
    """The provider the settings name. None for "mock": the phone channel is off."""
    if getattr(settings, "telephony_provider", "mock") == "exotel":
        from app.telephony.exotel import ExotelTelephony

        return ExotelTelephony.from_settings(settings)
    return None
