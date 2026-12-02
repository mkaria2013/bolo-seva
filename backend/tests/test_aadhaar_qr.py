"""The Aadhaar Secure QR (plan F-6): decode, signature, mapping, the endpoint.

Every code here is SYNTHETIC: a made-up person, a key pair generated in this
file, the layout of UIDAI's 2019 specification. No real person's QR is used.
"""

from __future__ import annotations

import datetime as dt
import gzip
import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from app.config import Settings
from app.forms.pack import load_all
from app.main import create_app
from app.ocr import aadhaar_qr
from app.ocr.aadhaar_qr import AadhaarQrError, decode, prefill_for, verify

# A made-up person. The address is nowhere.
PERSON = {
    "reference_id": "9012" + "20261202101500123",
    "name": "Sample Kumar Nobody",
    "dob": "15-08-1990",
    "gender": "M",
    "care_of": "S/O: Sample Senior Nobody",
    "district": "Nowhere District",
    "landmark": "Near Sample Temple",
    "house": "12",
    "location": "Sample Nagar",
    "pincode": "380001",
    "post_office": "Sample PO",
    "state": "Gujarat",
    "street": "Sample Road",
    "subdistrict": "Nowhere Taluka",
    "vtc": "Sampleville",
}
ORDER = (
    "reference_id", "name", "dob", "gender", "care_of", "district", "landmark", "house",
    "location", "pincode", "post_office", "state", "street", "subdistrict", "vtc",
)  # fmt: skip
PHOTO = b"\xff\x4f\xff\x51" + bytes(range(256)) * 3  # starts like a JPEG 2000 stream


