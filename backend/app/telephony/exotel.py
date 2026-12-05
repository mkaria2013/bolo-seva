"""Exotel: the one real telephony provider.

WRITTEN FROM THE DOCUMENTATION, THEN CORRECTED ON LIVE CALLS (5 December 2026).
A trial account answered incoming calls through the Voicebot applet: the
answer webhook, the socket, sound both ways, keypad digits and speech all
worked. Two things the pages did not say had to change: sound must be sent
in small pieces at the pace of speech (a 40-second burst closed the socket),
and an outgoing ``media`` message carries only ``event``, ``stream_sid`` and
``media.payload`` (with ``sequence_number``, ``chunk`` and ``timestamp`` the
call was ended at once). Calling back after a missed call (``place_call``)
and the status webhook have still never run against Exotel.

How a call reaches us (Exotel "Voicebot" applet, two-way sound):

1. The call flow of the number has a Voicebot applet whose URL is our
   ``https://<host>/api/telephony/exotel/answer?secret=<TELEPHONY_WEBHOOK_SECRET>``.
2. Exotel sends a GET there with the call's details and expects
   ``{"url": "wss://..."}`` (HTTP 200, ``application/json``).
3. Exotel opens that socket and exchanges JSON messages: ``connected``,
   ``start``, ``media``, ``dtmf``, ``stop`` from Exotel; ``media``, ``mark``,
   ``clear`` from us. Sound is raw 16-bit little-endian mono PCM in base64,
   8 kHz unless the address asks for another rate.

Sources, and what each was relied on for:

* https://docs.exotel.com/exotel-agentstream/voicebot-applet
  the dynamic HTTPS URL (GET; ``CallSid``, ``CallFrom``, ``CallTo``,
  ``Direction``, ``From``, ``To``...; the ``{"url": ...}`` answer; our own
  query parameters are kept), the socket messages and their field names, the
  sound format, the ``sample-rate`` parameter, the limit of 3 custom
  parameters and 256 characters, the chunk rules (at least 3.2 kB, at most
  100 kB, a multiple of 320 bytes), Basic authentication and IP allow-listing
  for the socket.
* https://support.exotel.com/support/solutions/articles/3000108630-working-with-the-stream-and-voicebot-applet
  the same protocol, read first; agrees with the page above.
* https://support.exotel.com/support/solutions/articles/48283-working-with-passthru-applet
  the Passthru applet (GET with ``CallSid``, ``CallFrom``, ``From``...), used
  for the missed-call door.
* https://developer.exotel.com/docs/voice-v1/api-reference/connect-to-flow
  placing a call into a flow: ``POST /v1/Accounts/{sid}/Calls/connect``,
  Basic authentication with the API key and token, ``From``, ``CallerId``,
  ``Url`` = ``http://my.exotel.com/{sid}/exoml/start_voice/{app_id}``,
  ``TimeLimit``, ``TimeOut``, ``StatusCallback``, ``CustomField``.
* https://developer.exotel.com/docs/voice-v1/api-reference/status-callback
  the status call (POST; ``CallSid``, ``Status``).

NOT confirmed by any page, and therefore assumptions:

* Request signing. No page describes a signature on Exotel's voice webhooks
  (Passthru, the Voicebot URL, StatusCallback). A search result mentions an
  ``X-Exotel-Signature`` header, but the voice pages do not, so it is not
  used. Instead the shared secret travels in the address we configure
  (``?secret=...``) and is compared here in constant time. Without the secret
  every request is refused. A secret in an address appears in access logs;
  keep those private, and ask Exotel for its IP ranges to allow-list as well.
* That the secret parameter survives intact. The Voicebot page warns that our
  own query parameters "have come back malformed" (key and value merged into
  one key). ``verify_request`` accepts that shape too; test the address on a
  real account first.
* Whether the socket handshake carries the query string of the ``wss`` address
  or delivers it only as ``custom_parameters`` in ``start``. Both are accepted
  by the socket endpoint (``app/api/telephony.py``).
* Which parameter holds the customer's number on a call *we* placed. For an
  incoming call ``From`` and ``CallFrom`` are both the caller. For a call
  placed through ``Calls/connect`` the page says ``From`` is "the first leg's
  number", which is the customer; ``From`` is therefore read first.
* The JSON types on the socket (``sample_rate`` as text or number,
  ``sequence_number``, ``chunk``), and that Exotel plays what we send in the
  order sent and buffers it. Read leniently, written as the examples show.
* How the bot ends the call. No message for it is documented; the pages say
  the stream ends "when the WebSocket closes" and the flow goes on to the
  next applet. Put a Hangup applet after the Voicebot applet.
* The API host for an account in India (``api.in.exotel.com``) and the
  ``.json`` suffix that asks for a JSON answer: both from older Exotel pages,
  not from the page above. The host is a setting; any 2xx answer counts as
  placed whatever its body.
* The exact form of ``StatusCallbackEvents`` in a form post (sent as
  ``StatusCallbackEvents[0]=terminal``).
"""

from __future__ import annotations

import base64
import binascii
import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

