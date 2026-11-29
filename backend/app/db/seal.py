"""Sealed sessions: the browser carries its own session, so any server copy can serve it.

On a serverless host (Vercel) each request can land on a different copy of the
app, and each copy has its own session file. With ``SESSION_SEAL_KEY`` set,
every response that saved a session also returns it sealed in the
``X-Bolo-Session`` header. The browser sends the latest one back, and a copy
that does not have the session (or has an older one) restores it from there.

Without the key (Docker, tests) nothing here runs.

The seal is encrypted and authenticated with the standard library only:
- a key stream from HMAC-SHA256(key_enc, nonce || counter), XORed with the
  zlib-compressed JSON (a PRF in counter mode), then
- HMAC-SHA256(key_mac, version || session id || nonce || ciphertext) over it all.
So the browser cannot read the customer's details out of it, and cannot change
a single field (say, ``confirmed``) without the seal being refused.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import zlib
from contextvars import ContextVar

from app.db.models import SessionState

log = logging.getLogger(__name__)

KEY_ENV = "SESSION_SEAL_KEY"
HEADER = "X-Bolo-Session"
_VERSION = "v1"
_MAX_RAW = 2_000_000  # a decompressed session is ~13 kB; refuse anything absurd

# The sessions saved while one request runs (set by the middleware, filled by the store).
saved_in_request: ContextVar[list[SessionState] | None] = ContextVar("saved_in_request", default=None)


def secret() -> bytes | None:
    value = os.environ.get(KEY_ENV, "").strip()
    return value.encode() if value else None


def _keys(key: bytes) -> tuple[bytes, bytes]:
    return hmac.new(key, b"enc", hashlib.sha256).digest(), hmac.new(key, b"mac", hashlib.sha256).digest()


def _xor(key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    for block in range(0, len(data), 32):
        pad = hmac.new(key, nonce + (block // 32).to_bytes(8, "big"), hashlib.sha256).digest()
        for i, b in enumerate(data[block : block + 32]):
            out[block + i] = b ^ pad[i]
    return bytes(out)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def seal(state: SessionState, key: bytes) -> str:
    """``v1.<session id>.<nonce><tag><ciphertext>`` (base64url)."""
    enc, mac = _keys(key)
    nonce = os.urandom(16)
    body = _xor(enc, nonce, zlib.compress(state.model_dump_json().encode(), 9))
    sid = state.session_id
    tag = hmac.new(mac, f"{_VERSION}.{sid}.".encode() + nonce + body, hashlib.sha256).digest()
    return f"{_VERSION}.{sid}.{_b64(nonce + tag + body)}"


def unseal(token: str, key: bytes, session_id: str) -> SessionState | None:
    """The session in ``token``, or None if it is not a valid seal for ``session_id``."""
    try:
        version, sid, data = token.strip().split(".", 2)
        if version != _VERSION or sid != session_id:
            return None
        raw = _unb64(data)
        nonce, tag, body = raw[:16], raw[16:48], raw[48:]
        enc, mac = _keys(key)
        want = hmac.new(mac, f"{_VERSION}.{sid}.".encode() + nonce + body, hashlib.sha256).digest()
        if len(nonce) != 16 or not hmac.compare_digest(tag, want):
            return None
        inflater = zlib.decompressobj()
        plain = inflater.decompress(_xor(enc, nonce, body), _MAX_RAW)
        if inflater.unconsumed_tail:
            return None
        state = SessionState.model_validate_json(plain)
        return state if state.session_id == session_id else None
    except Exception:  # a bad seal is simply not used
        log.info("A session seal was refused.")
        return None