@pytest.fixture(scope="module")
def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="module")
def other_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _certificate(private: rsa.RSAPrivateKey) -> bytes:
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "TEST ONLY - not UIDAI")])
    now = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(private.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + dt.timedelta(days=365))
        .sign(private, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


def _signed_bytes(person: dict[str, str], version: str | None = None, indicator: str = "0") -> bytes:
    """The decompressed bytes before the signature, in the documented order."""
    parts = ([version] if version else []) + [indicator] + [person[k] for k in ORDER]
    if version:
        parts.append("4321")  # last 4 digits of the mobile number (made up)
    text = b"".join(p.encode("iso-8859-1") + b"\xff" for p in parts)
    hashes_ = b"\x11" * 32 * {"0": 0, "1": 1, "2": 1, "3": 2}[indicator]
    return text + PHOTO + hashes_


def _digits(number: int) -> str:
    """str(number) in pieces: Python refuses more than 4,300 digits at once."""
    pieces: list[str] = []
    while number:
        number, rest = divmod(number, 10**4000)
        pieces.append(str(rest).zfill(4000) if number else str(rest))
    return "".join(reversed(pieces)) or "0"


def _pack(data: bytes) -> str:
    return _digits(int.from_bytes(gzip.compress(data), "big"))


def make_qr(
    private: rsa.RSAPrivateKey,
    person: dict[str, str] | None = None,
    version: str | None = None,
    indicator: str = "0",
) -> str:
    signed = _signed_bytes(person or PERSON, version, indicator)
    signature = private.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    assert len(signature) == 256
    return _pack(signed + signature)


def tampered_qr(private: rsa.RSAPrivateKey) -> str:
    """A genuine signature on one name, pasted onto another name."""
    signed = _signed_bytes(PERSON)
    signature = private.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    forged = _signed_bytes({**PERSON, "name": "Someone Else Entirely"})
    return _pack(forged + signature)


# --- decode -----------------------------------------------------------------


def test_decode_reads_every_documented_field(key):
    qr = decode(make_qr(key))
    assert qr.version is None
    assert qr.name == "Sample Kumar Nobody"
    assert qr.dob == "1990-08-15"
    assert qr.gender == "M"
    assert qr.aadhaar_last4 == "9012"
    assert (qr.house, qr.street, qr.landmark, qr.location) == ("12", "Sample Road", "Near Sample Temple", "Sample Nagar")
    assert (qr.vtc, qr.subdistrict, qr.district, qr.state) == ("Sampleville", "Nowhere Taluka", "Nowhere District", "Gujarat")
    assert (qr.pincode, qr.post_office, qr.care_of) == ("380001", "Sample PO", "S/O: Sample Senior Nobody")


@pytest.mark.parametrize("version", ["V2", "V3", "V4"])
def test_decode_accepts_the_versioned_layout(key, version):
    qr = decode(make_qr(key, version=version, indicator="2"))
    assert qr.version == version
    assert (qr.name, qr.dob, qr.vtc, qr.pincode) == ("Sample Kumar Nobody", "1990-08-15", "Sampleville", "380001")


@pytest.mark.parametrize("indicator", ["0", "1", "2", "3"])
def test_the_email_and_mobile_hashes_do_not_disturb_the_fields(key, indicator):
    qr = decode(make_qr(key, indicator=indicator))
    assert qr.name == "Sample Kumar Nobody" and qr.vtc == "Sampleville"


def test_the_record_holds_no_photo_and_no_full_number(key):
    qr = decode(make_qr(key))
    assert len(qr.signed_digest) == 32 and len(qr.signature) == 256
    for value in vars(qr).values():
        if isinstance(value, bytes):
            assert PHOTO[:16] not in value
    shown = repr(qr)
    assert "signature" not in shown and "signed_digest" not in shown
    assert "901220261202" not in shown  # the reference id is cut to the last four digits


@pytest.mark.parametrize(
    ("raw", "iso"),
    [("15-08-1990", "1990-08-15"), ("15/08/1990", "1990-08-15"), ("1990-08-15", "1990-08-15"), ("1990", ""), ("", "")],
)
def test_date_of_birth_forms(key, raw, iso):
    assert decode(make_qr(key, {**PERSON, "dob": raw})).dob == iso


def test_a_code_longer_than_4300_digits_decodes_and_verifies(key):
    """A photo does not compress, so a real code is long. Python's int() limit must not stop it."""
    import hashlib

    noise = b"".join(hashlib.sha256(bytes([i])).digest() for i in range(70))  # 2,240 bytes that do not compress
    signed = _signed_bytes(PERSON) + noise
    text = _pack(signed + key.sign(signed, padding.PKCS1v15(), hashes.SHA256()))
    assert 4300 < len(text) < aadhaar_qr.MAX_QR_DIGITS
    qr = decode(text)
    assert qr.name == "Sample Kumar Nobody"
    assert verify(qr, _certificate(key)) is True


def test_spaces_and_line_breaks_around_the_digits_are_ignored(key):
    text = make_qr(key)
    assert decode(f"  {text[:500]}\n{text[500:]}  ").name == "Sample Kumar Nobody"


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "https://example.com/pay?id=1",
        '<?xml version="1.0"?><PrintLetterBarcodeData name="x"/>',  # the old, unsigned Aadhaar QR
        "12345",
        "9" * 600,  # digits, but not a GZIP stream
        "१२३४५६७८९०" * 30,  # digits of another script
    ],
)
def test_other_codes_are_refused_as_not_an_aadhaar_qr(text):
    with pytest.raises(AadhaarQrError) as err:
        decode(text)
    assert err.value.code == "not_aadhaar_qr"
    assert text[:20] not in err.value.message or not text


def test_a_cut_code_is_damaged(key):
    signed = _signed_bytes(PERSON)
    cut = gzip.compress(signed + b"\x00" * 256)[:-40]
    with pytest.raises(AadhaarQrError) as err:
        decode(_digits(int.from_bytes(cut, "big")))
    assert err.value.code == "damaged"


def test_too_few_fields_is_damaged():
    data = b"0\xffREF\xffOnly A Name\xff" + b"\x00" * 300
    with pytest.raises(AadhaarQrError) as err:
        decode(_pack(data))
    assert err.value.code == "damaged"


