"""D-1: one PDF builder for every way out, and password protection for a file that leaves the device."""

from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from app import demo_seed
from app.forms import protect, render, verify_qr
from app.forms.pack import PACKS_DIR, load_pack
from app.main import create_app

SPOKEN = ["હા", "રમેશભાઈ પટેલ", "હા", "17 એપ્રિલ 1991", "હા", "પુરુષ", "હા", "9876543210", "હા", "હા", "હા, ફોર્મ બનાવો"]


@pytest.fixture(scope="module")
def mock():
    return load_pack(PACKS_DIR / "mock_demo_form")


@pytest.fixture(scope="module")
def neft():
    return load_pack(PACKS_DIR / "bob_neft_rtgs_slip")


def _finished(client) -> str:
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    for text in SPOKEN:
        client.post(f"/api/sessions/{sid}/turn", json={"text": text, "source": "typed"})
    return sid


# --- the shared builder --------------------------------------------------------------


def test_the_builder_returns_the_same_file_the_download_gives(client) -> None:
    sid = _finished(client)
    app = client.app
    built = render.build_filled_pdf(
        app.state.engine, app.state.packs, app.state.settings, sid, signing_key=verify_qr.load_key(None)
    )
    downloaded = client.post(f"/api/sessions/{sid}/render", json={})
    assert downloaded.status_code == 200
    assert built.filename in downloaded.headers["content-disposition"]
    assert built.form_id == "mock_demo_form"
    assert len(PdfReader(io.BytesIO(built.data)).pages) == len(PdfReader(io.BytesIO(downloaded.content)).pages) == 3
    assert built.values["dob"] == "1991-04-17"
    assert "9876543210" not in repr(built)  # The values never show in a log line.


def test_the_builder_refuses_what_the_download_refuses(client) -> None:
    app = client.app
    args = (app.state.engine, app.state.packs, app.state.settings)
    with pytest.raises(render.RenderRefused) as missing:
        render.build_filled_pdf(*args, "no-such-session")
    assert missing.value.status == 404
    sid = client.post("/api/sessions", json={"language": "gu-IN"}).json()["session_id"]
    with pytest.raises(render.RenderRefused) as early:
        render.build_filled_pdf(*args, sid)
    assert early.value.status == 409
    assert client.post(f"/api/sessions/{sid}/render", json={}).status_code == 409


def test_without_a_signing_key_the_form_still_comes_without_the_verify_page(client) -> None:
    sid = _finished(client)
    app = client.app
    built = render.build_filled_pdf(app.state.engine, app.state.packs, app.state.settings, sid)
    assert len(PdfReader(io.BytesIO(built.data)).pages) == 2


# --- the password ---------------------------------------------------------------------


def test_the_date_of_birth_is_the_password_when_the_form_has_one(mock) -> None:
    assert protect.delivery_password(mock, {"dob": "1991-04-17"}, "9876543210") == ("17041991", protect.RULE_DOB)


def test_without_a_date_of_birth_it_is_the_last_six_digits_of_the_mobile(mock) -> None:
    assert protect.delivery_password(mock, {}, "+91 98765 43210") == ("543210", protect.RULE_MOBILE)


def test_a_slips_transaction_date_is_never_the_password(neft) -> None:
    """Anyone can guess today's date."""
    values = {"date": "2026-12-02"}
    assert protect.delivery_password(neft, values, "9876543210") == ("543210", protect.RULE_MOBILE)
    assert protect.delivery_password(neft, values, None) is None


def test_no_date_of_birth_and_no_mobile_gives_no_password(mock) -> None:
    assert protect.delivery_password(mock, {}, None) is None
    assert protect.delivery_password(mock, {}, "12") is None


def test_a_protected_file_opens_with_the_password_and_not_without() -> None:
    _, pdf = demo_seed.seed(create_app(), "mock_demo_form", "demo")
    locked = protect.protect(pdf, "17041991")
    assert locked.startswith(b"%PDF") and locked != pdf
    reader = PdfReader(io.BytesIO(locked))
    assert reader.is_encrypted
    with pytest.raises(Exception):
        _ = reader.pages[0].extract_text()
    assert reader.decrypt("00000000") == 0  # A wrong password opens nothing.
    assert reader.decrypt("17041991") != 0
    assert "PRE-FILL SUMMARY" in reader.pages[0].extract_text()
    assert len(reader.pages) == len(PdfReader(io.BytesIO(pdf)).pages)


def test_the_protection_is_aes_256() -> None:
    _, pdf = demo_seed.seed(create_app(), "mock_demo_form", "demo")
    reader = PdfReader(io.BytesIO(protect.protect(pdf, "17041991")))
    encrypt = reader.trailer["/Encrypt"]
    assert int(encrypt["/V"]) == 5 and int(encrypt["/Length"]) == 256
