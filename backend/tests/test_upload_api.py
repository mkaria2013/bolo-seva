"""Fill any form: sanitize, the in-memory pack store, and the upload API.

The last test is the whole promise: an unknown PDF goes in, the ordinary
conversation engine asks its boxes, and the filled PDF comes out with the
"auto-mapped" caution on it.
"""

from __future__ import annotations

import io
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.actions import JavaScript
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
from reportlab.pdfgen import canvas

from app.api import upload_form
from app.db import seal
from app.forms import ingest, photo, sanitize
from app.forms.ephemeral import EphemeralPacks
from app.forms.pack import PACKS_DIR

MOCK_PDF = PACKS_DIR / "mock_demo_form" / "form.pdf"


# --- fixtures and builders -------------------------------------------------


def _resaved(data: bytes) -> bytes:
    """The same form with other bytes: no reviewed pack has this hash."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.add_metadata({"/Title": "resaved"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _acroform_pdf() -> bytes:
    """A small fillable PDF with plain labels the curation step has no reason to drop."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    form = c.acroForm
    c.drawString(50, 780, "Full Name *")
    form.textfield(name="full_name", tooltip="Full Name *", x=150, y=770, width=300, height=20)
    c.drawString(50, 740, "Mobile Number *")
    form.textfield(name="mobile", tooltip="Mobile Number *", x=150, y=730, width=150, height=20, maxlen=10)
    c.drawString(50, 700, "City *")
    form.textfield(name="city", tooltip="City *", x=150, y=690, width=200, height=20)
    form.textfield(name="sig", tooltip="Signature of applicant", x=150, y=600, width=150, height=40)
    c.save()
    return buf.getvalue()


def _pages(count: int) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    for n in range(count):
        c.drawString(50, 780, f"Name {n}")
        c.showPage()
    c.save()
    return buf.getvalue()


def _blank_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.showPage()
    c.save()
    return buf.getvalue()


def _with_script(data: bytes) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    # Document-level JavaScript: /Names -> /JavaScript -> /Names [name, action].
    writer.add_open_action(JavaScript("app.alert('EVILNAMESSCRIPT');"))
    action = DictionaryObject(
        {
            NameObject("/S"): NameObject("/JavaScript"),
            NameObject("/JS"): TextStringObject("app.alert('EVILOPENACTION');"),
        }
    )
    writer._root_object[NameObject("/OpenAction")] = writer._add_object(action)
    writer.add_attachment("payload.txt", b"EVILATTACHMENT")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _encrypted(data: bytes) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.encrypt("secret", algorithm="RC4-128")  # RC4 needs no extra package.
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def api(client: TestClient) -> Iterator[TestClient]:
    """The app with the specimen pack, and no upload limit in the way of the tests."""
    client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
    yield client


def _upload(api: TestClient, data: bytes, name: str = "form.pdf"):
    return api.post("/api/forms/upload", files={"file": (name, data, "application/pdf")})


def _code(response) -> str:
    return response.json()["error"]["code"]


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


# --- sanitize ----------------------------------------------------------------


def test_sniff_reads_the_bytes_not_the_name() -> None:
    assert sanitize.sniff(MOCK_PDF.read_bytes()) == "pdf"
    assert sanitize.sniff(b"\xff\xd8\xff\xe0" + b"0" * 20) == "photo"
    assert sanitize.sniff(b"\x89PNG\r\n\x1a\n" + b"0" * 20) == "photo"
    assert sanitize.sniff(b"\x00\x00\x00\x18ftypheic" + b"0" * 20) == "photo"
    assert sanitize.sniff(b"MZ\x90\x00 this is a program") == "unknown"


def test_scripts_open_actions_and_attachments_are_removed() -> None:
    dirty = _with_script(MOCK_PDF.read_bytes())
    # The fixture really carries all three, so what follows tests the stripping
    # and not a library that quietly stopped writing one of them.
    for payload in (b"EVILOPENACTION", b"EVILNAMESSCRIPT", b"EVILATTACHMENT"):
        assert payload in dirty
    clean = sanitize.sanitize(dirty)
    assert clean.removed >= 2
    root = PdfReader(io.BytesIO(clean.data)).trailer["/Root"]
    assert "/OpenAction" not in root
    names = root.get("/Names")
    names = names.get_object() if names is not None else {}
    assert "/JavaScript" not in names and "/EmbeddedFiles" not in names
    for payload in (b"EVILOPENACTION", b"EVILNAMESSCRIPT", b"EVILATTACHMENT"):
        assert payload not in clean.data


