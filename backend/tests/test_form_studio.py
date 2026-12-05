"""Form Studio (plan N5): a reviewed upload becomes a pack on disk.

Every test writes into a temporary packs directory. Nothing here may touch
``backend/app/form_packs``: the last test checks that.
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from app.api import form_studio, upload_form
from app.config import Settings
from app.forms.pack import PACKS_DIR, PackLoadError, load_pack
from app.main import create_app

MOCK_PDF = PACKS_DIR / "mock_demo_form" / "form.pdf"
TOKEN = "studio-test-token-not-a-real-secret"

ANSWERS = {
    "name": "Ramesh Patel",
    "mobile_in": "9876543210",
    "date": "17 April 1991",
    "pincode": "380001",
    "inr_amount": "5000",
    "pan": "ABCDE1234F",
    "ifsc": "BARB0AHMEDA",
    "text": "Male",
}


def _resaved(data: bytes) -> bytes:
    """The specimen form with other bytes: no reviewed pack has this hash."""
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.add_metadata({"/Title": "resaved"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@pytest.fixture
def packs(tmp_path: Path) -> Path:
    """A packs directory of this test's own, with the specimen pack in it."""
    root = tmp_path / "form_packs"
    shutil.copytree(PACKS_DIR / "mock_demo_form", root / "mock_demo_form")
    return root


def _app(packs: Path, env: dict[str, str]) -> Iterator[TestClient]:
    with TestClient(create_app(settings=Settings.from_env(env), packs_dir=packs)) as client:
        client.app.state.upload_guard = upload_form.RateGuard(per_minute=10_000)
        yield client


@pytest.fixture
def dev(packs: Path) -> Iterator[TestClient]:
    yield from _app(packs, {"APP_ENV": "development"})


@pytest.fixture
def prod(packs: Path) -> Iterator[TestClient]:
    """Production with a studio token configured."""
    yield from _app(packs, {"APP_ENV": "production", "STUDIO_TOKEN": TOKEN})


@pytest.fixture
def prod_no_token(packs: Path) -> Iterator[TestClient]:
    """The default: production, and nobody set a token."""
    yield from _app(packs, {})


def _upload(client: TestClient) -> str:
    r = client.post("/api/forms/upload", files={"file": ("form.pdf", _resaved(MOCK_PDF.read_bytes()), "application/pdf")})
    assert r.status_code == 200 and r.json()["matched_pack"] is None
    return r.json()["upload_id"]


def _body(pack_id: str = "demo_promoted", **over: object) -> dict:
    body: dict = {
        "pack_id": pack_id,
        "title": {"en": "Demo account form", "gu": "ડેમો ખાતા ફોર્મ", "hi": "डेमो खाता फॉर्म"},
        "bank_code": "DEMO",
        "bank_name": {"en": "Demo Bank", "gu": "ડેમો બેંક", "hi": "डेमो बैंक"},
        "official_page": "https://example.org/forms",
        "pdf_url": "https://example.org/forms/account.pdf",
        "service_label": {"en": "Open an account", "gu": "ખાતું ખોલો", "hi": "खाता खोलें"},
        "fields": [
            {"id": "full_name", "label": {"en": "Full name", "gu": "પૂરું નામ", "hi": "पूरा नाम"}, "type": "name", "required": True, "section": "applicant", "confirm": "explicit"},
            {"id": "date_of_birth", "new_id": "dob", "label": {"en": "Date of birth", "gu": "જન્મ તારીખ", "hi": "जन्म तिथि"}, "type": "date", "required": True, "section": "applicant"},
            {"id": "pan", "label": {"en": "PAN", "gu": "પાન", "hi": "पैन"}, "type": "pan", "required": False},
            {"id": "initial_deposit_inr", "new_id": "deposit", "label": {"en": "First deposit", "gu": "પહેલી જમા રકમ", "hi": "पहली जमा राशि"}, "type": "inr_amount", "required": False},
            {"id": "guardian_name", "label": {"en": "Guardian's name", "gu": "વાલીનું નામ", "hi": "अभिभावक का नाम"}, "type": "name", "required": False},
        ],
    }  # fmt: skip
    body.update(over)
    return body


def _promote(client: TestClient, upload_id: str, body: dict, token: str | None = None):
    headers = {"X-Studio-Token": token} if token is not None else {}
    return client.post(f"/api/forms/upload/{upload_id}/promote", json=body, headers=headers)


def _dirs(packs: Path) -> list[str]:
    return sorted(p.name for p in packs.iterdir())


# --- the happy path -----------------------------------------------------------


