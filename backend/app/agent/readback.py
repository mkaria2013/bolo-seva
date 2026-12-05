"""How much confirmation a box needs, and how the read-back is cut into parts.

Two rules that shorten the conversation without loosening the checks:

* **Tiers.** A wrong digit in a mobile number, an IFSC code or an amount sends
  money or messages to the wrong place, and a name must match the ID exactly.
  Those are read back and need a yes. A date, a PIN code, a choice or a line
  of address is written at once and echoed with the next question; a "no"
  takes it back. Every box is still read back before the final yes.

* **Parts.** Twenty values in one sentence cannot be checked by ear. The
  read-back goes part by part, at most five boxes each, with a yes for each.
  A correction re-reads only its own part.

Both are pure functions of the form pack and the plan. The model has no say.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from app.forms.models import FieldDef, FieldType
from app.forms.pack import FormPack

# One read-back part holds at most this many boxes.
MAX_PART = 5

EXPLICIT = "explicit"
IMPLICIT = "implicit"

# A mistake in one of these costs money, a rejected form or a lost message.
_EXPLICIT_TYPES = {
    FieldType.AADHAAR,
    FieldType.PAN,
    FieldType.MOBILE_IN,
    FieldType.IFSC,
    FieldType.INR_AMOUNT,
    FieldType.NAME,
}
# A free-text box that holds an account number is as sensitive as an IFSC code.
_ACCOUNT_MARKS = ("account", "a_c", "acct")


def confirm_tier(field: FieldDef) -> str:
    """"explicit" or "implicit" for this box. The pack may say; else the type decides."""
    if field.confirm is not None:
        return field.confirm
    if field.type in _EXPLICIT_TYPES:
        return EXPLICIT
    if field.type is FieldType.TEXT and any(mark in field.id for mark in _ACCOUNT_MARKS):
        return EXPLICIT
    return IMPLICIT


def _group_key(field: FieldDef) -> str:
    return f"s:{field.section}" if field.section else f"p:{field.page}"


def parts(pack: FormPack, required: Sequence[str]) -> list[list[str]]:
    """The required boxes cut into read-back parts, in the order they were asked.

    Boxes that follow each other and share a section (or, with no section, a
    page) stay together. A group longer than ``MAX_PART`` is cut again.
    """
    out: list[list[str]] = []
    last_key: str | None = None
    for field_id in required:
        field = pack.fieldmap.get(field_id)
        if field is None:
            continue
        key = _group_key(field)
        if out and key == last_key and len(out[-1]) < MAX_PART:
            out[-1].append(field_id)
        else:
            out.append([field_id])
        last_key = key
    return out


def open_part(all_parts: Sequence[Sequence[str]], accepted: Iterable[str]) -> tuple[int, list[str]] | None:
    """The first part with a box the customer has not accepted yet, and its number (from 0)."""
    done = set(accepted)
    for index, part in enumerate(all_parts):
        if any(field_id not in done for field_id in part):
            return index, list(part)
    return None
