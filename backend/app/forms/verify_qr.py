"""The Branch Verify QR: a signed copy of what is printed on the form.

A bank clerk cannot tell whether a pre-filled paper was changed after it was
printed, and retyping every box invites mistakes. The cover sheet therefore
carries a QR with every printed value and an Ed25519 signature. One scan
shows the clerk each value and whether the signature is valid. A box changed
with a pen no longer matches what the QR says.

Rules this module keeps:

* The QR never holds a full Aadhaar or PAN, only the masked form that the
  rest of the application shows. Everything else is already on the paper.
* Nothing is stored on a server. Verification needs only the public key, so
  the verify page works offline.
* With no ``VERIFY_SIGNING_KEY`` the application signs with a fixed, public
  demo key and says so in the code. A demo QR proves the mechanism and catches
  a changed box; it does not prove who printed the sheet.

The text in the QR is ``BS1:<payload>.<signature>``. The payload is canonical
JSON, compressed with zlib, in base64url. The signature covers ``BS1:`` and
the payload text exactly as printed.
"""

from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import json
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from app.forms.models import FieldType, FieldValue
from app.forms.pack import FormPack
from app.validators import mask_pan
from app.validators.aadhaar import mask_aadhaar

PREFIX = "BS1:"
VERSION = 1

# A version-40 QR holds about 2,300 characters at medium error correction, but
# a code that dense does not scan from paper with a phone. Stay well below.
MAX_QR_CHARS = 1400
# The decompressed payload may not be larger than this. It stops a crafted QR
# from expanding into a huge text in the verifier.
MAX_PAYLOAD_BYTES = 64 * 1024
# A value replaced by its hash starts with this mark.
HASH_MARK = "#"


