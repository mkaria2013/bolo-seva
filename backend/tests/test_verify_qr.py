"""The Branch Verify QR: sign, verify, tamper, privacy and size."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from app.forms import verify_qr
from app.forms.pack import PACKS_DIR, load_pack

NOW = dt.datetime(2026, 12, 2, 10, 30, tzinfo=dt.timezone.utc)
AADHAAR = "234567890124"
PAN = "ABCDE1234F"


@pytest.fixture(scope="module")
def mock_pack():
    return load_pack(PACKS_DIR / "mock_demo_form")


@pytest.fixture(scope="module")
def bob_pack():
    return load_pack(PACKS_DIR / "bob_aof_individual")


@pytest.fixture(scope="module")
def key() -> verify_qr.SigningKey:
    return verify_qr.load_key(verify_qr.new_key_b64())


def _values() -> dict:
    return {"full_name": "RAMESH PATEL", "dob": "1991-04-17", "mobile": "9876543210", "pan": PAN}


def test_sign_then_verify_returns_every_printed_value(mock_pack, key) -> None:
    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", key, now=NOW)
    payload = verify_qr.verify(code.text, key.public_bytes)
    assert code.text.startswith("BS1:")
    assert payload["f"] == "mock_demo_form"
    assert payload["s"] == "demo"
    assert payload["t"] == "2026-12-02T10:30:00+00:00"
    assert payload["fv"] == mock_pack.source.sha256[:12]
    assert payload["k"] == key.key_id
    assert payload["d"]["full_name"] == "RAMESH PATEL"
    assert payload["d"]["mobile"] == "9876543210"
    assert "demo" not in payload
    assert len(code.human_code) == 8


def test_a_changed_payload_fails(mock_pack, key) -> None:
    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", key, now=NOW)
    body, _, signature = code.text.rpartition(".")
    other = verify_qr.make_code(
        mock_pack, "demo", {**_values(), "full_name": "SURESH PATEL"}, "gu-IN", key, now=NOW
    )
    forged = other.text.rpartition(".")[0] + "." + signature
    assert forged != code.text and body != other.text.rpartition(".")[0]
    with pytest.raises(verify_qr.VerifyError) as err:
        verify_qr.verify(forged, key.public_bytes)
    assert err.value.code == "bad_signature"


def test_another_key_fails(mock_pack, key) -> None:
    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", key, now=NOW)
    stranger = verify_qr.load_key(None)
    with pytest.raises(verify_qr.VerifyError) as err:
        verify_qr.verify(code.text, stranger.public_bytes)
    assert err.value.code == "bad_signature"


@pytest.mark.parametrize("text", ["", "hello", "BS1:", "BS1:abc", "BS2:abc.def", "BS1:.sig"])
def test_text_that_is_not_our_code_is_a_format_error(text: str, key) -> None:
    with pytest.raises(verify_qr.VerifyError) as err:
        verify_qr.verify(text, key.public_bytes)
    assert err.value.code in {"bad_format", "bad_signature"}


def test_full_aadhaar_and_pan_never_enter_the_code(mock_pack, key) -> None:
    # No bundled pack maps an Aadhaar box yet, so give the specimen one.
    import dataclasses

    from app.forms.models import FieldMap, FieldType

    mobile = mock_pack.fieldmap.get("mobile")
    aadhaar_box = mobile.model_copy(update={"id": "aadhaar", "type": FieldType.AADHAAR})
    pack = dataclasses.replace(
        mock_pack, fieldmap=FieldMap(fields=[*mock_pack.fieldmap.fields, aadhaar_box])
    )
    code = verify_qr.make_code(pack, None, {"aadhaar": AADHAAR, "pan": PAN}, "gu-IN", key, now=NOW)
    payload = verify_qr.verify(code.text, key.public_bytes)
    assert payload["d"]["aadhaar"] == "XXXXXXXX0124"
    assert payload["d"]["pan"] == "XXXXXX234F"
    flat = str(payload)
    assert AADHAAR not in flat and PAN not in flat
    assert not re.search(r"\d{12}", flat)


def test_blank_by_design_and_empty_boxes_are_left_out(mock_pack, key) -> None:
    values = {**_values(), "amount": "", "gender": None}
    payload = verify_qr.build_payload(mock_pack, "demo", values, "en-IN", key, now=NOW)
    assert "amount" not in payload["d"] and "gender" not in payload["d"]
    blank = [f.id for f in mock_pack.fieldmap.fields if f.render.leave_blank]
    assert blank and not any(b in payload["d"] for b in blank)


def test_a_demo_key_says_so_in_the_payload(mock_pack) -> None:
    demo = verify_qr.load_key(None)
    assert demo.demo is True
    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", demo, now=NOW)
    assert verify_qr.verify(code.text, demo.public_bytes)["demo"] is True


def test_a_configured_key_is_stable_and_not_demo() -> None:
    encoded = verify_qr.new_key_b64()
    one, two = verify_qr.load_key(encoded), verify_qr.load_key(encoded)
    assert one.demo is False
    assert one.public_b64 == two.public_b64
    assert one.key_id == two.key_id


def test_a_broken_key_setting_is_an_error_not_a_silent_demo_key() -> None:
    with pytest.raises(ValueError):
        verify_qr.load_key("not-a-key")


def test_the_largest_form_fits_one_scannable_code(bob_pack, key) -> None:
    """Every askable box of the 20-page form, filled to its capacity."""
    values: dict = {}
    for f in bob_pack.fieldmap.fields:
        if f.render.leave_blank or f.type is None:
            continue
        kind = f.type.value
        if kind == "aadhaar":
            values[f.id] = AADHAAR
        elif kind == "pan":
            values[f.id] = PAN
        elif kind == "date":
            values[f.id] = "1991-04-17"
        elif kind in {"mobile_in"}:
            values[f.id] = "9876543210"
        elif kind == "pincode":
            values[f.id] = "380001"
        elif kind == "ifsc":
            values[f.id] = "BARB0AHMEDA"
        elif kind == "inr_amount":
            values[f.id] = 150000
        elif kind == "bool":
            values[f.id] = True
        elif kind == "enum":
            values[f.id] = next(iter(f.options or {"x": None}))
        else:
            values[f.id] = ("RAMESHBHAI KANTILAL PATEL " * 3)[: f.max_chars or 30]
    code = verify_qr.make_code(bob_pack, "savings", values, "gu-IN", key, now=NOW)
    assert len(code.text) <= verify_qr.MAX_QR_CHARS
    payload = verify_qr.verify(code.text, key.public_bytes)
    assert set(payload["d"]) == set(values)


def test_a_value_too_long_for_the_code_goes_in_as_a_hash(mock_pack, key) -> None:
    long_name = "A" + "".join(chr(65 + (i * 7) % 26) for i in range(400))
    payload = verify_qr.build_payload(
        mock_pack, "demo", {**_values(), "full_name": long_name}, "gu-IN", key, now=NOW
    )
    code = verify_qr.sign(payload, key, limit=300)
    assert "full_name" in code.hashed_fields
    stored = verify_qr.verify(code.text, key.public_bytes)["d"]["full_name"]
    assert stored.startswith(verify_qr.HASH_MARK)
    assert verify_qr.matches_hash(long_name, stored)
    assert not verify_qr.matches_hash(long_name + "X", stored)


def test_an_auto_mapped_form_is_marked(key) -> None:
    from app.forms import ingest, pack_builder

    pdf = (Path(PACKS_DIR) / "mock_demo_form" / "form.pdf").read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    code = verify_qr.make_code(pack, "fill", {"full_name": "RAMESH PATEL"}, "gu-IN", key, now=NOW)
    assert verify_qr.verify(code.text, key.public_bytes)["auto"] is True


def test_the_code_draws_as_a_qr_with_reportlab(mock_pack, key) -> None:
    """No new dependency: reportlab's own QR widget must take the text."""
    from reportlab.graphics.barcode.qr import QrCodeWidget

    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", key, now=NOW)
    widget = QrCodeWidget(code.text, barLevel="M")
    left, bottom, right, top = widget.getBounds()
    assert right - left > 0 and top - bottom > 0


