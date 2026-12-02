"""The scanner as a library, and a pack built in memory from its proposal.

This is the core of "fill any form": an unknown PDF goes in as bytes, and the
same FormPack and filler that serve a reviewed pack come out. Nothing may
touch the disk.
"""

from __future__ import annotations

import datetime as dt
import io
from pathlib import Path

import pytest
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app.forms import filler, ingest, pack_builder
from app.forms.models import CombPlacement, LinePlacement, RegionPlacement

MOCK_PDF = Path(__file__).resolve().parent.parent / "app" / "form_packs" / "mock_demo_form" / "form.pdf"


def _acroform_pdf() -> bytes:
    """A small fillable PDF: two text fields, a signature field and a tick box."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    form = c.acroForm
    c.drawString(50, 780, "Full Name *")
    form.textfield(name="full_name", tooltip="Full Name *", x=150, y=770, width=300, height=20)
    c.drawString(50, 740, "Mobile Number")
    form.textfield(name="mobile", tooltip="Mobile Number", x=150, y=730, width=150, height=20, maxlen=10)
    form.textfield(name="sig", tooltip="Signature of applicant", x=150, y=600, width=150, height=40)
    form.checkbox(name="agree", tooltip="I agree", x=50, y=560)
    c.save()
    return buf.getvalue()


def _blank_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842))
    c.showPage()
    c.save()
    return buf.getvalue()


def _by_id(proposal: ingest.Proposal) -> dict[str, ingest.ProposedField]:
    return {f.id: f for f in proposal.fields}


# --- the scanner on bytes ------------------------------------------------


def test_propose_reads_bytes_and_finds_the_combs() -> None:
    proposal = ingest.propose(MOCK_PDF.read_bytes())
    fields = _by_id(proposal)
    assert proposal.pages == 1
    assert proposal.has_text_layer is True
    assert proposal.strategy == "text"
    assert fields["full_name"].placement["type"] == "comb"
    assert fields["full_name"].type_guess == "name"
    assert fields["mobile_number"].type_guess == "mobile_in"
    assert fields["full_name"].confidence == ingest.CONFIDENCE_COMB
    assert fields["full_name"].ask is True


def test_bytes_and_path_give_the_same_proposal() -> None:
    from_bytes = ingest.propose(MOCK_PDF.read_bytes())
    from_path = ingest.propose(MOCK_PDF)
    assert from_bytes.model_dump() == from_path.model_dump()


def test_signature_area_is_never_asked() -> None:
    fields = _by_id(ingest.propose(MOCK_PDF.read_bytes()))
    sig = fields["signature_of_applicant"]
    assert sig.skip_reason == "signature"
    assert sig.ask is False
    assert sig.type_guess is None


def test_a_label_without_a_line_is_trusted_less_than_a_comb() -> None:
    fields = _by_id(ingest.propose(MOCK_PDF.read_bytes()))
    assert fields["gender"].confidence < fields["full_name"].confidence


def test_acroform_fields_carry_rect_star_and_clean_label() -> None:
    proposal = ingest.propose(_acroform_pdf())
    fields = _by_id(proposal)
    assert proposal.strategy == "acroform"
    name = fields["full_name"]
    assert name.label == "Full Name"  # The star is a mark, not part of the question.
    assert name.required_guess is True
    assert name.confidence == ingest.CONFIDENCE_ACROFORM
    assert name.rect == [150.0, 770.0, 450.0, 790.0]
    assert fields["mobile_number"].required_guess is False
    assert fields["mobile_number"].max_chars == 10


def test_acroform_signature_and_tick_box_are_skipped_with_a_reason() -> None:
    fields = _by_id(ingest.propose(_acroform_pdf()))
    assert fields["signature_of_applicant"].skip_reason == "signature"
    assert fields["i_agree"].skip_reason == "checkbox"
    assert fields["i_agree"].ask is False


def test_a_pdf_with_no_text_says_it_is_a_scan() -> None:
    proposal = ingest.propose(_blank_pdf())
    assert proposal.fields == []
    assert proposal.has_text_layer is False
    assert proposal.strategy is None
    assert any("scan" in w.lower() for w in proposal.warnings)


def test_required_marks_in_three_languages() -> None:
    for text in ("Name *", "Mobile (mandatory)", "નામ ફરજિયાત", "नाम अनिवार्य"):
        assert ingest.REQUIRED_RE.search(text)
    assert not ingest.REQUIRED_RE.search("Email")


# --- the pack built in memory --------------------------------------------


def test_build_pack_keeps_the_pdf_in_memory() -> None:
    pdf = MOCK_PDF.read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    assert pack.form_id == "up_abc"
    assert pack.auto_mapped is True
    assert pack.read_pdf() == pdf
    assert pack.source.verified is False
    assert pack.source.pages == len(pack.page_sizes) == 1
    assert all(f.verified is False for f in pack.fieldmap.fields)


def test_a_reviewed_pack_still_reads_its_pdf_from_the_directory() -> None:
    from app.forms.pack import load_pack

    pack = load_pack(MOCK_PDF.parent)
    assert pack.auto_mapped is False
    assert pack.read_pdf() == MOCK_PDF.read_bytes()


def test_upload_form_id_needs_the_prefix() -> None:
    pdf = MOCK_PDF.read_bytes()
    with pytest.raises(pack_builder.PackBuildError):
        pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="mock_demo_form")


def test_a_form_with_no_box_cannot_become_a_pack() -> None:
    pdf = _blank_pdf()
    with pytest.raises(pack_builder.PackBuildError):
        pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_blank")


def test_signature_stays_in_the_map_as_blank_and_is_not_in_the_service() -> None:
    pdf = MOCK_PDF.read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    blank = pack.fieldmap.get("blank_signature_of_applicant")
    assert blank is not None and blank.render.leave_blank
    assert isinstance(blank.placement, RegionPlacement)
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    assert not any(i.startswith("blank_") for i in service.require + service.optional)


def test_no_star_on_the_form_makes_every_box_required() -> None:
    pdf = MOCK_PDF.read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    assert "full_name" in service.require
    assert service.optional == []


def test_starred_boxes_are_required_and_the_rest_optional() -> None:
    pdf = _acroform_pdf()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_acro")
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    assert service.require == ["full_name"]
    assert service.optional == ["mobile_number"]


def test_acroform_fields_become_boxes_the_filler_can_draw() -> None:
    pdf = _acroform_pdf()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_acro")
    name = pack.fieldmap.get("full_name")
    assert name is not None and isinstance(name.placement, LinePlacement)
    assert (name.placement.x, name.placement.y) == (150.0, 770.0)
    assert (name.placement.width, name.placement.height) == (300.0, 20.0)
    assert pack.fieldmap.get("i_agree") is None  # A tick box is not asked yet.


def test_an_acroform_comb_field_becomes_character_cells() -> None:
    field = ingest.ProposedField(
        id="pin_code",
        label="PIN Code",
        page=1,
        placement={"type": "acroform", "field_name": "pin"},
        type_guess="pincode",
        confidence=0.95,
        strategy="acroform",
        max_chars=6,
        rect=[100.0, 700.0, 190.0, 718.0],
        comb=True,
    )
    fieldmap, dropped = pack_builder.fieldmap_from_proposal(ingest.Proposal(pages=1, fields=[field]))
    placement = fieldmap.fields[0].placement
    assert dropped == []
    assert isinstance(placement, CombPlacement)
    assert placement.cells == 6
    assert placement.cell_width == 15.0


def test_an_unsure_box_is_left_out_until_someone_turns_it_on() -> None:
    proposal = ingest.propose(MOCK_PDF.read_bytes())
    for f in proposal.fields:
        if f.id == "gender":
            f.ask = False
    fieldmap, _ = pack_builder.fieldmap_from_proposal(proposal)
    assert fieldmap.get("gender") is None
    assert fieldmap.get("full_name") is not None


def test_a_box_with_a_broken_placement_is_dropped_not_fatal() -> None:
    proposal = ingest.propose(MOCK_PDF.read_bytes())
    bad = proposal.fields[1].model_copy(
        update={"id": "broken", "placement": {"type": "line", "x": -5.0, "y": 10.0, "width": 50.0}}
    )
    proposal.fields.append(bad)
    fieldmap, dropped = pack_builder.fieldmap_from_proposal(proposal)
    assert dropped == ["broken"]
    assert fieldmap.get("broken") is None


def test_the_date_is_injectable() -> None:
    pdf = MOCK_PDF.read_bytes()
    pack = pack_builder.build_pack(
        ingest.propose(pdf), pdf, form_id="up_abc", today=dt.date(2026, 12, 2)
    )
    assert pack.source.downloaded_at == dt.date(2026, 12, 2)


# --- end to end: unknown file in, filled PDF out ---------------------------


def test_an_uploaded_text_form_fills_through_the_normal_filler() -> None:
    pdf = MOCK_PDF.read_bytes()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_abc")
    result = filler.fill(
        pack,
        {"full_name": "RAMESH PATEL", "date_of_birth": "1991-04-17", "mobile_number": "9876543210"},
    )
    assert result.issues == []
    assert set(result.filled) == {"full_name", "date_of_birth", "mobile_number"}
    assert "blank_signature_of_applicant" in result.blank_by_design
    text = PdfReader(io.BytesIO(result.pdf)).pages[0].extract_text()
    assert "9876543210" in text.replace(" ", "").replace("\n", "")


def test_an_uploaded_fillable_pdf_fills_through_the_normal_filler() -> None:
    pdf = _acroform_pdf()
    pack = pack_builder.build_pack(ingest.propose(pdf), pdf, form_id="up_acro")
    result = filler.fill(pack, {"full_name": "RAMESH PATEL", "mobile_number": "9876543210"})
    assert result.issues == []
    assert set(result.filled) == {"full_name", "mobile_number"}
    assert "RAMESH PATEL" in PdfReader(io.BytesIO(result.pdf)).pages[0].extract_text()