def test_gzip_of_something_else_is_not_an_aadhaar_qr():
    with pytest.raises(AadhaarQrError) as err:
        decode(_pack(b"just some text, no delimiter" * 20))
    assert err.value.code == "not_aadhaar_qr"


def test_a_decompression_bomb_is_refused():
    bomb = _pack(b"\x00" * (20 * 1024 * 1024))  # 20 MB of zeros in about 20 kB
    assert len(bomb) > aadhaar_qr.MAX_QR_DIGITS  # refused by length before any work
    with pytest.raises(AadhaarQrError) as err:
        decode(bomb)
    assert err.value.code == "too_large"
    small = _pack(b"\x00" * (aadhaar_qr.MAX_DECOMPRESSED_BYTES + 1))  # short text, too much data
    assert len(small) < aadhaar_qr.MAX_QR_DIGITS
    with pytest.raises(AadhaarQrError) as err:
        decode(small)
    assert err.value.code == "too_large"


# --- verify -----------------------------------------------------------------


def test_a_genuine_signature_verifies(key):
    assert verify(decode(make_qr(key)), _certificate(key)) is True
    assert verify(decode(make_qr(key, version="V2", indicator="3")), _certificate(key)) is True


def test_der_certificate_and_bare_public_key_also_work(key):
    qr = decode(make_qr(key))
    der = x509.load_pem_x509_certificate(_certificate(key)).public_bytes(serialization.Encoding.DER)
    pem_key = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    assert verify(qr, der) is True
    assert verify(qr, pem_key) is True


def test_a_tampered_code_does_not_verify(key):
    assert verify(decode(tampered_qr(key)), _certificate(key)) is False


def test_another_signer_does_not_verify(key, other_key):
    assert verify(decode(make_qr(other_key)), _certificate(key)) is False


def test_no_certificate_means_not_checked(key):
    qr = decode(make_qr(key))
    assert verify(qr, None) is None
    assert verify(qr, b"") is None
    assert verify(qr, b"this is not a certificate") is None  # unusable: never "false", never "true"
    assert aadhaar_qr.load_certificate(None) is None
    assert aadhaar_qr.load_certificate("/no/such/file.cer") is None


# --- mapping ----------------------------------------------------------------


def test_prefill_for_a_form_with_one_name_box(key):
    got = prefill_for(decode(make_qr(key)), ["full_name", "dob", "gender", "guardian_name"])
    assert got == {"full_name": "Sample Kumar Nobody", "dob": "15-08-1990", "gender": "Male"}


def test_prefill_splits_the_name_and_the_address_for_the_account_form(key):
    pack = load_all().get("bob_aof_individual")
    assert pack is not None
    got = prefill_for(decode(make_qr(key)), [f.id for f in pack.fieldmap.fields])
    assert got["applicant_first_name"] == "Sample"
    assert got["applicant_middle_name"] == "Kumar"
    assert got["applicant_last_name"] == "Nobody"
    assert got["address_line_1"] == "12, Sample Road"
    assert got["address_line_2"] == "Near Sample Temple, Sample Nagar"
    assert got["address_line_3"] == "Sampleville, Nowhere District"
    assert got["address_pincode"] == "380001"
    # Never guessed: the father's name, the Aadhaar number, anything about someone else.
    assert not any(k.startswith(("father", "mother", "nominee", "aadhaar", "perm_", "comm_")) for k in got)


def test_prefill_keeps_the_town_out_of_the_street_when_the_form_has_town_boxes(key):
    got = prefill_for(decode(make_qr(key)), ["full_name", "address", "city", "district", "state", "pincode"])
    assert got["address"] == "12, Sample Road, Near Sample Temple, Sample Nagar"
    assert (got["city"], got["district"], got["state"], got["pincode"]) == ("Sampleville", "Nowhere District", "Gujarat", "380001")


