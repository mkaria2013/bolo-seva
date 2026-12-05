"""The Secure QR code printed on an Aadhaar card or letter (plan F-6).

A name spelled from speech is the box most often wrong, and a bank refuses a
form whose name does not match the ID. The QR code carries the name, the date
of birth, the gender and the address exactly as UIDAI printed them.

Layout, from UIDAI's "Secure QR Code Specification" (March 2019):

1. The QR text is one large base-10 number.
2. The number, as big-endian bytes, is a GZIP stream.
3. The decompressed bytes hold text fields, each ended by the byte 255, read as
   ISO-8859-1, in this order: the email/mobile indicator (0 to 3), reference id
   (last 4 digits of the Aadhaar number, then a time stamp), name, date of
   birth, gender, care of, district, landmark, house, location, PIN code, post
   office, state, street, sub district, VTC (village, town or city).
4. Then the photo (JPEG 2000), then up to two 32-byte hashes (email, mobile).
5. The last 256 bytes are the signature: SHA256withRSA over everything before.

Newer codes start with a version field ("V2", "V3", ...) before the indicator
and add the last 4 digits of the mobile number after the VTC. UIDAI's 2019
document does not describe that layout; it is taken from open-source readers
(pyaadhaar) and is the less certain part of this module.

Privacy rules:

* The full Aadhaar number is not in the code and is never rebuilt here.
* The photo and the hashes are never kept: ``decode`` keeps a SHA-256 of the
  signed bytes, which is all the signature check needs.
* Nothing here logs a value, the payload or a name.
* ``verify`` answers ``None`` with no certificate. The caller must then say
  "not verified" and never claim the details are genuine.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
import zlib
from collections.abc import Iterable
from dataclasses import dataclass, field

# A QR code holds at most 7,089 digits (version 40, lowest error correction).
MAX_QR_DIGITS = 8000
# A real code decompresses to a few kilobytes (text and a tiny photo).
MAX_DECOMPRESSED_BYTES = 64 * 1024
SIGNATURE_BYTES = 256
# The text fields end long before this. Past it, the bytes are not a Secure QR.
_TEXT_LIMIT = 4096
_DELIMITER = 0xFF
_GZIP_MAGIC = b"\x1f\x8b"
_VERSION = re.compile(r"V\d{1,2}")

# The sixteen text fields of the 2019 specification, in order.
_FIELDS = (
    "indicator",
    "reference_id",
    "name",
    "dob",
    "gender",
    "care_of",
    "district",
    "landmark",
    "house",
    "location",
    "pincode",
    "post_office",
    "state",
    "street",
    "subdistrict",
    "vtc",
)


class AadhaarQrError(ValueError):
    """The text is not a readable Aadhaar Secure QR. ``code`` says why.

    * ``not_aadhaar_qr``: another QR code (a payment code, a web link, the old
      Aadhaar XML code).
    * ``damaged``: it starts like a Secure QR but cannot be read to the end.
    * ``too_large``: more data than any Aadhaar code holds.

    The message never quotes the input.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AadhaarQr:
    """What the code says. No photo, no hash, no full Aadhaar number."""

    version: str | None  # "V2", ... or None for the 2019 layout
    aadhaar_last4: str  # the first four characters of the reference id
    name: str
    dob: str  # YYYY-MM-DD, or "" when the code holds a year only
    gender: str  # "M", "F", "T" or ""
    care_of: str = ""
    district: str = ""
    landmark: str = ""
    house: str = ""
    location: str = ""
    pincode: str = ""
    post_office: str = ""
    state: str = ""
    street: str = ""
    subdistrict: str = ""
    vtc: str = ""
    # For the signature check only. Kept out of repr so a stray log line shows neither.
    signed_digest: bytes = field(default=b"", repr=False, compare=False)
    signature: bytes = field(default=b"", repr=False, compare=False)


# ---------------------------------------------------------------------------
# Decode
# ---------------------------------------------------------------------------


def _inflate(data: bytes) -> bytes:
    """GZIP-decompress with a size cap, so a small "bomb" cannot fill the memory."""
    inflater = zlib.decompressobj(wbits=31)
    try:
        out = inflater.decompress(data, MAX_DECOMPRESSED_BYTES + 1)
    except zlib.error as exc:
        raise AadhaarQrError("damaged", "The QR code is damaged. Scan it again.") from exc
    if len(out) > MAX_DECOMPRESSED_BYTES or inflater.unconsumed_tail:
        raise AadhaarQrError("too_large", "This QR code holds more data than an Aadhaar code.")
    if not inflater.eof:
        raise AadhaarQrError("damaged", "The QR code is cut short. Scan it again.")
    return out


def _clean(raw: bytes) -> str:
    """One text field. The specification says ISO-8859-1; control characters are dropped."""
    text = raw.decode("iso-8859-1")
    return " ".join("".join(ch for ch in text if ch.isprintable()).split())