def test_the_cleaned_form_still_has_its_boxes() -> None:
    clean = sanitize.sanitize(_with_script(_acroform_pdf()))
    ids = {f.id for f in ingest.propose(clean.data).fields}
    assert {"full_name", "mobile_number", "city"} <= ids


def test_field_and_annotation_actions_are_removed() -> None:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(_acroform_pdf())))
    action = DictionaryObject(
        {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("EVILFIELDSCRIPT")}
    )
    for annot in writer.pages[0]["/Annots"]:
        annot.get_object()[NameObject("/A")] = action
    out = io.BytesIO()
    writer.write(out)
    clean = sanitize.sanitize(out.getvalue())
    for annot in PdfReader(io.BytesIO(clean.data)).pages[0]["/Annots"]:
        assert "/A" not in annot.get_object()
    assert b"EVILFIELDSCRIPT" not in clean.data


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"MZ\x90\x00 not a pdf at all", "not_a_pdf"),
        (b"\xff\xd8\xff\xe0 a jpeg photo", "photo_needs_vision"),
        (b"%PDF-1.7 broken beyond repair", "unreadable"),
    ],
)
def test_sanitize_refuses_with_a_code(data: bytes, code: str) -> None:
    with pytest.raises(sanitize.UploadRefused) as caught:
        sanitize.sanitize(data)
    assert caught.value.code == code


def test_sanitize_refuses_a_password_and_too_many_pages() -> None:
    with pytest.raises(sanitize.UploadRefused) as caught:
        sanitize.sanitize(_encrypted(MOCK_PDF.read_bytes()))
    assert caught.value.code == "encrypted"
    with pytest.raises(sanitize.UploadRefused) as caught:
        sanitize.sanitize(_pages(sanitize.MAX_PAGES + 1))
    assert caught.value.code == "too_many_pages"
    assert sanitize.sanitize(_pages(sanitize.MAX_PAGES)).pages == sanitize.MAX_PAGES


def test_sanitize_refuses_a_file_over_the_size_limit() -> None:
    with pytest.raises(sanitize.UploadRefused) as caught:
        sanitize.sanitize(b"%PDF-1.7" + b"0" * sanitize.MAX_BYTES)
    assert caught.value.code == "too_large"


# --- the in-memory store -------------------------------------------------------


def _proposal() -> tuple[bytes, ingest.Proposal]:
    pdf = _acroform_pdf()
    return pdf, ingest.propose(pdf)


def test_store_gives_an_upload_id_that_makes_a_valid_form_id() -> None:
    store = EphemeralPacks()
    upload = store.add(*_proposal())
    assert upload.form_id == f"up_{upload.upload_id}"
    assert upload.pack.source.form_id == upload.form_id  # FormSource checked the pattern.
    assert store.get_pack(upload.form_id) is upload.pack
    assert store.get_pack("mock_demo_form") is None


def test_an_upload_expires_after_the_time_limit() -> None:
    clock = FakeClock()
    store = EphemeralPacks(ttl_s=100, clock=clock)
    upload = store.add(*_proposal())
    clock.now += 99
    assert store.get(upload.upload_id) is not None  # Using it keeps it alive.
    clock.now += 99
    assert store.get(upload.upload_id) is not None
    clock.now += 101
    assert store.get(upload.upload_id) is None
    assert store.get_pack(upload.form_id) is None
    assert len(store) == 0


def test_the_least_recently_used_upload_goes_first_at_the_cap() -> None:
    clock = FakeClock()
    store = EphemeralPacks(max_items=2, clock=clock)
    pdf, proposal = _proposal()
    first = store.add(pdf, proposal)
    second = store.add(pdf, proposal)
    assert store.get(first.upload_id) is not None  # Now ``second`` is the oldest in use.
    third = store.add(pdf, proposal)
    assert len(store) == 2
    assert store.get(second.upload_id) is None
    assert store.get(first.upload_id) is not None and store.get(third.upload_id) is not None