from app.telephony.audio import RATE, Resampler
from app.telephony.base import DTMF, MEDIA, OTHER, START, STOP, PhoneEvent, PlacedCall, WebhookCall

log = logging.getLogger(__name__)

NAME = "exotel"
DEFAULT_HOST = "api.exotel.com"
LINE_RATE = 8_000  # Exotel's default; the real rate is read from the "start" message
CHUNK_MULTIPLE = 320  # bytes; "chunks must be a multiple of 320 bytes"
CHUNK_MIN = 3_200  # "minimum 3.2 kB"
CHUNK_BYTES = 3_200  # 200 ms at 8 kHz: the documented minimum, a multiple of 320; sent paced, never in a burst
RING_SECONDS = 30
HTTP_TIMEOUT_S = 15.0

# (url, form body, headers) -> (HTTP status, body). Replaced in tests: nothing here calls the network.
Post = Callable[[str, bytes, dict[str, str]], tuple[int, bytes]]


def _http_post(url: str, body: bytes, headers: dict[str, str]) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")  # noqa: S310 - https, fixed host
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_S) as response:  # noqa: S310
            return response.status, response.read(65_536)
    except urllib.error.HTTPError as exc:
        return exc.code, b""


def _int(value: Any, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


class ExotelStream:
    """The messages of one call's socket."""

    def __init__(self) -> None:
        self.stream_sid = ""
        self.rate = LINE_RATE
        self._up = Resampler(LINE_RATE, RATE)
        self._down = Resampler(RATE, LINE_RATE)
        self._sequence = 0
        self._chunk = 0
        self._sent_ms = 0

    def parse_media(self, message: str | bytes) -> PhoneEvent:
        try:
            data = json.loads(message)
        except (ValueError, TypeError):
            return PhoneEvent(OTHER)
        if not isinstance(data, dict):
            return PhoneEvent(OTHER)
        kind = data.get("event")
        if kind == "start":
            start = data.get("start") if isinstance(data.get("start"), dict) else {}
            self.stream_sid = str(start.get("stream_sid") or data.get("stream_sid") or "")
            fmt = start.get("media_format") if isinstance(start.get("media_format"), dict) else {}
            rate = _int(fmt.get("sample_rate"), LINE_RATE)
            if rate in (8_000, 16_000, 24_000) and rate != self.rate:
                self.rate = rate
                self._up, self._down = Resampler(rate, RATE), Resampler(RATE, rate)
            custom = start.get("custom_parameters") if isinstance(start.get("custom_parameters"), dict) else {}
            return PhoneEvent(
                START,
                caller=str(start.get("from") or ""),
                call_id=str(start.get("call_sid") or ""),
                params={str(k): str(v) for k, v in custom.items()},
            )
        if kind == "media":
            media = data.get("media") if isinstance(data.get("media"), dict) else {}
            try:
                pcm = base64.b64decode(str(media.get("payload") or ""), validate=True)
            except (binascii.Error, ValueError):
                return PhoneEvent(OTHER)
            return PhoneEvent(MEDIA, pcm=self._up.process(pcm))
        if kind == "dtmf":
            digit = str((data.get("dtmf") if isinstance(data.get("dtmf"), dict) else {}).get("digit") or "")
            return PhoneEvent(DTMF, digit=digit) if len(digit) == 1 and digit in "0123456789*#" else PhoneEvent(OTHER)
        if kind == "stop":
            return PhoneEvent(STOP)
        return PhoneEvent(OTHER)  # "connected", "mark", anything new

    def encode_media(self, pcm16_16k: bytes) -> list[str]:
        """Sound for the caller, cut the way Exotel asks: whole multiples of 320 bytes, none below 3.2 kB."""
        pcm = self._down.process(pcm16_16k)
        if not pcm:
            return []
        # Fill the end with silence: a short last packet makes the platform wait and the sound gap.
        size = max(CHUNK_MIN, -(-len(pcm) // CHUNK_MULTIPLE) * CHUNK_MULTIPLE)
        pcm = pcm.ljust(size, b"\x00")
        pieces = [pcm[i : i + CHUNK_BYTES] for i in range(0, len(pcm), CHUNK_BYTES)]
        if len(pieces) > 1 and len(pieces[-1]) < CHUNK_MIN:
            pieces[-2:] = [pieces[-2] + pieces[-1]]
        out: list[str] = []
        for piece in pieces:
            self._sequence += 1
            self._chunk += 1
            # Only these three fields, as Exotel's own sample bots send them (exotel/voice-streaming,
            # exotel/Agent-Stream-echobot). On the first live calls a message that also carried
            # sequence_number, media.chunk and media.timestamp ended the call at once.
            out.append(
                json.dumps(
                    {
                        "event": "media",
                        "stream_sid": self.stream_sid,
                        "media": {"payload": base64.b64encode(piece).decode("ascii")},
                    }
                )
            )
            self._sent_ms += len(piece) * 1000 // (2 * self.rate)
        return out

    def clear_message(self) -> str | None:
        return json.dumps({"event": "clear", "stream_sid": self.stream_sid})


class ExotelTelephony:
    name = NAME

    def __init__(
        self,
        *,
        webhook_secret: str | None,
        api_key: str | None = None,
        api_token: str | None = None,
        account_sid: str | None = None,
        caller_id: str | None = None,
        app_id: str | None = None,
        host: str = DEFAULT_HOST,
        status_url: str | None = None,
        max_call_seconds: int = 1200,
        post: Post = _http_post,
    ) -> None:
        self._secret = webhook_secret or ""
        self._api_key = api_key or ""
        self._api_token = api_token or ""
        self._account_sid = account_sid or ""
        self._caller_id = caller_id or ""
        self._app_id = app_id or ""
        self._host = host or DEFAULT_HOST
        self._status_url = status_url
        self._max_call_seconds = max_call_seconds
        self._post = post

    @classmethod
    def from_settings(cls, settings: Any, post: Post = _http_post) -> ExotelTelephony:
        def reveal(value: Any) -> str | None:
            return value.get_secret_value() if value is not None else None

        secret = reveal(settings.telephony_webhook_secret)
        base = str(settings.public_base_url).rstrip("/")
        status_url = (
            f"{base}/api/telephony/{NAME}/status?secret={urllib.parse.quote(secret, safe='')}" if secret else None
        )
        return cls(
            webhook_secret=secret,
            api_key=settings.exotel_api_key,
            api_token=reveal(settings.exotel_api_token),
            account_sid=settings.exotel_account_sid,
            caller_id=settings.exotel_caller_id,
            app_id=settings.exotel_app_id,
            host=settings.exotel_api_host,
            status_url=status_url,
            # A little past our own limit: the call logic ends the call first and says why.
            max_call_seconds=settings.phone_max_call_minutes * 60 + 60,
            post=post,
        )

    # -- is it ours? ----------------------------------------------------------------

    def ready(self) -> bool:
        return bool(self._secret)

    def can_call(self) -> bool:
        return all((self._api_key, self._api_token, self._account_sid, self._caller_id, self._app_id))

    def verify_request(self, headers: Mapping[str, str], params: Mapping[str, str], body: bytes) -> bool:
        """True when the call carries our shared secret. Never true with no secret configured.

        Exotel documents no signature for these requests (see the module
        text), so the secret we put in the configured address is the proof.
        """
        if not self._secret:
            return False
        given = headers.get("x-telephony-secret") or params.get("secret") or ""
        if not given:
            # The documented malformation: "secret=abc" arriving as one key with an empty value.
            for key, value in params.items():
                if not value and key.startswith("secret"):
                    given = key[len("secret") :].lstrip("=")
                    break
        return hmac.compare_digest(given.encode(), self._secret.encode())

    def read_webhook(self, params: Mapping[str, str]) -> WebhookCall:
        return WebhookCall(
            caller=str(params.get("From") or params.get("CallFrom") or "").strip(),
            call_id=str(params.get("CallSid") or "").strip(),
            status=str(params.get("Status") or params.get("CallStatus") or "").strip().lower(),
        )

    # -- the call's sound -----------------------------------------------------------

    def answer_response(self, session_ws_url: str) -> tuple[str, str]:
        """``{"url": "wss://..."}``: what the Voicebot applet's dynamic URL must answer."""
        return json.dumps({"url": session_ws_url}), "application/json"

    def open_stream(self) -> ExotelStream:
        return ExotelStream()

    # -- calling back ---------------------------------------------------------------

    def place_call(self, to_e164: str) -> PlacedCall:
        """Call ``to_e164`` and put it into the same call flow an incoming call gets."""
        if not self.can_call():
            return PlacedCall(False, "not_configured")
        form: list[tuple[str, str]] = [
            ("From", to_e164),
            ("CallerId", self._caller_id),
            ("Url", f"http://my.exotel.com/{self._account_sid}/exoml/start_voice/{self._app_id}"),
            ("CallType", "trans"),
            ("TimeLimit", str(self._max_call_seconds)),
            ("TimeOut", str(RING_SECONDS)),
        ]
        if self._status_url:
            form += [("StatusCallback", self._status_url), ("StatusCallbackEvents[0]", "terminal")]
        basic = base64.b64encode(f"{self._api_key}:{self._api_token}".encode()).decode("ascii")
        url = f"https://{self._host}/v1/Accounts/{urllib.parse.quote(self._account_sid, safe='')}/Calls/connect.json"
        try:
            status, raw = self._post(
                url,
                urllib.parse.urlencode(form).encode(),
                {"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
            )
        except (OSError, ValueError) as exc:  # no network, a bad host setting
            log.info("Exotel call not placed: %s.", type(exc).__name__)
            return PlacedCall(False, "network")
        if not 200 <= status < 300:
            log.info("Exotel call not placed: HTTP %d.", status)
            return PlacedCall(False, f"http_{status}")
        call_id = ""
        try:
            parsed = json.loads(raw)
            call_id = str((parsed.get("Call") or {}).get("Sid") or "") if isinstance(parsed, dict) else ""
        except ValueError:
            pass  # placed; the answer was not JSON (the ".json" suffix is an assumption)
        return PlacedCall(True, call_id=call_id)
