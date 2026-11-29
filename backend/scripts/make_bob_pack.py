"""Build the Bank of Baroda form pack from an ingester proposal. Task A2.4.

This is the review step of PLAN.md section 2. ``ingest_form.py`` proposes 610
fields from the 20-page PDF. A human cannot check 610 fields today, and most of
them belong to sections this service does not use. So we pick the fields the
savings service needs, give each one a canonical id and a label, and drop the
rest.

We copy each placement from the proposal without a change. The anchor strings
come from the PDF itself, so we must never retype them: one wrong character and
the anchor stops matching.

Every field stays ``verified: false``. Nobody has compared this map to a branch
copy of the form. ``README.md`` in the pack lists what to check.

Usage, from the ``backend`` directory:

    python scripts/make_bob_pack.py <proposal.json> <form.pdf>
    python scripts/make_bob_pack.py <proposal.json> <form.pdf> --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

PACK_ID = "bob_aof_individual"
PACK_DIR = Path(__file__).resolve().parent.parent / "app" / "form_packs" / PACK_ID

# proposal id -> (canonical id, type, English, Gujarati, Hindi, max_chars)
# A field that is not here is dropped. The savings service does not use it.
PICK: dict[str, tuple[str, str, str, str, str, int | None]] = {
    "first_name": ("applicant_first_name", "name", "First name", "પહેલું નામ", "पहला नाम", 25),
    "middle_name": ("applicant_middle_name", "name", "Middle name", "વચલું નામ", "मध्य नाम", 25),
    "last_name": ("applicant_last_name", "name", "Surname", "અટક", "उपनाम", 25),
    # The father's and the mother's sections repeat the First/Last comb rows.
    # Occurrence 2 is the father. Occurrence 3 is the mother.
    "first_name_2": (
        "father_first_name", "name",
        "Father's or spouse's first name", "પિતા અથવા પતિ-પત્નીનું પહેલું નામ",
        "पिता या जीवनसाथी का पहला नाम", 25,
    ),
    "last_name_2": (
        "father_last_name", "name",
        "Father's or spouse's surname", "પિતા અથવા પતિ-પત્નીની અટક",
        "पिता या जीवनसाथी का उपनाम", 25,
    ),
    "first_name_3": (
        "mother_first_name", "name", "Mother's first name",
        "માતાનું પહેલું નામ", "माता का पहला नाम", 25,
    ),
    "last_name_3": (
        "mother_last_name", "name", "Mother's surname",
        "માતાની અટક", "माता का उपनाम", 25,
    ),
    "date_of_birth": ("dob", "date", "Date of birth", "જન્મ તારીખ", "जन्म तिथि", 8),
    "mobile_no_with_country_code": (
        "mobile", "mobile_in", "Mobile number", "મોબાઇલ નંબર", "मोबाइल नंबर", 10,
    ),
    "email_address": ("email", "text", "Email address", "ઈમેલ સરનામું", "ईमेल पता", 40),
    "current_address": (
        "address_line_1", "text", "Current address", "વર્તમાન સરનામું", "वर्तमान पता", 48,
    ),
    "city_state": ("city_state", "text", "City and state", "શહેર અને રાજ્ય", "शहर और राज्य", 40),
    "occupation": ("occupation", "text", "Occupation", "વ્યવસાય", "व्यवसाय", 24),
    "income": (
        "annual_income", "inr_amount", "Yearly income", "વર્ષની આવક", "सालाना आय", 12,
    ),
}

# A comb or a line needs a height. The proposal does not always give one.
# The scanner puts a value at the label's own corner. For these three the
# value cell sits further right, so we shift by hand after looking at a render.
NUDGE: dict[str, tuple[float, float]] = {
    # The first comb cell holds the "+" of the country code. Start in cell 2.
    "mobile": (23.71, 0.0),
    # The value area is the wide cell to the right of the orange label column.
    "address_line_1": (305.0, 17.0),
    "city_state": (48.0, 0.0),
}

DEFAULT_HEIGHT = 16.0
DEFAULT_SIZE = 10.0

# Keep the signature and photo areas of the first pages. They stay empty.
MAX_REGION_PAGE = 4


def _render_for(kind: str, field_type: str) -> dict[str, Any]:
    render: dict[str, Any] = {"font": "mono", "size": DEFAULT_SIZE, "align": "left"}
    if field_type in ("name", "text", "pan", "ifsc"):
        render["case"] = "upper"
    if field_type == "date":
        render["format"] = "DDMMYYYY"
    if kind == "comb":
        render["size"] = 9.5
    return render


def curate(proposal: dict[str, Any]) -> dict[str, Any]:
    """Pick the fields we need. Keep each placement exactly as proposed."""
    by_id = {f["id"]: f for f in proposal["fields"]}
    fields: list[dict[str, Any]] = []
    missing: list[str] = []

    for proposal_id, (canonical, ftype, en, gu, hi, max_chars) in PICK.items():
        raw = by_id.get(proposal_id)
        if raw is None:
            missing.append(proposal_id)
            continue
        placement = dict(raw["placement"])
        kind = placement["type"]
        shift = NUDGE.get(canonical)
        if shift:
            placement["dx"] = float(placement.get("dx", 0.0)) + shift[0]
            placement["dy"] = float(placement.get("dy", 0.0)) + shift[1]
        if kind == "comb":
            placement.setdefault("height", DEFAULT_HEIGHT)
        if kind == "line":
            placement.setdefault("height", DEFAULT_HEIGHT)
        field: dict[str, Any] = {
            "id": canonical,
            "page": raw["page"],
            "type": ftype,
            "label": {"en": en, "gu": gu, "hi": hi},
            "placement": placement,
            "render": _render_for(kind, ftype),
            "verified": False,
        }
        if max_chars is not None:
            cells = placement.get("cells")
            field["max_chars"] = min(max_chars, cells) if cells else max_chars
        fields.append(field)

    # Signature, thumb and photo areas. The filler never marks them.
    for raw in proposal["fields"]:
        if raw["placement"]["type"] != "region":
            continue
        if raw["page"] > MAX_REGION_PAGE:
            continue
        label = raw.get("label", {}).get("en") or raw["id"].replace("_", " ").title()
        fields.append(
            {
                "id": f"blank_{raw['id']}"[:60],
                "page": raw["page"],
                "label": {"en": label, "gu": label, "hi": label},
                "placement": raw["placement"],
                "render": {
                    "leave_blank": True,
                    "reason": "signature_required_in_person",
                },
                "verified": False,
            }
        )

    if missing:
        print(f"WARNING: the proposal has no field for {missing}", file=sys.stderr)

    return {
        "strategy_notes": (
            "Curated from a scripts/ingest_form.py proposal of the official PDF. "
            "Anchored placements come from the PDF text, so dx and dy run from the "
            "label's bottom-left to the box's bottom-left, in PDF points with y up. "
            "Every field is unverified: nobody has compared this map to a branch copy."
        ),
        "fields": fields,
    }


def source_json(pdf: Path, pages: int) -> dict[str, Any]:
    return {
        "form_id": PACK_ID,
        "version": "2026-11",
        "bank": {
            "code": "BARB",
            "name": {
                "en": "Bank of Baroda",
                "gu": "બેંક ઓફ બરોડા",
                "hi": "बैंक ऑफ़ बड़ौदा",
            },
        },
        "title": {
            "en": "Account Opening Form for Individuals",
            "gu": "વ્યક્તિગત ખાતું ખોલવાનું ફોર્મ",
            "hi": "व्यक्तिगत खाता खोलने का फॉर्म",
        },
        "official_page": "https://bankofbaroda.bank.in/download-forms",
        "pdf_url": (
            "https://ifsc.bankofbaroda.in/-/media/project/bob/countrywebsites/"
            "IFSC/Uploader/AOF-Individual-Final.pdf"
        ),
        "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(),
        "downloaded_at": "2026-11-30",
        "pages": pages,
        "verified": False,
        "verification_note": (
            "The PDF is the bank's own published file, unmodified. The field "
            "positions were auto-scanned and then curated by hand. Nobody has "
            "checked them against a branch copy. See README.md in this pack."
        ),
        "specimen": False,
    }


SERVICES = {
    "savings_regular": {
        "label": {
            "en": "Savings account, single holder",
            "gu": "બચત ખાતું, એક ધારક",
            "hi": "बचत खाता, एक धारक",
        },
        "require": [
            "applicant_first_name",
            "applicant_last_name",
            "father_first_name",
            "father_last_name",
            "dob",
            "mobile",
            "address_line_1",
            "city_state",
            "occupation",
            "annual_income",
        ],
        "skip": ["applicant_middle_name", "mother_first_name", "mother_last_name", "email"],
    },
    "savings_minor_guardian": {
        "label": {
            "en": "Savings account for a minor",
            "gu": "સગીર માટે બચત ખાતું",
            "hi": "नाबालिग के लिए बचत खाता",
        },
        "require": [
            "applicant_first_name",
            "applicant_last_name",
            "dob",
            "father_first_name",
            "father_last_name",
            "mother_first_name",
            "mother_last_name",
            "mobile",
            "address_line_1",
            "city_state",
        ],
        "skip": ["occupation", "annual_income", "email"],
    },
}

RULES = {
    "minor": {
        "trigger": "age(dob) < 18",
        "effects": [
            "switch_to:savings_minor_guardian",
            "require:father_first_name",
            "require:father_last_name",
            "require:mother_first_name",
            "require:mother_last_name",
            "say:minor_account_explain",
        ],
        "note": "An applicant under 18 needs a guardian to operate the account.",
    },
    "nominee": {
        "note": (
            "Section 45ZA allows one nominee only, and a nominee cannot be a "
            "trust, a society or an office bearer. A nominee under 18 needs an "
            "appointee. The nominee boxes of this form are not yet mapped."
        )
    },
}

README = """# Bank of Baroda — Account Opening Form for Individuals