def test_promote_writes_a_pack_that_the_loader_accepts(dev: TestClient, packs: Path) -> None:
    upload_id = _upload(dev)
    r = _promote(dev, upload_id, _body())
    assert r.status_code == 201, r.text
    summary = r.json()
    assert summary["form_id"] == "demo_promoted" and summary["directory"] == "demo_promoted"
    assert summary["verified"] is False
    assert summary["required"] == ["full_name", "dob", "gender", "mobile_number"]
    assert summary["optional"] == ["pan", "deposit", "guardian_name"]
    assert summary["packs_loaded"] == 2

    target = packs / "demo_promoted"
    assert sorted(p.name for p in target.iterdir()) == [
        "README.md", "fieldmap.json", "form.pdf", "rules.json", "services.json", "source.json",
    ]  # fmt: skip
    assert _dirs(packs) == ["demo_promoted", "mock_demo_form"]  # no staging directory left

    pack = load_pack(target)
    assert pack.form_id == "demo_promoted" and pack.auto_mapped is False
    assert json.loads((target / "rules.json").read_text(encoding="utf-8")) == {}

    source = json.loads((target / "source.json").read_text(encoding="utf-8"))
    assert source["sha256"] == hashlib.sha256((target / "form.pdf").read_bytes()).hexdigest() == summary["sha256"]
    assert source["verified"] is False and source["specimen"] is False
    assert "Form Studio" in source["verification_note"] and "branch" in source["verification_note"]
    assert source["bank"] == {"code": "DEMO", "name": {"en": "Demo Bank", "gu": "ડેમો બેંક", "hi": "डेमो बैंक"}}
    assert source["official_page"] == "https://example.org/forms"
    assert len(source["downloaded_at"]) == 10
    assert "not a checked pack" in (target / "README.md").read_text(encoding="utf-8").lower()


def test_every_field_of_a_promoted_pack_is_unverified(dev: TestClient, packs: Path) -> None:
    _promote(dev, _upload(dev), _body())
    fields = json.loads((packs / "demo_promoted" / "fieldmap.json").read_text(encoding="utf-8"))["fields"]
    assert len(fields) == 9
    assert all(f["verified"] is False for f in fields)
    by_id = {f["id"]: f for f in fields}
    assert by_id["dob"]["label"] == {"en": "Date of birth", "gu": "જન્મ તારીખ", "hi": "जन्म तिथि"}
    assert by_id["dob"]["section"] == "applicant" and by_id["full_name"]["confirm"] == "explicit"
    assert "date_of_birth" not in by_id and "initial_deposit_inr" not in by_id
    assert by_id["gender"]["label"] == {"en": "Gender"}  # not in the request: kept as the scanner named it
    # The signature areas stay in the map, so the filler leaves them empty.
    assert by_id["blank_signature_of_applicant"]["render"]["leave_blank"] is True


def test_the_request_cannot_mark_anything_verified(dev: TestClient) -> None:
    body = _body()
    body["fields"][0]["verified"] = True
    assert _promote(dev, _upload(dev), body).status_code == 422  # unknown key: refused outright


def test_the_running_app_lists_the_new_pack_and_keeps_the_uploads(dev: TestClient) -> None:
    upload_id = _upload(dev)
    registry = dev.app.state.packs
    engine_registry = dev.app.state.engine.packs
    assert [f["form_id"] for f in dev.get("/api/forms").json()] == ["mock_demo_form"]
    _promote(dev, upload_id, _body())
    assert sorted(f["form_id"] for f in dev.get("/api/forms").json()) == ["demo_promoted", "mock_demo_form"]
    # The same registry object, so the engine sees the pack and the upload is still reachable.
    assert dev.app.state.packs is registry is engine_registry
    assert registry.get("demo_promoted") is not None
    assert registry.get(f"up_{upload_id}") is not None
    assert dev.get(f"/api/forms/upload/{upload_id}").status_code == 200
    detail = dev.get("/api/forms/demo_promoted").json()
    assert detail["source"]["verified"] is False
    assert dev.get("/api/forms/demo_promoted/pdf").status_code == 200


def test_a_session_on_the_promoted_pack_fills_and_renders(dev: TestClient) -> None:
    _promote(dev, _upload(dev), _body())
    types = {f["id"]: f["type"] for f in dev.get("/api/forms/demo_promoted").json()["fields"]}
    created = dev.post("/api/sessions", json={"form_id": "demo_promoted", "service_id": "fill", "language": "en-IN"})
    assert created.status_code == 201
    sid = created.json()["session_id"]

    def say(text: str) -> dict:
        r = dev.post(f"/api/sessions/{sid}/turn", json={"text": text})
        assert r.status_code == 200
        return r.json()

    turn = say("yes")  # consent
    asked: list[str] = []
    for _ in range(60):
        if dev.get(f"/api/sessions/{sid}").json()["confirmed"]:
            break
        if turn["state"] == "OPTIONAL_PICK":
            turn = say("no")
        elif turn["state"] == "FILLING" and not turn["needs_confirm"]:
            asked.append(turn["current_field"])
            turn = say(ANSWERS[types[turn["current_field"]]])
        else:
            turn = say("yes")
    view = dev.get(f"/api/sessions/{sid}").json()
    assert view["confirmed"] is True and view["form_id"] == "demo_promoted"
    assert {"full_name", "dob", "gender", "mobile_number"} <= set(asked)
    assert "pan" not in asked and "deposit" not in asked  # optional: offered, not asked

    check = dev.get(f"/api/sessions/{sid}/render/preflight").json()
    assert check["ok"] is True
    assert not [f for f in check["findings"] if f["code"] == "auto_mapped"]  # a pack now, not an upload
    pdf = dev.post(f"/api/sessions/{sid}/render")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    text = "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages)
    assert "RAMESH PATEL" in text and "9876543210" in text


