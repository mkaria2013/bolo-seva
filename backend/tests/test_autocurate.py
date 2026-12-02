"""Auto-curation: which scanned boxes the agent asks, and with what type.

The rules are fixed text rules. These tests pin the ones that protect a
citizen (no OTP, no card number) and the ones that keep the conversation
sane (no "Male?" question, no heading read out as a field).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.forms import autocurate, ingest, pack_builder
from app.forms.models import FieldType
from tests.test_upload_pack import MOCK_PDF, _acroform_pdf

PACKS = Path(__file__).resolve().parent.parent / "app" / "form_packs"
NEFT_PDF = PACKS / "bob_neft_rtgs_slip" / "form.pdf"


def _field(
    label: str,
    *,
    kind: str = "line",
    confidence: float = ingest.CONFIDENCE_LINE,
    strategy: str = "text",
    cells: int | None = None,
    **extra: object,
) -> ingest.ProposedField:
    """A proposed field as the scanner would emit it for this label."""
    type_guess, matched = ingest.guess_type(label)
    placement: dict[str, object] = {
        "type": kind,
        "anchor": {"text": label, "occurrence": 1},
        "dx": 80.0,
        "dy": -2.0,
    }
    if kind == "comb":
        placement.update({"cells": cells, "cell_width": 14.0, "height": 16.0})
    elif kind == "acroform":
        placement = {"type": "acroform", "field_name": "f"}
    else:
        placement.update({"width": 200.0, "height": 14.0})
    values: dict[str, object] = {
        "id": ingest.derive_id(label),
        "label": label,
        "page": 1,
        "placement": placement,
        "render": ingest._render_for(type_guess, cells),
        "type_guess": type_guess,
        "type_matched": matched,
        "confidence": confidence,
        "strategy": strategy,
        "ask": confidence >= ingest.ASK_THRESHOLD,
    }
    values.update(extra)
    return ingest.ProposedField(**values)  # type: ignore[arg-type]


def _curate_one(field: ingest.ProposedField) -> ingest.ProposedField:
    return autocurate.curate(ingest.Proposal(pages=1, fields=[field])).fields[0]


def _by_id(proposal: ingest.Proposal) -> dict[str, ingest.ProposedField]:
    return {f.id: f for f in proposal.fields}


# --- never ask: secrets ---------------------------------------------------


@pytest.mark.parametrize(
    "label",
    [
        "OTP",
        "Enter OTP received on mobile",
        "One Time Password",
        "CVV",
        "CVV No.",
        "Password",
        "Internet Banking Password",
        "ATM PIN",
        "UPI PIN",
        "MPIN",
        "Debit Card PIN",
        "Card Number",
        "Debit Card No.",
        "ઓટીપી",
        "ओटीपी",
        "पासवर्ड",
        "પાસવર્ડ",
        "एटीएम पिन",
    ],
)
def test_secrets_are_never_asked(label: str) -> None:
    assert autocurate.skip_reason_for(label) == "secret"
    for kind, confidence in (("line", 0.7), ("comb", ingest.CONFIDENCE_COMB)):
        out = _curate_one(_field(label, kind=kind, confidence=confidence, cells=6))
        assert out.skip_reason == "secret"
        assert out.ask is False


def test_a_secret_in_a_fillable_pdf_is_not_asked_either() -> None:
    out = _curate_one(
        _field("ATM PIN", kind="acroform", strategy="acroform", confidence=ingest.CONFIDENCE_ACROFORM)
    )
    assert (out.skip_reason, out.ask) == ("secret", False)


@pytest.mark.parametrize("label", ["PIN Code", "Pincode", "PIN", "Postal PIN", "પિન કોડ", "पिन कोड"])
def test_a_postal_pin_code_is_an_address_part_not_a_secret(label: str) -> None:
    assert autocurate.skip_reason_for(label) is None
    out = _curate_one(_field(label, kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=6))
    assert out.ask is True
    assert out.type_guess == "pincode"


@pytest.mark.parametrize("label", ["Aadhaar Card Number", "PAN Card No.", "Ration Card Number"])
def test_an_identity_card_number_is_not_a_payment_card(label: str) -> None:
    assert autocurate.skip_reason_for(label) is None


# --- never ask: the bank's boxes -------------------------------------------


@pytest.mark.parametrize(
    "label",
    [
        "For Office Use Only",
        "For Bank Use",
        "Bank use only",
        "Branch Use",
        "Verified by",
        "Authorised Signatory",
        "Authorized Signatory",
        "Name of Officer",
        "Bank’s Seal",
        "Branch Stamp",
        "Customer ID",
        "CIF No.",
        "Account No. allotted",
        "Sign. of officer",
        "કાર્યાલય ઉપયોગ માટે",
        "બેંકના ઉપયોગ માટે",
        "અધિકારીની સહી",
        "बैंक उपयोग हेतु",
        "केवल कार्यालय उपयोग के लिए",
        "अधिकारी के हस्ताक्षर",
    ],
)
def test_office_use_is_never_asked(label: str) -> None:
    assert autocurate.skip_reason_for(label) == "office_use"
    out = _curate_one(_field(label, kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=9))
    assert (out.skip_reason, out.ask) == ("office_use", False)


@pytest.mark.parametrize("label", ["Full Name", "Office Address", "Branch", "Mobile Number", "નામ"])
def test_ordinary_labels_have_no_skip_reason(label: str) -> None:
    assert autocurate.skip_reason_for(label) is None


def test_scanner_reasons_are_kept() -> None:
    raw = ingest.propose(_acroform_pdf())
    fields = _by_id(autocurate.curate(raw))
    assert fields["signature_of_applicant"].skip_reason == "signature"
    assert fields["signature_of_applicant"].ask is False
    assert fields["signature_of_applicant"].type_guess is None
    assert fields["i_agree"].skip_reason == "checkbox"
    read_only = _curate_one(_field("Full Name", skip_reason="read_only", ask=False))
    assert (read_only.skip_reason, read_only.ask) == ("read_only", False)


@pytest.mark.parametrize("label", ["ग्राहक के हस्ताक्षर", "ગ્રાહકની સહી", "Sign here"])
def test_signature_words_the_scanner_missed_stay_blank(label: str) -> None:
    out = _curate_one(_field(label))
    assert (out.skip_reason, out.ask, out.type_guess) == ("signature", False, None)


# --- headings and captions -------------------------------------------------


def test_mock_form_asks_the_boxes_and_not_the_headings_or_captions() -> None:
    raw = ingest.propose(MOCK_PDF.read_bytes())
    fields = _by_id(autocurate.curate(raw))
    for field_id in ("bolo_seva_demo_bank", "for_minors_only"):
        assert fields[field_id].skip_reason == "heading"
        assert fields[field_id].ask is False
    for field_id in ("male", "female", "third_gender"):
        assert fields[field_id].skip_reason == "option"
        assert fields[field_id].ask is False
    for field_id in ("full_name", "date_of_birth", "mobile_number", "pan", "guardian_name"):
        assert fields[field_id].skip_reason is None
        assert fields[field_id].ask is True
    assert fields["gender"].ask is True  # The label that owns the tick boxes.
    assert fields["signature_of_applicant"].skip_reason == "signature"
    assert [f.id for f in autocurate.curate(raw).fields] == [f.id for f in raw.fields]


@pytest.mark.parametrize(
    "label",
    [
        "BANK OF BARODA",
        "STATE BANK OF INDIA",
        "APPLICATION FOR NEW ACCOUNT",
        "Please fill all dates in DD-MM-YYYY format",
        "I/We hereby declare that the above is true",
        "Tick whichever is applicable",
        "Applicant Declaration",
        "General Instructions",
        "Personal Details",
        "resident registration number)",
        "which is made as per RBI RTGS/NEFT scheme",
        "कृपया सभी दिनांक भरें",
    ],
)
def test_headings_and_instructions_are_not_boxes(label: str) -> None:
    field = _field(label)
    assert autocurate.looks_like_heading(field) is True
    out = _curate_one(field)
    assert (out.skip_reason, out.ask) == ("heading", False)


@pytest.mark.parametrize(
    "label",
    [
        "Gender",
        "Occupation",
        "Father's Name",
        "DATE OF BIRTH",
        "ACCOUNT NUMBER",
        "Name of Bank",
        "Maiden Name (If any)",
        "Message for beneficiary (applicable for RTGS only)",
        "પિતાનું નામ",
    ],
)
def test_real_labels_are_not_taken_for_headings(label: str) -> None:
    field = _field(label)
    assert autocurate.looks_like_heading(field) is False
    assert _curate_one(field).ask is True


def test_a_comb_or_a_fillable_field_is_never_a_heading_or_a_caption() -> None:
    comb = _field("FOR MINORS ONLY", kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=20)
    acro = _field(
        "Male", kind="acroform", strategy="acroform", confidence=ingest.CONFIDENCE_ACROFORM
    )
    assert autocurate.looks_like_heading(comb) is False
    assert autocurate.looks_like_option(acro) is False
    assert _curate_one(comb).ask is True
    assert _curate_one(acro).ask is True


def test_an_underline_keeps_a_capital_label_but_not_an_instruction() -> None:
    kept = _field("HOUSE NUMBER", confidence=ingest.CONFIDENCE_UNDERLINE)
    dropped = _field("Please refer overleaf", confidence=ingest.CONFIDENCE_UNDERLINE)
    assert _curate_one(kept).ask is True
    assert _curate_one(dropped).skip_reason == "heading"


@pytest.mark.parametrize(
    "label",
    ["Male", "Female", "Third Gender", "Yes", "No", "Mr.", "Mrs", "Ms", "Married", "Single",
     "Savings", "Current", "Resident", "NRI", "Yes / No", "Mr./Mrs./Ms.", "O-Others",
     "Non- Resident Indian", "પુરુષ", "સ્ત્રી", "हाँ", "नहीं"],
)
def test_tick_box_captions_are_not_asked(label: str) -> None:
    assert autocurate.is_option_caption(label) is True
    out = _curate_one(_field(label))
    assert (out.skip_reason, out.ask) == ("option", False)


@pytest.mark.parametrize("label", ["Gender", "E-mail", "Marital Status", "Current Address"])
def test_group_labels_are_not_captions(label: str) -> None:
    assert autocurate.is_option_caption(label) is False


def test_garbled_indic_text_is_not_read_out() -> None:
    assert autocurate.is_garbled_indic("खातािारक का नार्") is True
    assert autocurate.is_garbled_indic("िदनाकं") is True
    for good in ("खाताधारक का नाम", "जन्म तिथि", "મોબાઇલ નંબર", "Full Name"):
        assert autocurate.is_garbled_indic(good) is False
    out = _curate_one(_field("खातािारक का नार्"))
    assert (out.skip_reason, out.ask) == ("unreadable", False)


# --- types -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("Father's Name", "name"),
        ("Mother Name", "name"),
        ("Name of Spouse", "name"),
        ("Guardian Name", "name"),
        ("Nominee Name", "name"),
        ("Date of Birth", "date"),
        ("DOB", "date"),
        ("Date", "date"),
        ("Mobile No.", "mobile_in"),
        ("Tel/Mob No", "mobile_in"),
        ("Aadhaar Number", "aadhaar"),
        ("PAN", "pan"),
        ("Permanent Account Number", "pan"),
        ("PIN Code", "pincode"),
        ("IFSC Code", "ifsc"),
        ("Amount", "inr_amount"),
        ("Total amount in words", "text"),
        ("Beneficiary a/c no", "text"),
        ("Receiving Bank Name", "text"),
        ("Name of a/c holder", "name"),
        # Gujarati
        ("નામ", "name"),
        ("પિતાનું નામ", "name"),
        ("જન્મ તારીખ", "date"),
        ("મોબાઇલ નંબર", "mobile_in"),
        ("આધાર નંબર", "aadhaar"),
        ("પાન નંબર", "pan"),
        ("પિન કોડ", "pincode"),
        ("રકમ", "inr_amount"),
        # Hindi
        ("नाम", "name"),
        ("पिता का नाम", "name"),
        ("जन्म तिथि", "date"),
        ("मोबाइल नंबर", "mobile_in"),
        ("आधार संख्या", "aadhaar"),
        ("पैन", "pan"),
        ("पिन कोड", "pincode"),
        ("राशि", "inr_amount"),
    ],
)
def test_types_from_labels_in_three_languages(label: str, expected: str) -> None:
    assert autocurate.better_type(label) == (expected, True)


def test_an_unknown_label_falls_back_to_text_unmatched() -> None:
    assert autocurate.better_type("Gender") == ("text", False)
    assert autocurate.better_type("Gender", 5) == ("text", False)


@pytest.mark.parametrize(
    ("cells", "expected"),
    [(12, "aadhaar"), (10, "mobile_in"), (6, "pincode"), (11, "ifsc"), (8, "date")],
)
def test_the_cell_count_decides_when_no_keyword_matched(cells: int, expected: str) -> None:
    assert autocurate.better_type("Number", cells) == (expected, True)
    out = _curate_one(_field("Number", kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=cells))
    assert (out.type_guess, out.type_matched, out.ask) == (expected, True, True)


def test_a_keyword_beats_the_cell_count() -> None:
    assert autocurate.better_type("Place", 10) == ("text", True)
    assert autocurate.better_type("PAN", 12) == ("pan", True)


def test_render_follows_the_type() -> None:
    date = _curate_one(_field("Number", kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=8))
    assert date.render["format"] == "DDMMYYYY"
    ifsc = _curate_one(_field("Number", kind="comb", confidence=ingest.CONFIDENCE_COMB, cells=11))
    assert ifsc.render["case"] == "upper"
    bank = _curate_one(_field("Receiving Bank Name"))  # The scanner said "name".
    assert bank.type_guess == "text"
    assert "case" not in bank.render
    name = _curate_one(_field("નામ"))
    assert name.render["case"] == "upper"


def test_only_contract_types_come_out_and_blank_regions_get_none() -> None:
    allowed = {t.value for t in FieldType}
    for pdf in (MOCK_PDF.read_bytes(), NEFT_PDF.read_bytes(), _acroform_pdf()):
        raw = ingest.propose(pdf)
        for before, after in zip(raw.fields, autocurate.curate(raw).fields):
            if before.type_guess is None:
                assert after.type_guess is None
            else:
                assert after.type_guess is None or after.type_guess in allowed


def test_a_choice_or_tick_type_from_the_pdf_is_not_replaced() -> None:
    choice = _field(
        "Name of state",
        kind="acroform",
        strategy="acroform",
        confidence=ingest.CONFIDENCE_ACROFORM,
        type_guess="enum",
        options={"gj": {"en": "Gujarat"}},
    )
    assert _curate_one(choice).type_guess == "enum"


# --- the gate, purity, idempotence ------------------------------------------


def test_a_low_confidence_box_is_not_asked() -> None:
    out = _curate_one(_field("Full Name", confidence=ingest.CONFIDENCE_BELOW, ask=True))
    assert out.skip_reason is None
    assert out.ask is False


def test_a_box_someone_turned_off_stays_off() -> None:
    out = _curate_one(_field("Full Name", confidence=ingest.CONFIDENCE_COMB, ask=False))
    assert out.skip_reason is None
    assert out.ask is False


def test_ask_is_true_only_without_a_reason_and_above_the_threshold() -> None:
    for pdf in (MOCK_PDF.read_bytes(), NEFT_PDF.read_bytes()):
        for f in autocurate.curate(ingest.propose(pdf)).fields:
            if f.ask:
                assert f.skip_reason is None
                assert f.confidence >= ingest.ASK_THRESHOLD


def test_the_input_is_not_changed() -> None:
    raw = ingest.propose(MOCK_PDF.read_bytes())
    before = raw.model_dump()
    out = autocurate.curate(raw)
    assert raw.model_dump() == before
    assert out is not raw
    out.fields[1].render["size"] = 99.0
    out.fields[1].placement["cells"] = 1
    assert raw.model_dump() == before


@pytest.mark.parametrize("pdf_path", [MOCK_PDF, NEFT_PDF])
def test_curate_is_idempotent(pdf_path: Path) -> None:
    once = autocurate.curate(ingest.propose(pdf_path.read_bytes()))
    assert autocurate.curate(once) == once
    acro = autocurate.curate(ingest.propose(_acroform_pdf()))
    assert autocurate.curate(acro) == acro


# --- the curated proposal still becomes a pack -------------------------------


def test_the_mock_form_still_builds_and_asks_no_skipped_box() -> None:
    pdf = MOCK_PDF.read_bytes()
    curated = autocurate.curate(ingest.propose(pdf))
    pack = pack_builder.build_pack(curated, pdf, form_id="up_x")
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    asked = set(service.require + service.optional)
    skipped = {f.id for f in curated.fields if not f.ask}
    assert asked == {f.id for f in curated.fields if f.ask}
    assert not asked & skipped
    assert {"full_name", "date_of_birth", "mobile_number", "pan", "guardian_name"} <= asked
    assert not {"male", "female", "third_gender", "bolo_seva_demo_bank", "for_minors_only"} & asked
    assert pack.fieldmap.get("blank_signature_of_applicant") is not None


def test_the_fillable_pdf_still_builds_and_asks_no_skipped_box() -> None:
    pdf = _acroform_pdf()
    curated = autocurate.curate(ingest.propose(pdf))
    pack = pack_builder.build_pack(curated, pdf, form_id="up_x")
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    assert service.require == ["full_name"]
    assert service.optional == ["mobile_number"]
    skipped = {f.id for f in curated.fields if not f.ask}
    assert not set(service.require + service.optional) & skipped


# --- a real bank form --------------------------------------------------------


def test_the_neft_slip_asks_far_fewer_boxes_and_no_secret_or_office_box() -> None:
    pdf = NEFT_PDF.read_bytes()
    raw = ingest.propose(pdf)
    curated = autocurate.curate(raw)
    before, after = len(raw.to_ask()), len(curated.to_ask())
    assert after > 0
    assert after <= before * 0.7
    for f in curated.to_ask():
        assert autocurate.skip_reason_for(f.label) is None
        assert not autocurate.looks_like_heading(f)
        assert not autocurate.looks_like_option(f)
    assert len(curated.fields) == len(raw.fields)
    pack = pack_builder.build_pack(curated, pdf, form_id="up_neft")
    service = pack.services[pack_builder.UPLOAD_SERVICE_ID]
    skipped = {f.id for f in curated.fields if not f.ask}
    assert not set(service.require + service.optional) & skipped