The PDF in this folder is the bank's own published file, byte for byte as
downloaded. We added nothing to it. `source.json` records where it came from
and its SHA-256.

## Fields to verify against a branch copy

Nobody has checked this map against a printed form. Every field is marked
`verified: false`. Check these before anyone signs a printed output:

1. **Every comb pitch.** The scanner measured the cell width from the page
   rules. A pitch that is off by a point drifts across 25 cells.
2. **`mobile`.** The label says "with country code" and the comb has 13 cells.
   We write 10 digits from the first cell. If the first cells are for the
   country code, the digits sit in the wrong boxes.
3. **`gender` is not mapped.** The form uses M / F / T tick boxes and the
   scanner proposed a line, which printed the word on top of the label. Map
   the three boxes as a `checkbox_group` and add the field back.
4. **`dob`.** Confirm the box wants DDMMYYYY and not DD/MM/YYYY.
5. **PAN.** The scanner found a 7-cell comb next to the PAN label. A PAN is 10
   characters, so that reading is wrong. PAN is left out of this pack until
   somebody looks at the page.
6. **The joint-holder and nominee sections.** Pages 4 and after repeat the name
   fields for a second holder. They are not mapped.
7. **Which page a signature belongs to.** We kept the regions the scanner found
   on pages 1 to 4 and left them empty, which is always safe.