def test_the_same_file_uploaded_again_uses_the_promoted_pack(dev: TestClient) -> None:
    _promote(dev, _upload(dev), _body())
    again = dev.post("/api/forms/upload", files={"file": ("x.pdf", _resaved(MOCK_PDF.read_bytes()), "application/pdf")})
    assert again.status_code == 200
    assert again.json()["matched_pack"] == "demo_promoted" and again.json()["upload_id"] is None


def test_the_studio_lists_live_uploads(dev: TestClient) -> None:
    assert dev.get("/api/forms/studio/uploads").json() == {"uploads": [], "token_required": False}
    upload_id = _upload(dev)
    listed = dev.get("/api/forms/studio/uploads").json()["uploads"]
    assert listed == [{"upload_id": upload_id, "form_id": f"up_{upload_id}", "pages": 1, "fields_to_ask": 7}]


# --- the guard ----------------------------------------------------------------


def test_production_without_a_configured_token_always_refuses(prod_no_token: TestClient, packs: Path) -> None:
    upload_id = _upload(prod_no_token)
    for token in (None, "", "anything", TOKEN):
        r = _promote(prod_no_token, upload_id, _body(), token)
        assert r.status_code == 403 and r.json()["error"]["code"] == "studio_forbidden"
    assert prod_no_token.get("/api/forms/studio/uploads").status_code == 403
    assert _dirs(packs) == ["mock_demo_form"]


def test_production_needs_the_right_token(prod: TestClient, packs: Path) -> None:
    upload_id = _upload(prod)
    for token in (None, "", "wrong", TOKEN + "x", TOKEN[:-1]):
        r = _promote(prod, upload_id, _body(), token)
        assert r.status_code == 403 and r.json()["error"]["code"] == "studio_forbidden"
        assert TOKEN not in r.text
    assert prod.get("/api/forms/studio/uploads").status_code == 403
    assert prod.get("/api/forms/studio/uploads", headers={"X-Studio-Token": "wrong"}).status_code == 403
    assert _dirs(packs) == ["mock_demo_form"]

    listed = prod.get("/api/forms/studio/uploads", headers={"X-Studio-Token": TOKEN})
    assert listed.status_code == 200 and listed.json()["token_required"] is True
    ok = _promote(prod, upload_id, _body(), TOKEN)
    assert ok.status_code == 201
    assert _dirs(packs) == ["demo_promoted", "mock_demo_form"]


def test_the_token_is_never_in_the_settings_repr() -> None:
    settings = Settings.from_env({"STUDIO_TOKEN": TOKEN})
    assert TOKEN not in repr(settings) and settings.studio_token is not None
    assert Settings.from_env({}).studio_token is None


# --- what is refused ------------------------------------------------------------