class VerifyError(Exception):
    """The QR text is not a valid Bolo Seva code. ``code`` says why."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class SigningKey:
    """The private key, and whether it is the throw-away demo key."""

    private: Ed25519PrivateKey
    demo: bool

    @property
    def public_bytes(self) -> bytes:
        return self.private.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )

    @property
    def public_b64(self) -> str:
        return _b64(self.public_bytes)

    @property
    def key_id(self) -> str:
        """A short name for the key, printed in the payload so a verifier can pick it."""
        return hashlib.sha256(self.public_bytes).hexdigest()[:8]


@dataclass(frozen=True)
class SignedCode:
    text: str  # What the QR holds.
    human_code: str  # Eight characters a clerk can read over the phone.
    hashed_fields: tuple[str, ...]  # Values that did not fit and went in as a hash.


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as exc:
        raise VerifyError("bad_format") from exc


def load_key(encoded: str | None) -> SigningKey:
    """The signing key from ``VERIFY_SIGNING_KEY``, or a new demo key.

    The setting is the 32-byte private key in base64 (plain or url-safe). A
    value that cannot be read is an error; silently using a demo key in its
    place would hide a wrong deployment.
    """
    if not encoded or not encoded.strip():
        # The demo key is fixed and public on purpose. A key made at start-up
        # would die with the process: a sheet printed before a restart, or by
        # another serverless instance, would then fail to verify. Anyone can
        # sign with this key, which is exactly why every such code says "demo".
        seed = hashlib.sha256(b"bolo-seva demo verify key v1").digest()
        return SigningKey(Ed25519PrivateKey.from_private_bytes(seed), demo=True)
    try:
        raw = base64.b64decode(encoded.strip().replace("-", "+").replace("_", "/") + "==")
        return SigningKey(Ed25519PrivateKey.from_private_bytes(raw), demo=False)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("VERIFY_SIGNING_KEY is not a base64 Ed25519 private key") from exc


def new_key_b64() -> str:
    """A fresh private key in the form ``VERIFY_SIGNING_KEY`` expects."""
    raw = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode("ascii")


def _printable(field_type: FieldType | None, value: FieldValue) -> str | bool | int:
    """The value as the QR may carry it. Aadhaar and PAN are masked here, once."""
    if isinstance(value, bool):
        return value
    if field_type is FieldType.AADHAAR:
        return mask_aadhaar(str(value))
    if field_type is FieldType.PAN:
        return mask_pan(str(value).upper())
    if isinstance(value, int):
        return value
    return str(value)


def build_payload(
    pack: FormPack,
    service_id: str | None,
    values: Mapping[str, FieldValue],
    language: str,
    key: SigningKey,
    *,
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """Collect what goes in the QR: the form, the time and every printed value."""
    when = (now or dt.datetime.now(dt.timezone.utc)).replace(microsecond=0)
    data: dict[str, Any] = {}
    for field in pack.fieldmap.fields:
        if field.render.leave_blank:
            continue
        value = values.get(field.id)
        if value is None or value == "":
            continue
        data[field.id] = _printable(field.type, value)
    payload: dict[str, Any] = {
        "v": VERSION,
        "f": pack.form_id,
        # The PDF the values were printed on. An old QR still names its own version.
        "fv": pack.source.sha256[:12],
        "s": service_id or "",
        "t": when.isoformat(),
        "l": language,
        "k": key.key_id,
        "d": data,
    }
    if key.demo:
        payload["demo"] = True
    if pack.auto_mapped:
        payload["auto"] = True  # Nobody reviewed this form's map.
    return payload


def _encode(payload: Mapping[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return _b64(zlib.compress(canonical.encode("utf-8"), 9))


def _fit(payload: dict[str, Any], limit: int) -> tuple[str, list[str]]:
    """Encode the payload; while it is too long, swap the longest text for its hash.

    A hash still lets the clerk's screen say "this box is covered by the
    signature" without the QR growing past what a phone can scan.
    """
    hashed: list[str] = []
    data = dict(payload["d"])
    while True:
        encoded = _encode({**payload, "d": data})
        # 86 characters of signature, one dot.
        if len(PREFIX) + len(encoded) + 87 <= limit:
            return encoded, hashed
        texts = [
            (len(v), k) for k, v in data.items() if isinstance(v, str) and not v.startswith(HASH_MARK)
        ]
        if not texts:
            return encoded, hashed  # Nothing left to shorten; the caller sees the length.
        _, longest = max(texts)
        digest = hashlib.sha256(data[longest].encode("utf-8")).hexdigest()[:16]
        data[longest] = HASH_MARK + digest
        hashed.append(longest)


def sign(payload: dict[str, Any], key: SigningKey, *, limit: int = MAX_QR_CHARS) -> SignedCode:
    """Sign a payload and return the QR text."""
    encoded, hashed = _fit(payload, limit)
    signature = _b64(key.private.sign((PREFIX + encoded).encode("ascii")))
    return SignedCode(
        text=f"{PREFIX}{encoded}.{signature}",
        human_code=signature[:8].upper(),
        hashed_fields=tuple(hashed),
    )


def make_code(
    pack: FormPack,
    service_id: str | None,
    values: Mapping[str, FieldValue],
    language: str,
    key: SigningKey,
    *,
    now: dt.datetime | None = None,
) -> SignedCode:
    """Build and sign the code for one filled form. The call the cover sheet makes."""
    return sign(build_payload(pack, service_id, values, language, key, now=now), key)


def verify(text: str, public_key: bytes) -> dict[str, Any]:
    """Check a QR text against a public key and return its payload.

    Raises ``VerifyError`` with ``bad_format``, ``bad_signature`` or
    ``bad_payload``. The signature is checked before anything is decompressed.
    """
    text = text.strip()
    if not text.startswith(PREFIX) or "." not in text:
        raise VerifyError("bad_format")
    encoded, _, signature = text[len(PREFIX):].rpartition(".")
    if not encoded or not signature:
        raise VerifyError("bad_format")
    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(
            _unb64(signature), (PREFIX + encoded).encode("ascii")
        )
    except (InvalidSignature, ValueError, UnicodeEncodeError) as exc:
        raise VerifyError("bad_signature") from exc
    try:
        inflater = zlib.decompressobj()
        raw = inflater.decompress(_unb64(encoded), MAX_PAYLOAD_BYTES)
        if inflater.unconsumed_tail:
            raise VerifyError("bad_payload")
        payload = json.loads(raw.decode("utf-8"))
    except (zlib.error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerifyError("bad_payload") from exc
    if not isinstance(payload, dict) or payload.get("v") != VERSION or not isinstance(payload.get("d"), dict):
        raise VerifyError("bad_payload")
    return payload


def verify_url(base_url: str, code: SignedCode) -> str:
    """The link the QR holds, so any phone camera opens the verify page.

    The code rides after ``#``. A browser never sends a fragment to a server,
    so the values stay on the clerk's device.
    """
    return f"{base_url.rstrip('/')}/verify#{code.text}"


def matches_hash(value: str, hashed: str) -> bool:
    """True when a value read from the paper equals a hashed QR entry."""
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
    return hashed == HASH_MARK + digest