## What is not mapped

The form has 20 pages and the scanner proposed 610 positions. This pack maps 13
value fields for one service. Everything else is out of scope for now.
"""


def write_pack(proposal_path: Path, pdf_path: Path, check: bool) -> int:
    proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
    fieldmap = curate(proposal)
    pages = int(proposal.get("pages") or 0)
    if not pages:
        from pypdf import PdfReader

        pages = len(PdfReader(str(pdf_path)).pages)

    if check:
        existing = PACK_DIR / "fieldmap.json"
        if not existing.is_file():
            print("OUT OF DATE: the pack is missing")
            return 1
        same = json.loads(existing.read_text(encoding="utf-8")) == fieldmap
        print("up to date" if same else "OUT OF DATE: run scripts/make_bob_pack.py")
        return 0 if same else 1

    PACK_DIR.mkdir(parents=True, exist_ok=True)
    target_pdf = PACK_DIR / "form.pdf"
    if not target_pdf.is_file() or target_pdf.read_bytes() != pdf_path.read_bytes():
        shutil.copyfile(pdf_path, target_pdf)

    (PACK_DIR / "fieldmap.json").write_text(
        json.dumps(fieldmap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (PACK_DIR / "source.json").write_text(
        json.dumps(source_json(target_pdf, pages), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (PACK_DIR / "services.json").write_text(
        json.dumps(SERVICES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (PACK_DIR / "rules.json").write_text(
        json.dumps(RULES, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (PACK_DIR / "README.md").write_text(README, encoding="utf-8")

    values = sum(1 for f in fieldmap["fields"] if not f["render"].get("leave_blank"))
    blanks = len(fieldmap["fields"]) - values
    print(f"Wrote {PACK_DIR}")
    print(f"  {values} value field(s), {blanks} blank-by-design area(s), {pages} page(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("proposal", type=Path, help="the ingest_form.py output")
    parser.add_argument("pdf", type=Path, help="the official PDF")
    parser.add_argument("--check", action="store_true", help="do not write; exit 1 if stale")
    args = parser.parse_args(argv)
    return write_pack(args.proposal, args.pdf, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