# --- wired into the application -------------------------------------------


def test_the_served_public_key_is_the_demo_key_without_a_setting(client) -> None:
    import base64

    body = client.get("/api/verify/public-key").json()
    assert body["algorithm"] == "Ed25519"
    assert body["demo"] is True
    assert len(base64.urlsafe_b64decode(body["public_key"] + "=")) == 32
    assert body["public_key"] == verify_qr.load_key(None).public_b64


def test_the_rendered_pdf_ends_with_a_verify_page(client) -> None:
    """Speak the specimen form to the end; the download carries the Branch Verify page."""
    import io

    from pypdf import PdfReader

    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    r = client.post(f"/api/sessions/{sid}/render", json={})
    assert r.status_code == 200
    pages = PdfReader(io.BytesIO(r.content)).pages
    assert len(pages) == 3  # Summary sheet, the one-page form, the verify page.
    last = pages[-1].extract_text()
    assert "BRANCH VERIFY" in last
    assert "demo key" in last


def test_the_verify_page_link_carries_a_code_that_verifies(mock_pack) -> None:
    import io

    from pypdf import PdfReader

    from app.forms import cover

    key = verify_qr.load_key(None)
    code = verify_qr.make_code(mock_pack, "demo", _values(), "gu-IN", key, now=NOW)
    url = verify_qr.verify_url("http://localhost:8080/", code)
    assert url.startswith("http://localhost:8080/verify#BS1:")
    page = cover.build_verify_page(
        cover.VerifySheet(url=url, human_code=code.human_code, generated="02 December 2026", demo_key=True)
    )
    text = PdfReader(io.BytesIO(page)).pages[0].extract_text()
    assert code.human_code in text
    payload = verify_qr.verify(url.split("#", 1)[1], key.public_bytes)
    assert payload["d"]["full_name"] == "RAMESH PATEL"
