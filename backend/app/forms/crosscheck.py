"""Checks that compare one answer with another.

Each box is checked on its own when it is heard: the checksum, the format,
the width. Some mistakes only show when two boxes are read together: a PIN
code from Gujarat under a Maharashtra address, an IFSC code of one bank next
to the name of another, money sent to the account it leaves from.

A bank clerk catches these by eye and sends the customer home. We say them
while the customer is still here.

Two kinds of finding:

* a **blocker** cannot be right (a birth date in the future, a guardian who
  is a child). The agent asks the box again and the form does not print.
* a **warning** is probably a slip but may be right (a branch of another
  state). The agent says it once and the customer decides.

The checks find their boxes by type and by the words in the box id, so they
work on every pack and stay silent where a form has no such boxes. Nothing
here logs a value.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from app.clock import today as india_today
from app.forms.models import FieldDef, FieldType, FieldValue
from app.forms.pack import FormPack
from app.validators.age import age_on

ADULT_AGE = 18
MAX_AGE = 120

Severity = Literal["blocker", "warning"]


@dataclass(frozen=True)
class CrossFinding:
    code: str  # Also the key of the spoken sentence: "cross_<code>".
    severity: Severity
    field_ids: tuple[str, ...]  # The boxes that disagree. The first one is asked again.
    message: str  # English, for the checklist and the API. Carries no value.


# The first two digits of a PIN code name a postal region. Each region lies in
# these states and territories. Source: India Post's PIN numbering (the first
# digit is the zone, the second the sub-zone). Only the two-digit level is
# used, which is stable; a wrong match here is a warning, never a blocker.
_PIN_STATES: dict[str, tuple[str, ...]] = {
    "11": ("delhi",),
    "12": ("haryana",), "13": ("haryana",),
    "14": ("punjab",), "15": ("punjab",),
    "16": ("chandigarh", "punjab", "haryana"),
    "17": ("himachal pradesh",),
    "18": ("jammu", "kashmir", "ladakh"), "19": ("jammu", "kashmir", "ladakh"),
    **{str(n): ("uttar pradesh", "uttarakhand") for n in range(20, 29)},
    **{str(n): ("rajasthan",) for n in range(30, 35)},
    **{str(n): ("gujarat", "daman", "diu", "dadra", "nagar haveli") for n in range(36, 40)},
    **{str(n): ("maharashtra", "goa") for n in range(40, 45)},
    **{str(n): ("madhya pradesh", "chhattisgarh") for n in range(45, 50)},
    "50": ("telangana", "andhra pradesh"),
    **{str(n): ("andhra pradesh", "telangana") for n in range(51, 54)},
    **{str(n): ("karnataka",) for n in range(56, 60)},
    **{str(n): ("tamil nadu", "puducherry", "pondicherry") for n in range(60, 67)},
    **{str(n): ("kerala", "lakshadweep", "mahe", "puducherry") for n in range(67, 70)},
    **{str(n): ("west bengal", "sikkim", "andaman", "nicobar") for n in range(70, 75)},
    **{str(n): ("odisha", "orissa") for n in range(75, 78)},
    "78": ("assam",),
    "79": ("arunachal pradesh", "manipur", "meghalaya", "mizoram", "nagaland", "tripura", "assam"),
    **{str(n): ("bihar", "jharkhand") for n in range(80, 86)},
}
_ALL_STATES = sorted({name for names in _PIN_STATES.values() for name in names}, key=len, reverse=True)

# The first four letters of an IFSC code name the bank. Words that must appear
# in the bank's name for the two to agree. Only large banks; an unknown code
# is never judged.
_IFSC_BANKS: dict[str, tuple[str, ...]] = {
    "SBIN": ("state bank", "sbi"),
    "BARB": ("baroda", "bob"),
    "PUNB": ("punjab national", "pnb"),
    "CNRB": ("canara",),
    "UBIN": ("union bank",),
    "BKID": ("bank of india", "boi"),
    "IDIB": ("indian bank",),
    "CBIN": ("central bank",),
    "IOBA": ("indian overseas", "iob"),
    "UCBA": ("uco",),
    "MAHB": ("maharashtra",),
    "PSIB": ("punjab and sind", "punjab & sind"),
    "HDFC": ("hdfc",),
    "ICIC": ("icici",),
    "UTIB": ("axis",),
    "KKBK": ("kotak",),
    "YESB": ("yes bank", "yes"),
    "INDB": ("indusind",),
    "IDFB": ("idfc",),
    "FDRL": ("federal",),
}


def _date(value: FieldValue) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(value))
    except ValueError:
        return None


def _filled(pack: FormPack, values: Mapping[str, FieldValue], kind: FieldType) -> list[FieldDef]:
    return [f for f in pack.fieldmap.fields if f.type is kind and values.get(f.id) not in (None, "")]


def _is_birth(field: FieldDef) -> bool:
    return bool(re.search(r"(^|_)(dob|birth)", field.id))


def _fold(text: FieldValue) -> str:
    return " ".join(re.sub(r"[^a-z0-9&]+", " ", str(text).lower()).split())


def _check_birth_dates(pack, values, today, out: list[CrossFinding]) -> None:
    for field in _filled(pack, values, FieldType.DATE):
        if not _is_birth(field):
            continue
        day = _date(values[field.id])
        if day is None:
            continue
        if day > today or age_on(day, today) > MAX_AGE:
            out.append(CrossFinding("dob_impossible", "blocker", (field.id,), f"{field.label.en} cannot be right."))
        elif "guardian" in field.id and age_on(day, today) < ADULT_AGE:
            out.append(
                CrossFinding("guardian_minor", "blocker", (field.id,), "The guardian must be 18 or older.")
            )


def _check_service_age(pack, values, service_id, today, out: list[CrossFinding]) -> None:
    """A minor's account for an adult, or an adult's account for a child."""
    if not service_id or not any("minor" in sid for sid in pack.services):
        return
    field = pack.fieldmap.get("dob")
    day = _date(values.get("dob")) if field is not None and values.get("dob") else None
    if day is None or day > today:
        return
    child = age_on(day, today) < ADULT_AGE
    if child != ("minor" in service_id):
        out.append(
            CrossFinding(
                "service_age_mismatch",
                "blocker",
                ("dob",),
                "The date of birth and the kind of account do not go together.",
            )
        )


def _state_partner(pack: FormPack, pin: FieldDef) -> FieldDef | None:
    """The box that names the state for this PIN code: the one of the same address block."""
    stem = re.sub(r"(pin_?code|pin)$", "", pin.id)
    names = [f"{stem}city_state", f"{stem}state"]
    if stem in ("address_", ""):
        names += ["city_state", "state"]
    return next((f for name in names if (f := pack.fieldmap.get(name)) is not None), None)


def _check_pin_state(pack, values, out: list[CrossFinding]) -> None:
    for pin in _filled(pack, values, FieldType.PINCODE):
        partner = _state_partner(pack, pin)
        said = _fold(values.get(partner.id)) if partner is not None and values.get(partner.id) else ""
        allowed = _PIN_STATES.get(str(values[pin.id])[:2])
        # The postal directory is exact where it is sure of the state; the
        # two-digit regions are the fallback for a PIN code it does not have.
        from app.forms import lookups

        info = lookups.pin_info(str(values[pin.id]))
        if info is not None and info[1] is not None:
            allowed = tuple(_fold(info[1]).replace(" & ", " ").split(" and ")) + (_fold(info[1]),)
        if not said or allowed is None:
            continue
        named = next((s for s in _ALL_STATES if re.search(rf"\b{re.escape(s)}\b", said)), None)
        if named is not None and named not in allowed:
            out.append(
                CrossFinding(
                    "pin_state_mismatch",
                    "warning",
                    (pin.id, partner.id),
                    f"{pin.label.en} does not look like a PIN code of the state in {partner.label.en}.",
                )
            )


def _check_ifsc_bank(pack, values, out: list[CrossFinding]) -> None:
    for ifsc in _filled(pack, values, FieldType.IFSC):
        stem = re.sub(r"ifsc.*$", "", ifsc.id)
        partner = next(
            (f for name in (f"{stem}bank", f"{stem}bank_name") if (f := pack.fieldmap.get(name)) is not None), None
        )
        words = _IFSC_BANKS.get(str(values[ifsc.id])[:4].upper())
        said = _fold(values.get(partner.id)) if partner is not None and values.get(partner.id) else ""
        if not said or words is None:
            continue
        if not any(re.search(rf"\b{re.escape(w)}\b", said) for w in words):
            out.append(
                CrossFinding(
                    "ifsc_bank_mismatch",
                    "warning",
                    (ifsc.id, partner.id),
                    f"{ifsc.label.en} belongs to another bank than {partner.label.en}.",
                )
            )


def _check_same_account(pack, values, out: list[CrossFinding]) -> None:
    """Money sent to the account it leaves from."""
    sender, receiver = values.get("sender_account_no"), values.get("beneficiary_account_no")
    if sender and receiver and re.sub(r"\D", "", str(sender)) == re.sub(r"\D", "", str(receiver)):
        if pack.fieldmap.get("sender_account_no") and pack.fieldmap.get("beneficiary_account_no"):
            out.append(
                CrossFinding(
                    "same_account",
                    "blocker",
                    ("beneficiary_account_no", "sender_account_no"),
                    "The two account numbers are the same.",
                )
            )


def _check_amount_words(pack, values, out: list[CrossFinding]) -> None:
    """An amount in figures and the same amount written in words by the customer."""
    from app.forms import filler

    # Words we write ourselves from the figure cannot disagree with it, and a
    # long amount is shared across continuation lines: neither is a customer's answer.
    ours = {
        f.id for f in pack.fieldmap.fields if (f.render.format or "").startswith(("words_of:", "copy_of:"))
    }
    continuation = {ref for f in pack.fieldmap.fields for ref in f.render.wrap_to}
    for field in pack.fieldmap.fields:
        if field.type is not FieldType.TEXT or "words" not in field.id:
            continue
        if field.id in ours or field.id in continuation or field.render.wrap_to:
            continue
        figure_id = re.sub(r"_?in_words.*$|_?words.*$", "", field.id)
        figure, words = values.get(figure_id), values.get(field.id)
        if not isinstance(figure, int) or not words:
            continue
        if _fold(filler.rupees_in_words(figure)) != _fold(words):
            out.append(
                CrossFinding(
                    "amount_words_mismatch",
                    "blocker",
                    (field.id, figure_id),
                    "The amount in words is not the amount in figures.",
                )
            )


def _check_nominee(pack, values, out: list[CrossFinding]) -> None:
    applicant = _fold(
        values.get("full_name")
        or " ".join(str(values.get(k) or "") for k in ("applicant_first_name", "applicant_last_name"))
    )
    if not applicant:
        return
    for field in _filled(pack, values, FieldType.NAME):
        if "nominee" in field.id and _fold(values[field.id]) == applicant:
            out.append(
                CrossFinding(
                    "nominee_is_applicant",
                    "warning",
                    (field.id,),
                    "The nominee has the same name as the account holder.",
                )
            )


def run(
    pack: FormPack,
    values: Mapping[str, FieldValue],
    *,
    service_id: str | None = None,
    today: dt.date | None = None,
) -> list[CrossFinding]:
    """Every cross-field finding for these values. Never log ``values``."""
    today = today or india_today()
    out: list[CrossFinding] = []
    _check_birth_dates(pack, values, today, out)
    _check_service_age(pack, values, service_id, today, out)
    _check_pin_state(pack, values, out)
    _check_ifsc_bank(pack, values, out)
    _check_same_account(pack, values, out)
    _check_amount_words(pack, values, out)
    _check_nominee(pack, values, out)
    return out


def about(findings: list[CrossFinding], field_id: str) -> list[CrossFinding]:
    """The findings that involve one box: what to say right after it was written."""
    return [f for f in findings if field_id in f.field_ids]