def test_a_name_without_a_middle_box_keeps_its_middle_words(key):
    got = prefill_for(decode(make_qr(key)), ["first_name", "last_name"])
    assert got == {"first_name": "Sample Kumar", "last_name": "Nobody"}


def test_every_prefilled_value_passes_the_engines_own_checks(key):
    """The values are sent as typed answers, so the form's extractor must take them."""
    from app.agent.extract import extract

    qr = decode(make_qr(key))
    for form_id in ("bob_aof_individual", "bob_pmjjby_consent", "mock_demo_form"):
        pack = load_all().get(form_id)
        assert pack is not None
        for field_id, value in prefill_for(qr, [f.id for f in pack.fieldmap.fields]).items():
            result = extract(pack.fieldmap.get(field_id), value, values={}, today=dt.date(2026, 12, 2))
            assert result.ok, (form_id, field_id)


# --- the endpoint -----------------------------------------------------------


def _client(packs: Path, env: dict[str, str] | None = None) -> Iterator[TestClient]:
    with TestClient(create_app(settings=Settings.from_env(env or {}), packs_dir=packs)) as c:
        yield c


@pytest.fixture
def plain(mock_packs: Path) -> Iterator[TestClient]:
    """No certificate installed: the keyless start."""
    yield from _client(mock_packs)


@pytest.fixture
def with_cert(mock_packs: Path, tmp_path: Path, key) -> Iterator[TestClient]:
    path = tmp_path / "test_only.cer"
    path.write_bytes(_certificate(key))
    yield from _client(mock_packs, {"AADHAAR_QR_CERT_PATH": str(path)})


def _post(client: TestClient, sid: str, text: str):
    return client.post(f"/api/sessions/{sid}/documents/aadhaar-qr", json={"qr_text": text})


def _session(client: TestClient) -> str:
    return client.post("/api/sessions", json={"form_id": "mock_demo_form"}).json()["session_id"]


def test_endpoint_without_a_certificate_says_not_verified(plain: TestClient, key):
    r = _post(plain, _session(plain), make_qr(key))
    assert r.status_code == 200
    body = r.json()
    assert body["verified"] is None
    assert any("not checked" in issue for issue in body["issues"])
    # The same shape as the document photo endpoint, plus the two new keys.
    assert set(body) == {
        "doc_type", "readable", "fields", "issues", "provider", "keyless", "fallback_reason", "stored",
        "verified", "prefill",
    }  # fmt: skip
    assert body["doc_type"] == "aadhaar" and body["readable"] is True and body["stored"] is False
    assert body["provider"] == "aadhaar_qr"
    assert body["fields"]["full_name"] == {"value": "Sample Kumar Nobody", "confidence": 1.0}
    assert body["fields"]["dob"]["value"] == "1990-08-15"
    assert body["fields"]["gender"]["value"] == "male"
    assert body["prefill"] == {"full_name": "Sample Kumar Nobody", "dob": "15-08-1990", "gender": "Male"}


def test_endpoint_with_a_certificate_verifies(with_cert: TestClient, key):
    body = _post(with_cert, _session(with_cert), make_qr(key, version="V2")).json()
    assert body["verified"] is True and body["issues"] == []
    assert body["prefill"]["full_name"] == "Sample Kumar Nobody"


def test_a_tampered_code_gives_no_value_at_all(with_cert: TestClient, key):
    r = _post(with_cert, _session(with_cert), tampered_qr(key))
    assert r.status_code == 200
    body = r.json()
    assert body["verified"] is False and body["readable"] is False
    assert body["fields"] == {} and body["prefill"] == {}
    assert "Someone Else" not in r.text


def test_the_response_never_holds_an_aadhaar_number_or_the_photo(plain: TestClient, key):
    r = _post(plain, _session(plain), make_qr(key))
    assert "9012" not in r.text  # not even the last four digits: the number is asked by voice
    assert "aadhaar" not in r.json()["fields"]
    assert "20261202101500123" not in r.text