@pytest.mark.parametrize(
    "pack_id",
    [
        "up_mine",  # would look like an upload
        "ab",  # too short
        "Demo_Form",  # capitals
        "1form",  # starts with a digit
        "../evil",
        "..\\evil",
        "a/b",
        "demo form",
        "x" * 60,
        "",
        ".hidden",
        "nul",
        "com1",
    ],
)
def test_a_bad_pack_id_is_refused_and_nothing_is_written(dev: TestClient, packs: Path, tmp_path: Path, pack_id: str) -> None:
    r = _promote(dev, _upload(dev), _body(pack_id))
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_pack_id"
    assert _dirs(packs) == ["mock_demo_form"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["form_packs"]  # nothing beside the packs either


def test_an_existing_pack_is_never_overwritten(dev: TestClient, packs: Path) -> None:
    before = {p.name: p.read_bytes() for p in (packs / "mock_demo_form").iterdir()}
    upload_id = _upload(dev)
    r = _promote(dev, upload_id, _body("mock_demo_form"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "pack_exists"
    assert {p.name: p.read_bytes() for p in (packs / "mock_demo_form").iterdir()} == before

    assert _promote(dev, upload_id, _body("twice")).status_code == 201
    first = (packs / "twice" / "fieldmap.json").read_bytes()
    again = _promote(dev, upload_id, _body("twice", title={"en": "Another title"}))
    assert again.status_code == 409
    assert (packs / "twice" / "fieldmap.json").read_bytes() == first

    # A directory that is there but did not load (a broken pack) is not replaced either.
    (packs / "broken_one").mkdir()
    assert _promote(dev, upload_id, _body("broken_one")).status_code == 409
    assert list((packs / "broken_one").iterdir()) == []


def test_an_unknown_upload_is_404(dev: TestClient) -> None:
    r = _promote(dev, "0000000000000000", _body())
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"id": "no_such_box", "label": {"en": "X"}, "type": "text", "required": True}, "unknown_field"),
        ({"id": "blank_signature_of_applicant", "label": {"en": "X"}, "type": "text", "required": True}, "unknown_field"),
        ({"id": "gender", "label": {"en": "Gender"}, "type": "enum", "required": True}, "bad_type"),
        ({"id": "gender", "new_id": "full_name", "label": {"en": "Gender"}, "type": "text", "required": True}, "duplicate_id"),
    ],
)
def test_a_bad_field_change_is_refused(dev: TestClient, packs: Path, change: dict, code: str) -> None:
    r = _promote(dev, _upload(dev), _body(fields=[change]))
    assert r.status_code == 422 and r.json()["error"]["code"] == code
    assert _dirs(packs) == ["mock_demo_form"]


def test_all_boxes_optional_is_refused(dev: TestClient, packs: Path) -> None:
    ids = ["full_name", "date_of_birth", "gender", "mobile_number", "pan", "initial_deposit_inr", "guardian_name"]
    types = {"full_name": "name", "date_of_birth": "date", "gender": "text", "mobile_number": "mobile_in", "pan": "pan", "initial_deposit_inr": "inr_amount", "guardian_name": "name"}
    fields = [{"id": i, "label": {"en": i}, "type": types[i], "required": False} for i in ids]
    r = _promote(dev, _upload(dev), _body(fields=fields))
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_required_field"
    assert _dirs(packs) == ["mock_demo_form"]


@pytest.mark.parametrize("bad", [{"bank_code": "demo"}, {"bank_code": "TOOLONG"}, {"pdf_url": "not a url"}, {"title": {"gu": "માત્ર ગુજરાતી"}}])
def test_a_request_that_breaks_the_contract_is_422(dev: TestClient, packs: Path, bad: dict) -> None:
    assert _promote(dev, _upload(dev), _body(**bad)).status_code == 422
    assert _dirs(packs) == ["mock_demo_form"]


def test_a_failed_validation_leaves_nothing_behind(dev: TestClient, packs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def refuse(path: Path):
        seen.append(sorted(p.name for p in path.iterdir()))  # the files were really written
        raise PackLoadError("services.json: fill.require names no field: 'nothing'")

    monkeypatch.setattr(form_studio, "load_pack", refuse)
    upload_id = _upload(dev)
    r = _promote(dev, upload_id, _body())
    assert r.status_code == 422 and r.json()["error"]["code"] == "pack_invalid"
    assert "names no field" in r.json()["error"]["message"]
    assert len(seen) == 1 and "form.pdf" in seen[0] and "fieldmap.json" in seen[0]
    assert _dirs(packs) == ["mock_demo_form"]  # neither the pack nor the staging directory
    assert sorted(dev.app.state.packs.packs) == ["mock_demo_form"]
    assert dev.get("/api/forms/demo_promoted").status_code == 404

    monkeypatch.undo()
    assert _promote(dev, upload_id, _body()).status_code == 201  # the id is still free


def test_a_crash_while_writing_leaves_nothing_behind(dev: TestClient, packs: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(form_studio, "_readme", crash)
    r = _promote(dev, _upload(dev), _body())
    assert r.status_code == 409 and r.json()["error"]["code"] == "pack_not_written"
    assert _dirs(packs) == ["mock_demo_form"]


def test_no_log_line_holds_a_label_or_the_token(prod: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    import logging

    caplog.set_level(logging.DEBUG)
    upload_id = _upload(prod)
    _promote(prod, upload_id, _body(), "wrong")
    _promote(prod, upload_id, _body(), TOKEN)
    assert any("Form Studio saved a pack" in r.getMessage() for r in caplog.records)
    for record in caplog.records:
        line = record.getMessage() + str(record.args)
        if record.name.startswith("httpx"):
            continue  # the test client's own request log
        for secret in (TOKEN, "Guardian's name", "પૂરું નામ", "First deposit"):
            assert secret not in line


def test_the_real_packs_directory_was_not_touched() -> None:
    names = {p.name for p in PACKS_DIR.iterdir()}
    assert not {"demo_promoted", "twice", "broken_one"} & names
    assert not any(n.startswith(".studio_") for n in names)
