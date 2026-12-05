"""Curate an ingester proposal into a form pack, for any form.

``ingest_form.py`` proposes every position it can find. A real form gives
hundreds, and most belong to sections one service never uses. This script
picks the fields a service needs, gives each a canonical id and a label in
three languages, and drops the rest.

Each placement is copied from the proposal without a change. The anchor
strings come from the PDF itself, so we never retype them: one wrong
character and the anchor stops matching.

Every field stays ``verified: false``. Nobody has compared these maps to a
printed form.

Usage, from the ``backend`` directory:

    python scripts/make_pack.py <pack_id> <proposal.json> <form.pdf>
    python scripts/make_pack.py --list
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

PACKS_ROOT = Path(__file__).resolve().parent.parent / "app" / "form_packs"

DEFAULT_HEIGHT = 16.0
DEFAULT_SIZE = 10.0

# A field entry: (canonical id, type, English, Gujarati, Hindi, max_chars)
Pick = tuple[str, str, str, str, str, "int | None"]


SPECS: dict[str, dict[str, Any]] = {
    # -----------------------------------------------------------------
    # Bank of Baroda, NEFT / RTGS paying slip (Form No. 404, Annexure II)
    # -----------------------------------------------------------------
    "bob_neft_rtgs_slip": {
        "bank_code": "BARB",
        "bank_name": {
            "en": "Bank of Baroda",
            "gu": "બેંક ઓફ બરોડા",
            "hi": "बैंक ऑफ़ बड़ौदा",
        },
        "title": {
            "en": "NEFT / RTGS paying slip (Form 404)",
            "gu": "NEFT / RTGS ચુકવણી સ્લિપ (ફોર્મ ૪૦૪)",
            "hi": "NEFT / RTGS भुगतान पर्ची (फॉर्म ४०४)",
        },
        "official_page": "https://bankofbaroda.bank.in/download-forms",
        "pdf_url": None,
        # The scanner drops a value below its label when it finds no room on
        # the right. This form is a two-column table, so the value belongs
        # beside the label. These shifts come from looking at a render.
        "nudge": {
            "beneficiary_ifsc": (152.0, 17.0),
            # The scanner put this past the end of its writing line, where
            # the printed text of the next column starts. Pull it back on.
            "mobile": (-120.0, 0.0),
            "amount_in_words_bank_copy": (125.0, 17.0),
        },
        "picks": {
            "name_of_a_c_holder_sender": (
                "sender_name", "name", "Your name as it is on the account",
                "ખાતામાં તમારું નામ", "खाते में आपका नाम", 40,
            ),
            "senders_a_c_no_of_base_branch": (
                "sender_account_no", "text", "Your account number",
                "તમારો ખાતા નંબર", "आपका खाता नंबर", 20,
            ),
            "favouring_beneficiary_name": (
                "beneficiary_name", "name", "Who you are paying",
                "કોને પૈસા મોકલવા છે", "किसे पैसे भेजने हैं", 40,
            ),
            "receiving_bank_name": (
                "beneficiary_bank", "name", "Their bank",
                "તેમની બેંક", "उनका बैंक", 30,
            ),
            "receiving_branch_name": (
                "beneficiary_branch", "name", "Their branch",
                "તેમની શાખા", "उनकी शाखा", 30,
            ),
            "receiving_branch_ifs_code": (
                "beneficiary_ifsc", "ifsc", "Their IFSC code",
                "તેમનો IFSC કોડ", "उनका IFSC कोड", 11,
            ),
            "beneficiary_a_c_no": (
                "beneficiary_account_no", "text", "Their account number",
                "તેમનો ખાતા નંબર", "उनका खाता नंबर", 18,
            ),
            "total_amount_in_words": (
                "amount_in_words", "text", "Amount in words",
                "રકમ શબ્દોમાં", "राशि शब्दों में", 36,
            ),
            # The same line on the bank's copy of the slip.
            "total_amount_in_words_2": (
                "amount_in_words_bank_copy", "text", "Amount in words (bank copy)",
                "રકમ શબ્દોમાં (બેંક નકલ)", "राशि शब्दों में (बैंक प्रति)", 36,
            ),
            "tel_mob_no_2": (
                "mobile", "mobile_in", "Your mobile number",
                "તમારો મોબાઇલ નંબર", "आपका मोबाइल नंबर", 10,
            ),
            "pan": ("pan", "pan", "Your PAN", "તમારો પાન નંબર", "आपका पैन नंबर", 10),
            "date": ("date", "date", "Date", "તારીખ", "दिनांक", 10),
        },
        "services": {
            "neft_transfer": {
                "label": {
                    "en": "Send money by NEFT or RTGS",
                    "gu": "NEFT કે RTGS થી પૈસા મોકલો",
                    "hi": "NEFT या RTGS से पैसे भेजें",
                },
                "require": [
                    "sender_name",
                    "sender_account_no",
                    "beneficiary_name",
                    "beneficiary_bank",
                    "beneficiary_branch",
                    "beneficiary_ifsc",
                    "beneficiary_account_no",
                    "amount_in_words",
                    "amount_in_words_bank_copy",
                    "mobile",
                    "date",
                ],
                "skip": ["pan"],
                "ask_only_if": {},
            }
        },
        "rules": {
            "large_amount_needs_pan": {
                "note": (
                    "A bank usually asks for a PAN above a threshold. We do not "
                    "know the current threshold, so we do not set one. Ask the "
                    "branch. The PAN field is in the map and starts as skipped."
                )
            },
            "we_never_move_money": {
                "note": (
                    "Bolo Seva fills this slip and nothing else. The user prints "
                    "it, signs it and hands it to the branch. No money moves "
                    "through this application and no bank system is contacted."
                )
            },
        },
        "readme_extra": (
            "## What this form does and does not do\n\n"
            "This is a paying slip. Bolo Seva fills the paper. The user signs it\n"
            "and hands it to the branch. **No money moves through this\n"
            "application.** We never contact a bank system, never log in and\n"
            "never authorise a transfer.\n\n"
            "## Fields to verify\n\n"
            "1. **The counterfoil.** The form carries a second, shorter set of\n"
            "   labels for the customer's copy. We map the main set only, so the\n"
            "   counterfoil prints blank. Map the second set as well before use.\n"
            "2. **The amount boxes.** `Amount`, `Exchange` and `Total amount` are\n"
            "   three separate boxes. We fill the words line only, because the\n"
            "   figure boxes need a check against a printed form first.\n"
            "3. **`beneficiary_account_no`** is an 18-cell comb. Confirm that an\n"
            "   account number shorter than 18 digits starts in the first cell.\n"
            "4. **NEFT or RTGS.** The form asks which one. That tick box is not\n"
            "   mapped yet.\n"
        ),
    },
    # -----------------------------------------------------------------
    # Bank of Baroda, CKYC supplementary declaration for individuals
    # -----------------------------------------------------------------
    "bob_ckyc_declaration": {
        "bank_code": "BARB",
        "bank_name": {
            "en": "Bank of Baroda",
            "gu": "બેંક ઓફ બરોડા",
            "hi": "बैंक ऑफ़ बड़ौदा",
        },
        "title": {
            "en": "CKYC supplementary declaration for individuals",
            "gu": "વ્યક્તિગત ખાતા માટે CKYC પૂરક ઘોષણા",
            "hi": "व्यक्तिगत खातों के लिए सी-केवाईसी अतिरिक्त घोषणा",
        },
        "official_page": "https://bankofbaroda.bank.in/download-forms",
        "pdf_url": None,
        # Only the wide character combs are mapped. The scanner read the
        # tick-box groups as plain lines, and a mark in the wrong box is worse
        # than an empty one, so those stay out. README.md lists them.
        "picks": {
            "name_same_as_id_proof": (
                "full_name_as_per_id", "name", "Full name, exactly as on your ID",
                "પૂરું નામ, ઓળખપત્ર પ્રમાણે", "पूरा नाम, पहचान पत्र के अनुसार", 30,
            ),
            "mother_name": (
                "mother_name", "name", "Mother's name",
                "માતાનું નામ", "माता का नाम", 30,
            ),
            "maiden_name_if_any": (
                "maiden_name", "name", "Maiden name, if any",
                "લગ્ન પહેલાંનું નામ, જો હોય તો", "विवाह पूर्व का नाम, यदि हो", 30,
            ),
            "place_city_of_birth": (
                "place_of_birth", "text", "Town or city where you were born",
                "જન્મ સ્થળ", "जन्म स्थान", 9,
            ),
        },
        "services": {
            "ckyc_declaration": {
                "label": {
                    "en": "CKYC declaration for a new account",
                    "gu": "નવા ખાતા માટે CKYC ઘોષણા",
                    "hi": "नए खाते के लिए सी-केवाईसी घोषणा",
                },
                "require": ["full_name_as_per_id", "mother_name", "place_of_birth"],
                "skip": ["maiden_name"],
                "ask_only_if": {},
            }
        },
        "rules": {
            "name_must_match_id": {
                "note": (
                    "CKYC asks for the name exactly as it reads on the identity "
                    "document. A spelling that differs from the ID is the most "
                    "common reason a CKYC record is rejected. Read it back."
                )
            }
        },
        "readme_extra": "## What is mapped\n\nFour character-cell fields on the English page: the full name as it reads\non the ID, the mother's name, the maiden name and the place of birth. One\nsignature area stays empty by design.\n\n## What is not mapped, and why\n\n1. **The tick-box groups.** Gender, marital status, citizenship,\n   residential status and occupation type are tick boxes. The scanner read\n   each option caption as a separate text line. Printing a word on a\n   caption is worse than leaving the box empty, so they are out. Map them\n   as `checkbox_group` placements before adding them back.\n2. **The split dates.** Page 6 writes a date as three combs, of 2, 2 and 4\n   cells, for DD, MM and YYYY. Our `date` type renders into one box, so a\n   split date needs three fields or a new placement type.\n3. **The Aadhaar row.** The scanner found a 2-cell comb beside the Aadhaar\n   label. That is the document type code, not the number.\n4. **The address block and the document rows.** Not mapped.\n5. **The Hindi pages.** Pages 1 to 4 repeat this form in Hindi. Only the\n   English page is mapped.\n",
    },
    # -----------------------------------------------------------------
    # Government scheme forms: PMJJBY, PMSBY (Bank of Baroda's files), APY
    # -----------------------------------------------------------------
    # These three have no picks on purpose. Their forms are tables and tick
    # boxes: the scanner's proposal named parts of two-line labels ("Date",
    # "holder", "Yes"), and the filler counts those occurrences differently,
    # so proposed boxes landed on the wrong row. Each pack was mapped by hand
    # from the page's printed rules (see its README.md). With no picks,
    # ``build`` lists the candidates and stops: it cannot overwrite that map.
    "bob_pmjjby_consent": {
        "bank_code": "BARB",
        "bank_name": {
            "en": "Bank of Baroda",
            "gu": "બેંક ઓફ બરોડા",
            "hi": "बैंक ऑफ़ बड़ौदा",
        },
        "title": {
            "en": "PMJJBY consent-cum-declaration form (life insurance enrolment)",
            "gu": "PMJJBY સંમતિ-સહ-ઘોષણા ફોર્મ (જીવન વીમામાં નોંધણી)",
            "hi": "PMJJBY सहमति-सह-घोषणा प्रपत्र (जीवन बीमा में नामांकन)",
        },
        "official_page": "https://bankofbaroda.bank.in/download-forms",
        "pdf_url": (
            "https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/content/"
            "download-forms/personal/you-can-see-below-links-also/pmjjby-consent-merged-form-22-28.pdf"
        ),
        "picks": {},
    },
    "bob_pmsby_consent": {
        "bank_code": "BARB",
        "bank_name": {
            "en": "Bank of Baroda",
            "gu": "બેંક ઓફ બરોડા",
            "hi": "बैंक ऑफ़ बड़ौदा",
        },
        "title": {
            "en": "PMSBY consent-cum-declaration form (accident insurance enrolment)",
            "gu": "PMSBY સંમતિ-સહ-ઘોષણા ફોર્મ (અકસ્માત વીમામાં નોંધણી)",
            "hi": "PMSBY सहमति-सह-घोषणा प्रपत्र (दुर्घटना बीमा में नामांकन)",
        },
        "official_page": "https://bankofbaroda.bank.in/download-forms",
        "pdf_url": (
            "https://bankofbaroda.bank.in/-/media/project/bob/countrywebsites/india/content/"
            "download-forms/personal/you-can-see-below-links-also/pmsby-consent-merged-form-22-28.pdf"
        ),
        "picks": {},
    },
    # Not a bank's form: PFRDA's recordkeeping agency publishes it for every
    # bank and post office. "PFRD" names the issuer (see the pack's README.md).
    "pfrda_apy_registration": {
        "bank_code": "PFRD",
        "bank_name": {
            "en": "Atal Pension APY (PFRDA's scheme form, for any bank)",
            "gu": "અટલ પેન્શન APY (PFRDA નું યોજના ફોર્મ, કોઈ પણ બેંક માટે)",
            "hi": "अटल पेंशन APY (PFRDA का योजना फॉर्म, किसी भी बैंक के लिए)",
        },
        "title": {
            "en": "Atal Pension Yojana (APY) subscriber registration form",
            "gu": "અટલ પેન્શન યોજના (APY) નોંધણી ફોર્મ",
            "hi": "अटल पेंशन योजना (APY) पंजीकरण फॉर्म",
        },
        "official_page": "https://www.npscra.proteantech.in/nsdl-forms.php",
        "pdf_url": "https://www.npscra.proteantech.in/nsdl/forms/APY_Subscriber_Registration_Form.pdf",
        "picks": {},
    },
}


def _render_for(kind: str, field_type: str) -> dict[str, Any]:
    render: dict[str, Any] = {"font": "mono", "size": DEFAULT_SIZE, "align": "left"}
    if field_type in ("name", "text", "pan", "ifsc"):
        render["case"] = "upper"
    if field_type == "date":
        render["format"] = "DD/MM/YYYY"
    if kind == "comb":
        render["size"] = 9.5
    return render


def curate(proposal: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    by_id = {f["id"]: f for f in proposal["fields"]}
    fields: list[dict[str, Any]] = []
    missing: list[str] = []

    for proposal_id, pick in spec["picks"].items():
        canonical, ftype, en, gu, hi, max_chars = pick
        raw = by_id.get(proposal_id)
        if raw is None:
            missing.append(proposal_id)
            continue
        placement = dict(raw["placement"])
        kind = placement["type"]
        if kind in ("comb", "line"):
            placement.setdefault("height", DEFAULT_HEIGHT)
        for dx, dy in [spec.get("nudge", {}).get(canonical, (0.0, 0.0))]:
            placement["dx"] = float(placement.get("dx", 0.0)) + dx
            placement["dy"] = float(placement.get("dy", 0.0)) + dy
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

    # Keep every signature and photo area. The filler never marks them.
    for raw in proposal["fields"]:
        if raw["placement"]["type"] != "region":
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
            "An anchored placement measures dx and dy from the label's bottom-left "
            "corner to the box's bottom-left corner, in PDF points with y up. "
            "Every field is unverified."
        ),
        "fields": fields,
    }


def suggest(proposal: dict[str, Any], limit: int = 60) -> None:
    """Print the fields worth picking, so a human can write the spec."""
    import re

    for f in proposal["fields"]:
        anchor = (f["placement"].get("anchor") or {}).get("text", "")
        if not re.search(r"[A-Za-z]{3}", anchor):
            continue
        kind = f["placement"]["type"]
        print(f"  {f['id']:<36} p{f['page']} {kind:<6} {f.get('type')} <- {anchor[:50]!r}")
        limit -= 1
        if limit <= 0:
            return


def build(pack_id: str, proposal_path: Path, pdf_path: Path) -> int:
    spec = SPECS.get(pack_id)
    if spec is None:
        print(f"Unknown pack id {pack_id!r}. Known: {sorted(SPECS)}", file=sys.stderr)
        return 2
    proposal = json.loads(proposal_path.read_text(encoding="utf-8"))
    if not spec["picks"]:
        print(f"{pack_id} has no picks yet. Candidate fields:\n", file=sys.stderr)
        suggest(proposal)
        return 2

    fieldmap = curate(proposal, spec)
    pack_dir = PACKS_ROOT / pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    target_pdf = pack_dir / "form.pdf"
    if not target_pdf.is_file() or target_pdf.read_bytes() != pdf_path.read_bytes():
        shutil.copyfile(pdf_path, target_pdf)

    from pypdf import PdfReader

    pages = len(PdfReader(str(target_pdf)).pages)
    source = {
        "form_id": pack_id,
        "version": "2026-11",
        "bank": {"code": spec["bank_code"], "name": spec["bank_name"]},
        "title": spec["title"],
        "official_page": spec["official_page"],
        "pdf_url": spec["pdf_url"],
        "sha256": hashlib.sha256(target_pdf.read_bytes()).hexdigest(),
        "downloaded_at": "2026-11-30",
        "pages": pages,
        "verified": False,
        "verification_note": (
            "The PDF is the bank's own published file, unmodified. The field "
            "positions were auto-scanned and then curated by hand. Nobody has "
            "checked them against a printed form. See README.md in this pack."
        ),
        "specimen": False,
    }

    (pack_dir / "fieldmap.json").write_text(
        json.dumps(fieldmap, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (pack_dir / "source.json").write_text(
        json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (pack_dir / "services.json").write_text(
        json.dumps(spec["services"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (pack_dir / "rules.json").write_text(
        json.dumps(spec["rules"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (pack_dir / "README.md").write_text(
        f"# {spec['title']['en']}\n\n"
        "The PDF in this folder is the bank's own published file, byte for byte\n"
        "as downloaded. We added nothing to it.\n\n" + spec["readme_extra"],
        encoding="utf-8",
    )

    values = sum(1 for f in fieldmap["fields"] if not f["render"].get("leave_blank"))
    blanks = len(fieldmap["fields"]) - values
    print(f"Wrote {pack_dir}")
    print(f"  {values} value field(s), {blanks} blank-by-design area(s), {pages} page(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pack_id", nargs="?", help="a key of SPECS")
    parser.add_argument("proposal", nargs="?", type=Path)
    parser.add_argument("pdf", nargs="?", type=Path)
    parser.add_argument("--list", action="store_true", help="list the known pack ids")
    args = parser.parse_args(argv)

    if args.list:
        for key, spec in sorted(SPECS.items()):
            ready = "ready" if spec["picks"] else "no picks yet"
            print(f"  {key:<28} {spec['title']['en']}  [{ready}]")
        return 0
    if not (args.pack_id and args.proposal and args.pdf):
        parser.error("give a pack id, a proposal and a PDF, or use --list")
    return build(args.pack_id, args.proposal, args.pdf)


if __name__ == "__main__":
    raise SystemExit(main())