def test_the_endpoint_does_not_write_to_the_session(plain: TestClient, key):
    sid = _session(plain)
    before = plain.get(f"/api/sessions/{sid}").json()
    _post(plain, sid, make_qr(key))
    after = plain.get(f"/api/sessions/{sid}").json()
    assert after == before and after["values"] == {}
    state = plain.app.state.engine.get(sid)
    dumped = state.model_dump_json()
    assert "Sample Kumar" not in dumped and "Sampleville" not in dumped


def test_a_form_not_chosen_yet_still_gets_answers(mock_packs: Path, tmp_path: Path, key):
    """Two packs: the engine asks which form first, so the session has no form yet."""
    import shutil

    from app.forms.pack import PACKS_DIR

    root = tmp_path / "packs"
    shutil.copytree(mock_packs / "mock_demo_form", root / "mock_demo_form")
    shutil.copytree(PACKS_DIR / "bob_aof_individual", root / "bob_aof_individual")
    for client in _client(root):
        sid = client.post("/api/sessions").json()["session_id"]
        prefill = _post(client, sid, make_qr(key)).json()["prefill"]
        assert prefill["full_name"] == "Sample Kumar Nobody"
        assert prefill["applicant_first_name"] == "Sample"


def test_bad_input_is_refused_with_a_code(plain: TestClient, key):
    sid = _session(plain)
    r = _post(plain, sid, "upi://pay?pa=someone@bank")
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_aadhaar_qr"
    assert "someone@bank" not in r.text
    r = _post(plain, sid, "7" * (aadhaar_qr.MAX_QR_DIGITS + 500))
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    assert "7777777" not in r.text  # the validation error does not echo the input
    r = _post(plain, sid, _pack(b"\x00" * (aadhaar_qr.MAX_DECOMPRESSED_BYTES + 1)))
    assert r.status_code == 413 and r.json()["error"]["code"] == "too_large"
    assert plain.post(f"/api/sessions/{sid}/documents/aadhaar-qr", json={}).status_code == 422


def test_unknown_session_is_404(plain: TestClient, key):
    r = _post(plain, "no-such-session", make_qr(key))
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_the_endpoint_is_rate_limited(plain: TestClient, key):
    sid = _session(plain)
    text = make_qr(key)
    codes = [_post(plain, sid, text).status_code for _ in range(14)]
    assert codes[:12] == [200] * 12 and codes[-1] == 429


def test_no_log_line_holds_a_value_or_the_payload(plain: TestClient, key, caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.DEBUG)
    text = make_qr(key)
    _post(plain, _session(plain), text)
    _post(plain, _session(plain), "upi://pay?pa=someone@bank")
    assert any("Aadhaar QR read" in r.getMessage() for r in caplog.records)
    for record in caplog.records:
        line = record.getMessage() + str(record.args)
        for secret in ("Sample Kumar", "Nobody", "Sampleville", "380001", "9012", text[:40], "someone@bank"):
            assert secret not in line


def test_the_scanned_name_is_confirmed_like_any_answer(plain: TestClient, key):
    """The desk sends each prefilled value as a typed answer: read back, then a yes."""
    sid = _session(plain)
    prefill = _post(plain, sid, make_qr(key)).json()["prefill"]

    def turn(text: str) -> dict:
        return plain.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"}).json()

    asked = turn("હા")  # consent
    assert asked["current_field"] == "full_name"
    heard = turn(prefill["full_name"])
    assert heard["needs_confirm"] is True  # read back; nothing is written yet
    assert plain.app.state.engine.get(sid).values.get("full_name") in (None, "")
    after = turn("હા")
    assert plain.get(f"/api/sessions/{sid}").json()["values"]["full_name"] == "SAMPLE KUMAR NOBODY"
    assert after["current_field"] == "dob"
    turn(prefill["dob"])
    turn("હા")
    assert plain.get(f"/api/sessions/{sid}").json()["values"]["dob"] == "1990-08-15"