def _iso_date(text: str) -> str:
    """``DD-MM-YYYY`` (the specification's sample), ``DD/MM/YYYY`` or ISO. Else ""."""
    for pattern in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(text, pattern).date().isoformat()
        except ValueError:
            continue
    return ""  # a year only, or nothing: the date is asked by voice


def _gender(text: str) -> str:
    letter = text[:1].upper()
    return letter if letter in ("M", "F", "T") else ""


def decode(qr_text: str) -> AadhaarQr:
    """Read the text of a scanned QR code. Pure: no file, no network, no log.

    Raises ``AadhaarQrError`` for anything that is not a readable Secure QR.
    """
    text = "".join((qr_text or "").split())
    if len(text) > MAX_QR_DIGITS:
        raise AadhaarQrError("too_large", "This QR code holds more data than an Aadhaar code.")
    # isascii first: str.isdigit is also true for digits of other scripts.
    if len(text) < 100 or not (text.isascii() and text.isdigit()):
        raise AadhaarQrError("not_aadhaar_qr", "This is not the QR code of an Aadhaar card.")
    # In pieces: Python refuses int() of more than 4,300 digits at once, and a
    # code with a photo is longer than that.
    number = 0
    for start in range(0, len(text), 4000):
        piece = text[start : start + 4000]
        number = number * 10 ** len(piece) + int(piece)
    packed = number.to_bytes((number.bit_length() + 7) // 8, "big")
    if not packed.startswith(_GZIP_MAGIC):
        raise AadhaarQrError("not_aadhaar_qr", "This is not the QR code of an Aadhaar card.")
    data = _inflate(packed)
    if len(data) <= SIGNATURE_BYTES:
        raise AadhaarQrError("damaged", "The QR code is damaged. Scan it again.")

    signed, signature = data[:-SIGNATURE_BYTES], data[-SIGNATURE_BYTES:]
    head = signed[:_TEXT_LIMIT]
    first_end = head.find(_DELIMITER)
    if first_end < 0:
        raise AadhaarQrError("not_aadhaar_qr", "This is not the QR code of an Aadhaar card.")
    first = _clean(head[:first_end])
    versioned = _VERSION.fullmatch(first) is not None
    if not versioned and first not in ("0", "1", "2", "3"):
        raise AadhaarQrError("not_aadhaar_qr", "This is not the QR code of an Aadhaar card.")

    wanted = len(_FIELDS) + (1 if versioned else 0)
    parts = head.split(bytes([_DELIMITER]), wanted)
    if len(parts) <= wanted:  # fewer delimiters than fields
        raise AadhaarQrError("damaged", "The QR code is damaged. Scan it again.")
    values = [_clean(p) for p in parts[:wanted]]
    if versioned:
        values = values[1:]
    got = dict(zip(_FIELDS, values, strict=True))

    if got["indicator"] not in ("0", "1", "2", "3") or not got["name"]:
        raise AadhaarQrError("damaged", "The QR code is damaged. Scan it again.")
    reference = got["reference_id"]
    pincode = got["pincode"] if re.fullmatch(r"[1-9]\d{5}", got["pincode"]) else ""
    return AadhaarQr(
        version=first if versioned else None,
        aadhaar_last4=reference[:4] if reference[:4].isdigit() else "",
        name=got["name"],
        dob=_iso_date(got["dob"]),
        gender=_gender(got["gender"]),
        care_of=got["care_of"],
        district=got["district"],
        landmark=got["landmark"],
        house=got["house"],
        location=got["location"],
        pincode=pincode,
        post_office=got["post_office"],
        state=got["state"],
        street=got["street"],
        subdistrict=got["subdistrict"],
        vtc=got["vtc"],
        # The photo and the hashes end here: only their digest is kept.
        signed_digest=hashlib.sha256(signed).digest(),
        signature=signature,
    )


# ---------------------------------------------------------------------------
# Verify
# ---------------------------------------------------------------------------


def _public_key(certificate: bytes):  # noqa: ANN202 - an RSA public key, or None
    """The RSA key of an X.509 certificate (PEM or DER) or of a PEM public key."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
    except ImportError:
        return None
    loaders = (
        lambda b: x509.load_pem_x509_certificate(b).public_key(),
        lambda b: x509.load_der_x509_certificate(b).public_key(),
        serialization.load_pem_public_key,
    )
    for load in loaders:
        try:
            key = load(certificate)
        except Exception:  # noqa: BLE001 - each loader fails in its own way; try the next
            continue
        return key if isinstance(key, rsa.RSAPublicKey) else None
    return None


def verify(qr: AadhaarQr, certificate: bytes | None) -> bool | None:
    """Was this code signed by the holder of ``certificate``?

    ``True`` or ``False`` with a usable certificate. ``None`` with none: the
    signature was not checked, and the caller must say so.

    The certificate's validity dates are not enforced: a card printed years
    ago was signed by a certificate that has since expired, and is still a
    genuine card. Whoever installs the certificate decides to trust it.
    """
    if not certificate:
        return None
    key = _public_key(certificate)
    if key is None:
        return None
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, utils

    if len(qr.signature) != SIGNATURE_BYTES or len(qr.signed_digest) != 32:
        return False
    try:
        # SHA256withRSA (PKCS#1 v1.5), over the digest kept by ``decode``.
        key.verify(qr.signature, qr.signed_digest, padding.PKCS1v15(), utils.Prehashed(hashes.SHA256()))
    except (InvalidSignature, ValueError):
        return False
    return True


def load_certificate(path: str | None) -> bytes | None:
    """The bytes of the configured certificate file, or None. Never raises."""
    if not path:
        return None
    try:
        with open(path, "rb") as handle:
            return handle.read(64 * 1024) or None
    except OSError:
        return None


# ---------------------------------------------------------------------------
# Map onto a form
# ---------------------------------------------------------------------------

GENDER_WORD = {"M": "Male", "F": "Female", "T": "Transgender"}

# Field ids that take the whole name, and the ids that take it in parts.
_FULL_NAME_IDS = ("full_name", "full_name_as_per_id", "applicant_name", "customer_name", "name")
_NAME_PART_IDS = (
    ("applicant_first_name", "applicant_middle_name", "applicant_last_name"),
    ("first_name", "middle_name", "last_name"),
)
_DOB_IDS = ("dob", "date_of_birth")
_GENDER_IDS = ("gender", "sex")
_PINCODE_IDS = ("address_pincode", "pincode", "pin_code")


def _join(*parts: str) -> str:
    return ", ".join(p for p in parts if p)


def full_address(qr: AadhaarQr) -> str:
    """The address in the order it is printed on the card."""
    return _join(
        qr.house, qr.street, qr.landmark, qr.location, qr.vtc, qr.post_office,
        qr.subdistrict, qr.district, qr.state, qr.pincode,
    )  # fmt: skip


def document_fields(qr: AadhaarQr) -> dict[str, str]:
    """The values under the document reader's field names (``app.ocr.models.KNOWN_FIELDS``)."""
    out = {
        "full_name": qr.name,
        "dob": qr.dob,
        "gender": {"M": "male", "F": "female", "T": "transgender"}.get(qr.gender, ""),
        "address": full_address(qr),
    }
    return {k: v for k, v in out.items() if v}


def prefill_for(qr: AadhaarQr, field_ids: Iterable[str] | None) -> dict[str, str]:
    """Field id of this form -> the answer to offer for it.

    ``field_ids``: the boxes of the form being filled. ``None`` when the form
    is not chosen yet: then every id this module knows is answered, and the
    ones the form turns out not to have are simply never asked.

    Each value is only an answer the customer has not had to say: it is sent
    to the engine like a typed answer, so it passes the same checks and the
    same read-back, and waits for the same "yes".

    Only boxes about the customer are filled. A father's or a nominee's name
    is never guessed from "care of", and the Aadhaar number is not in the code.
    """
    have = None if field_ids is None else set(field_ids)

    def has(field_id: str) -> bool:
        return have is None or field_id in have

    out: dict[str, str] = {}
    words = qr.name.split()
    for i in _FULL_NAME_IDS:
        if has(i):
            out[i] = qr.name
    for first, middle, last in _NAME_PART_IDS:
        if not has(first) or not words:
            continue
        if not has(last):
            out[first] = qr.name
            continue
        out[first] = words[0]
        if len(words) > 1:
            out[last] = words[-1]
        between = " ".join(words[1:-1])
        if between and has(middle):
            out[middle] = between
        elif between:  # no box for it: the middle names stay with the first name
            out[first] = f"{words[0]} {between}"

    if qr.dob:
        day = dt.date.fromisoformat(qr.dob).strftime("%d-%m-%Y")
        out.update({i: day for i in _DOB_IDS if has(i)})
    if qr.gender:
        out.update({i: GENDER_WORD[qr.gender] for i in _GENDER_IDS if has(i)})
    if qr.pincode:
        out.update({i: qr.pincode for i in _PINCODE_IDS if has(i)})

    # The address: three lines (a bank's account form), or one line and its own town boxes.
    lines = [_join(qr.house, qr.street), _join(qr.landmark, qr.location), _join(qr.vtc, qr.district)]
    for number, line in enumerate([line for line in lines if line], start=1):
        if has(f"address_line_{number}"):
            out[f"address_line_{number}"] = line
    if has("address"):
        street = _join(qr.house, qr.street, qr.landmark, qr.location)
        town_boxes = have is not None and bool({"city", "district", "state"} & have)
        out["address"] = street if town_boxes and street else full_address(qr)
    for box, value in (("city", qr.vtc), ("district", qr.district), ("state", qr.state)):
        if has(box):
            out[box] = value
    return {k: v for k, v in out.items() if v}