def test_delete_forgets_the_upload() -> None:
    store = EphemeralPacks()
    upload = store.add(*_proposal())
    assert store.delete(upload.upload_id) is True
    assert store.delete(upload.upload_id) is False
    assert store.get(upload.upload_id) is None


def test_rate_guard_allows_five_a_minute_for_each_address() -> None:
    clock = FakeClock()
    guard = upload_form.RateGuard(per_minute=5, clock=clock)
    assert all(guard.allow("1.2.3.4") for _ in range(5))
    assert guard.allow("1.2.3.4") is False
    assert guard.allow("5.6.7.8") is True
    clock.now += 60
    assert guard.allow("1.2.3.4") is True


# --- the API: refusals ---------------------------------------------------------


def test_a_program_named_pdf_is_refused(api: TestClient) -> None:
    r = _upload(api, b"MZ\x90\x00\x03 this is a program", "form.pdf")
    assert r.status_code == 415
    assert _code(r) == "not_a_pdf"


JPEG = b"\xff\xd8\xff\xe0" + b"0" * 64  # the first bytes of a JPEG; not a picture anyone could open


def test_a_photo_is_refused_with_its_own_code_when_no_reader_is_installed(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(photo, "available", lambda: False)
    r = _upload(api, JPEG, "form.jpg")
    assert r.status_code == 415
    assert _code(r) == "photo_needs_vision"


def test_a_photo_is_read_and_mapped_like_a_pdf(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """With a reader, a photo becomes a PDF and takes the ordinary path, with a caution on it."""
    seen: list[bytes] = []

    def read(data: bytes) -> bytes:
        seen.append(data)
        return _resaved(_acroform_pdf())

    monkeypatch.setattr(photo, "available", lambda: True)
    monkeypatch.setattr(photo, "to_pdf", read)
    r = _upload(api, JPEG, "form.jpg")
    assert r.status_code == 200, r.text
    body = r.json()
    assert seen == [JPEG]
    assert body["upload_id"] and body["form_id"].startswith("up_")
    assert body["fields_to_ask"] >= 3
    assert body["warnings"][0] == upload_form.PHOTO_WARNING


def test_a_photo_nobody_can_read_says_how_to_take_it_again(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(data: bytes) -> bytes:
        raise photo.PhotoUnreadable("not a picture")

    monkeypatch.setattr(photo, "available", lambda: True)
    monkeypatch.setattr(photo, "to_pdf", fail)
    r = _upload(api, JPEG, "form.jpg")
    assert r.status_code == 422
    assert _code(r) == "photo_unreadable"
    assert "light" in r.json()["error"]["message"]


def test_a_photo_with_no_words_on_it_is_not_called_a_scanned_pdf(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(photo, "available", lambda: True)
    monkeypatch.setattr(photo, "to_pdf", lambda data: _blank_pdf())
    r = _upload(api, JPEG, "form.jpg")
    assert r.status_code == 422
    assert _code(r) == "photo_unreadable"


def test_the_photo_reader_refuses_what_is_not_a_picture() -> None:
    if not photo.available():
        pytest.skip("Tesseract is not installed here")
    with pytest.raises(photo.PhotoUnreadable):
        photo.to_pdf(JPEG)


def test_a_password_pdf_is_refused(api: TestClient) -> None:
    r = _upload(api, _encrypted(MOCK_PDF.read_bytes()))
    assert r.status_code == 422
    assert _code(r) == "encrypted"


def test_thirty_one_pages_are_refused(api: TestClient) -> None:
    r = _upload(api, _pages(31))
    assert r.status_code == 413
    assert _code(r) == "too_many_pages"


def test_a_file_over_the_limit_is_refused(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(upload_form, "MAX_BYTES", 1000)
    monkeypatch.setattr(sanitize, "MAX_BYTES", 1000)
    r = _upload(api, MOCK_PDF.read_bytes())
    assert r.status_code == 413
    assert _code(r) == "too_large"


def test_a_pdf_with_no_text_needs_vision(api: TestClient) -> None:
    r = _upload(api, _blank_pdf())
    assert r.status_code == 422
    assert _code(r) == "scan_needs_vision"


def test_a_slow_scan_is_refused_not_waited_for(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(upload_form, "PARSE_TIMEOUT_S", 0.05)
    monkeypatch.setattr(upload_form, "_scan", lambda pdf: time.sleep(0.4))
    r = _upload(api, _acroform_pdf())
    assert r.status_code == 422
    assert _code(r) == "too_complex"


def test_the_sixth_upload_in_a_minute_is_refused(client: TestClient) -> None:
    client.app.state.upload_guard = upload_form.RateGuard(per_minute=5)
    bad = b"MZ not a pdf"
    assert [_upload(client, bad).status_code for _ in range(5)] == [415] * 5
    r = _upload(client, bad)
    assert r.status_code == 429
    assert _code(r) == "rate_limited"


def test_sealed_sessions_say_the_full_app_is_needed(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(seal.KEY_ENV, "a-seal-key")
    r = _upload(api, _acroform_pdf())
    assert r.status_code == 503
    assert _code(r) == "upload_needs_full_app"


def test_an_unknown_upload_is_404_everywhere(api: TestClient) -> None:
    assert api.get("/api/forms/upload/nope").status_code == 404
    assert api.delete("/api/forms/upload/nope").status_code == 404
    assert api.patch("/api/forms/upload/nope/fields", json={"fields": []}).status_code == 404
    assert api.get("/api/forms/up_nope").status_code == 404
    assert api.post("/api/sessions", json={"form_id": "up_nope"}).status_code == 404


# --- the API: a known form and an unknown one ----------------------------------


def test_a_reviewed_form_uploaded_as_is_uses_the_reviewed_pack(api: TestClient) -> None:
    body = _upload(api, MOCK_PDF.read_bytes()).json()
    assert body["matched_pack"] == "mock_demo_form"
    assert body["form_id"] == "mock_demo_form"
    assert body["upload_id"] is None
    assert len(api.app.state.packs.ephemeral) == 0  # Nothing was stored.


def test_the_same_form_with_other_bytes_is_auto_mapped(api: TestClient) -> None:
    r = _upload(api, _resaved(MOCK_PDF.read_bytes()))
    assert r.status_code == 200
    body = r.json()
    assert body["matched_pack"] is None
    assert body["form_id"] == f"up_{body['upload_id']}"
    assert body["pages"] == 1
    assert body["strategy"] == "text"
    assert body["fields_to_ask"] >= 3
    assert body["fields_found"] >= body["fields_to_ask"]
    assert any(s["reason"] == "signature" for s in body["skipped"])


def test_a_fillable_pdf_is_mapped_from_its_own_fields(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    assert body["strategy"] == "acroform"
    assert body["fields_to_ask"] >= 3
    assert {"label": "Signature of applicant", "reason": "signature"} in body["skipped"]


def test_an_upload_is_a_form_but_not_in_the_public_list(api: TestClient) -> None:
    before = api.get("/api/forms").json()
    body = _upload(api, _acroform_pdf()).json()
    assert api.get("/api/forms").json() == before
    detail = api.get(f"/api/forms/{body['form_id']}")
    assert detail.status_code == 200
    assert detail.json()["source"]["verified"] is False
    assert all(f["verified"] is False for f in detail.json()["fields"])
    assert body["form_id"] not in api.get("/api/status").json()["form_packs"]["loaded"]


def test_the_upload_pdf_is_the_cleaned_file_and_is_not_cached(api: TestClient) -> None:
    body = _upload(api, _with_script(_acroform_pdf())).json()
    r = api.get(f"/api/forms/{body['form_id']}/pdf")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store"
    assert r.content.startswith(b"%PDF")
    assert b"EVILOPENACTION" not in r.content


def test_no_log_line_holds_a_label_or_the_file_name(api: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    body = _upload(api, _acroform_pdf(), "ramesh-patel-loan.pdf").json()
    api.get(f"/api/forms/upload/{body['upload_id']}")
    api.patch(f"/api/forms/upload/{body['upload_id']}/fields", json={"fields": [{"id": "city", "label": "Gaam"}]})
    text = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app"))
    assert "Upload mapped" in text  # The lines are there; they carry counts only.
    for private in ("Full Name", "Mobile Number", "Signature", "ramesh", "Gaam"):
        assert private not in text


# --- the API: review -----------------------------------------------------------


def test_review_gives_every_box_with_its_place(api: TestClient) -> None:
    body = _upload(api, _resaved(MOCK_PDF.read_bytes())).json()
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    assert review["form_id"] == body["form_id"]
    assert review["pages"] == 1
    assert review["page_sizes"][0]["page"] == 1
    assert len(review["fields"]) == body["fields_found"]
    by_id = {f["id"]: f for f in review["fields"]}
    name = by_id["full_name"]
    assert set(name) == {"id", "label", "page", "type", "ask", "required", "confidence", "skip_reason", "box"}
    assert name["type"] == "name"
    assert name["box"]["w"] > 100 and name["box"]["h"] > 5
    page = review["page_sizes"][0]
    for f in review["fields"]:
        if f["box"] is not None:
            assert 0 <= f["box"]["x"] <= page["width"] and 0 <= f["box"]["y"] <= page["height"]


def test_review_box_of_a_fillable_field_is_its_own_rectangle(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    name = next(f for f in review["fields"] if f["id"] == "full_name")
    assert name["box"] == {"x": 150.0, "y": 770.0, "w": 300.0, "h": 20.0}
    assert name["required"] is True


def test_the_review_box_is_where_the_filler_prints(api: TestClient) -> None:
    body = _upload(api, _resaved(MOCK_PDF.read_bytes())).json()
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    detail = api.get(f"/api/forms/{body['form_id']}").json()
    printed = {f["id"]: f["placement"] for f in detail["fields"]}
    name = next(f for f in review["fields"] if f["id"] == "full_name")
    assert (name["box"]["x"], name["box"]["y"]) == pytest.approx(
        (printed["full_name"]["x"], printed["full_name"]["y"]), abs=0.01
    )


def _first_asked(api: TestClient, upload_id: str) -> dict:
    review = api.get(f"/api/forms/upload/{upload_id}").json()
    return next(f for f in review["fields"] if f["ask"])


def test_patch_turns_a_box_off_and_the_pack_stops_asking_it(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    target = _first_asked(api, body["upload_id"])
    api.get(f"/api/forms/{body['form_id']}")  # Warm the position cache: the patch must clear it.
    r = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": target["id"], "ask": False}]},
    )
    assert r.status_code == 200
    after = r.json()
    assert after["fields_to_ask"] == body["fields_to_ask"] - 1
    assert after["form_id"] == body["form_id"]  # The same form, so a running session follows.
    assert {"label": target["label"]} in after["unsure"]
    detail = api.get(f"/api/forms/{body['form_id']}").json()
    assert target["id"] not in {f["id"] for f in detail["fields"]}
    service = next(iter(detail["services"].values()))
    assert target["id"] not in service["require"] + service["optional"]

    back = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": target["id"], "ask": True}]},
    ).json()
    assert back["fields_to_ask"] == body["fields_to_ask"]


def test_patch_renames_and_retypes_a_box(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    r = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": "city", "label": "  Village or   town ", "type": "name"}]},
    )
    assert r.status_code == 200
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    city = next(f for f in review["fields"] if f["id"] == "city")
    assert (city["label"], city["type"]) == ("Village or town", "name")
    detail = api.get(f"/api/forms/{body['form_id']}").json()
    printed = next(f for f in detail["fields"] if f["id"] == "city")
    assert printed["label"]["en"] == "Village or town"
    assert printed["type"] == "name"


def test_patch_cannot_turn_on_a_signature(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    signature = next(f for f in review["fields"] if f["skip_reason"] == "signature")
    r = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": signature["id"], "ask": True}]},
    )
    assert r.status_code == 409
    assert _code(r) == "locked_field"
    again = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    assert next(f for f in again["fields"] if f["id"] == signature["id"])["ask"] is False


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"id": "no_such_box", "ask": False}, "unknown_field"),
        ({"id": "city", "type": "enum"}, "bad_type"),
        ({"id": "city", "type": "telepathy"}, "bad_type"),
        ({"id": "city", "label": "   "}, "bad_label"),
    ],
)
def test_patch_refuses_a_bad_change_and_changes_nothing(api: TestClient, change: dict, code: str) -> None:
    body = _upload(api, _acroform_pdf()).json()
    r = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": "full_name", "ask": False}, change]},
    )
    assert r.status_code == 422
    assert _code(r) == code
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    assert next(f for f in review["fields"] if f["id"] == "full_name")["ask"] is True


def test_patch_cannot_turn_every_box_off(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    review = api.get(f"/api/forms/upload/{body['upload_id']}").json()
    r = api.patch(
        f"/api/forms/upload/{body['upload_id']}/fields",
        json={"fields": [{"id": f["id"], "ask": False} for f in review["fields"]]},
    )
    assert r.status_code == 422
    assert _code(r) == "no_fields"


def test_delete_then_everything_is_404(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    assert api.delete(f"/api/forms/upload/{body['upload_id']}").status_code == 204
    assert api.get(f"/api/forms/upload/{body['upload_id']}").status_code == 404
    assert api.get(f"/api/forms/{body['form_id']}").status_code == 404
    assert api.get(f"/api/forms/{body['form_id']}/pdf").status_code == 404
    assert api.post("/api/sessions", json={"form_id": body["form_id"]}).status_code == 404


# --- end to end ------------------------------------------------------------------

ANSWERS = {
    "name": "Ramesh Patel",
    "mobile_in": "9876543210",
    "date": "17 April 1991",
    "pincode": "380001",
    "inr_amount": "5000",
    "pan": "ABCDE1234F",
    "ifsc": "BARB0AHMEDA",
    "text": "Surat",
}


def test_upload_to_filled_pdf_through_the_real_engine(api: TestClient) -> None:
    body = _upload(api, _acroform_pdf()).json()
    form_id = body["form_id"]
    types = {f["id"]: f["type"] for f in api.get(f"/api/forms/{form_id}").json()["fields"]}

    created = api.post("/api/sessions", json={"form_id": form_id, "language": "en-IN"})
    assert created.status_code == 201
    sid = created.json()["session_id"]

    def say(text: str) -> dict:
        r = api.post(f"/api/sessions/{sid}/turn", json={"text": text})
        assert r.status_code == 200
        return r.json()

    turn = say("yes")  # consent
    # An upload has one service: the bank and service questions never come.
    assert turn["state"] == "FILLING"
    asked: list[str] = []
    for _ in range(60):
        view = api.get(f"/api/sessions/{sid}").json()
        if view["confirmed"]:
            break
        if turn["state"] == "OPTIONAL_PICK":
            turn = say("no")
        elif turn["state"] == "FILLING" and not turn["needs_confirm"]:
            asked.append(turn["current_field"])
            turn = say(ANSWERS[types[turn["current_field"]]])
        else:
            turn = say("yes")  # a value read back, a section read back, the final yes
    view = api.get(f"/api/sessions/{sid}").json()
    assert view["confirmed"] is True
    assert view["form_id"] == form_id and view["service_id"] == "fill"
    assert {"full_name", "mobile_number", "city"} <= set(asked)
    assert not any(a.startswith("blank_") for a in asked)

    check = api.get(f"/api/sessions/{sid}/render/preflight").json()
    assert check["ok"] is True
    auto = [f for f in check["findings"] if f["code"] == "auto_mapped"]
    assert len(auto) == 1 and auto[0]["severity"] == "warning"

    pdf = api.post(f"/api/sessions/{sid}/render")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert int(pdf.headers["x-bolo-seva-warnings"]) >= 1
    pages = PdfReader(io.BytesIO(pdf.content)).pages
    cover_text = pages[0].extract_text()
    assert "Auto-mapped form" in cover_text
    assert cover_text.count("Auto-mapped form") == 1  # Said once, not once per section.
    form_text = pages[1].extract_text()
    assert "RAMESH PATEL" in form_text and "9876543210" in form_text


def test_a_reviewed_form_carries_no_auto_mapped_warning(api: TestClient) -> None:
    from app.forms import preflight
    from app.forms.pack import load_pack

    report = preflight.run(load_pack(Path(MOCK_PDF).parent), {"full_name": "A"}, confirmed=True)
    assert not any(f.code == "auto_mapped" for f in report.findings)
