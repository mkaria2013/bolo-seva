"""What kind of answer the agent waits for: a hint for the microphone (V-2).

A mobile number is said quickly and ends sharply; an address has pauses in it.
The client uses this hint to decide how long a silence ends the answer. It is a
hint only: nothing in the conversation depends on it.
"""

from __future__ import annotations

from app.forms.models import FieldType

DIGITS = "digits"
NAME = "name"
ADDRESS = "address"
YES_NO = "yes_no"
FREE = "free"

EXPECT_KINDS = (DIGITS, NAME, ADDRESS, YES_NO, FREE)

_DIGIT_TYPES = {FieldType.MOBILE_IN, FieldType.AADHAAR, FieldType.PINCODE, FieldType.INR_AMOUNT}
# Words in a box id that mark an address line ("address_line_1", "perm_line_2").
_ADDRESS_WORDS = {"address", "addr", "line", "street", "locality", "landmark", "village", "area"}


def expect_kind(field_type: FieldType | None, field_id: str | None, needs_confirm: bool) -> str:
    """``digits | name | address | yes_no | free`` for the question now open."""
    if needs_confirm or field_type is FieldType.BOOL:
        return YES_NO
    if field_type in _DIGIT_TYPES:
        return DIGITS
    if field_type is FieldType.NAME:
        return NAME
    if field_type is FieldType.TEXT and _ADDRESS_WORDS & set((field_id or "").lower().split("_")):
        return ADDRESS
    # A date, a choice, a PAN or an IFSC said letter by letter: no special timing.
    return FREE
