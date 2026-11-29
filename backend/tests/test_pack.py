"""Form pack loading: the committed packs load, and broken packs are refused."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.forms.pack import PACKS_DIR, PackLoadError, load_all, load_pack

MOCK = PACKS_DIR / "mock_demo_form"




def _pinned_version(name: str) -> str | None:
    """Read a pin from requirements.txt, so the test follows the pin."""
    req = Path(__file__).resolve().parent.parent / "requirements.txt"
    for line in req.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith(f"{name}=="):
            return line.split("==", 1)[1].strip()
    return None

def test_every_committed_pack_loads_without_error():
    registry = load_all()
    assert registry.errors == []
    assert "mock_demo_form" in registry.packs


def test_mock_pack_matches_the_contract():
    pack = load_pack(MOCK)
    assert pack.source.specimen is True
    assert pack.source.pages == 1 == len(pack.page_sizes)
    ids = {f.id for f in pack.fieldmap.fields}
    # The six fields of section 5.1, the guardian field for the rule, and the signature.
    assert {"full_name", "dob", "mobile", "pan", "amount", "gender"} <= ids
    assert {"guardian_name", "applicant_signature"} <= ids
    demo = pack.services["demo"]
    required = [i for ref in demo.require for i in pack.expand(ref)]
    assert required == ["full_name", "dob", "gender", "mobile"]  # 4 of the 6
    assert pack.rules["minor"].effects[0] == "require:guardian_name"


def test_every_mock_box_is_inside_the_page():
    pack = load_pack(MOCK)
    size = pack.page_sizes[0]
    for f in pack.fieldmap.fields:
        p = f.placement
        boxes = []
        if p.type == "comb":
            boxes.append((p.x, p.y, p.cells * p.cell_width, p.height))
        elif p.type == "line":
            boxes.append((p.x, p.y, p.width, p.height))
        elif p.type == "region":
            boxes.append((p.x, p.y, p.w, p.h))
        elif p.type == "checkbox_group":
            boxes += [(o.x, o.y, o.size, o.size) for o in p.options.values()]
        for x, y, w, h in boxes:
            assert 0 <= x and x + w <= size.width, f.id
            assert 0 <= y and y + h <= size.height, f.id


def test_committed_pdf_is_what_the_generator_makes(tmp_path: Path):
    """form.pdf must be regenerated after a change to fieldmap.json.

    The check compares bytes, so it only means something on the ReportLab
    version that requirements.txt pins. On any other version it is skipped.
    """
    import importlib.util

    import reportlab

    pinned = _pinned_version("reportlab")
    if pinned and reportlab.Version != pinned:
        pytest.skip(
            f"ReportLab {reportlab.Version} is installed and requirements.txt "
            f"pins {pinned}. The byte comparison only holds on the pinned version."
        )

    spec = importlib.util.spec_from_file_location(
        "make_mock_form", PACKS_DIR.parent.parent / "scripts" / "make_mock_form.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main(["--check"]) == 0


@pytest.fixture
def pack_copy(tmp_path: Path) -> Path:
    target = tmp_path / "mock_demo_form"
    shutil.copytree(MOCK, target)
    return target


def _edit(path: Path, change) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data), encoding="utf-8")


def test_changed_pdf_fails_the_sha256_check(pack_copy: Path):
    with (pack_copy / "form.pdf").open("ab") as fh:
        fh.write(b"\n% tampered\n")
    with pytest.raises(PackLoadError, match="SHA-256"):
        load_pack(pack_copy)


def test_missing_file_is_reported(pack_copy: Path):
    (pack_copy / "rules.json").unlink()
    with pytest.raises(PackLoadError, match="rules.json"):
        load_pack(pack_copy)


def test_service_naming_an_unknown_field_is_refused(pack_copy: Path):
    _edit(pack_copy / "services.json", lambda d: d["demo"]["require"].append("nominee_*"))
    with pytest.raises(PackLoadError, match="names no field"):
        load_pack(pack_copy)


def test_field_both_required_and_skipped_is_refused(pack_copy: Path):
    _edit(pack_copy / "services.json", lambda d: d["demo"]["skip"].append("mobile"))
    with pytest.raises(PackLoadError, match="requires and skips"):
        load_pack(pack_copy)


def test_rule_requiring_an_unknown_field_is_refused(pack_copy: Path):
    _edit(pack_copy / "rules.json", lambda d: d["minor"]["effects"].append("require:ghost"))
    with pytest.raises(PackLoadError, match="unknown field"):
        load_pack(pack_copy)


def test_bad_pack_is_skipped_and_reported_not_fatal(tmp_path: Path):
    shutil.copytree(MOCK, tmp_path / "good")
    shutil.copytree(MOCK, tmp_path / "broken")
    (tmp_path / "broken" / "fieldmap.json").write_text("{not json", encoding="utf-8")
    registry = load_all(tmp_path)
    assert list(registry.packs) == ["mock_demo_form"]
    assert [e.pack for e in registry.errors] == ["broken"]


def test_duplicate_form_id_is_reported(tmp_path: Path):
    shutil.copytree(MOCK, tmp_path / "a")
    shutil.copytree(MOCK, tmp_path / "b")
    registry = load_all(tmp_path)
    assert len(registry.packs) == 1
    assert "also used" in registry.errors[0].error
