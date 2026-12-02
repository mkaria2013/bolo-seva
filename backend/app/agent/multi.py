"""Two answers in one sentence.

People say an address with its PIN code, or a name and then the mobile
number. Asking for the PIN code right after hearing it wastes a turn and
makes the agent look deaf.

This module finds, in one answer, a value that plainly belongs to one of the
**next two** boxes, and hands the rest of the words back for the box that was
asked. It is deliberately narrow:

* only values with an unmistakable shape: a mobile number, a PIN code, a PAN,
  an IFSC code. A name, a date or a line of address is never guessed at;
* only when that shape occurs exactly once in the answer;
* only for the next two boxes of the plan, never further ahead;
* the caller keeps the split only if the remaining words are still a good
  answer for the box that was asked.

A value found this way is not trusted more than a spoken one: it goes through
the same validators and the same confirmation as any answer.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.forms.models import FieldDef, FieldType
from app.language.digits import to_ascii_digits
from app.language.normalize import tokens

# How far ahead a value may belong. The plan's order decides what "ahead" is.
LOOK_AHEAD = 2

# A standalone run: never a part of a longer number.
_SHAPES: dict[FieldType, re.Pattern[str]] = {
    FieldType.MOBILE_IN: re.compile(r"(?<![\dA-Za-z])(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?![\dA-Za-z])"),
    FieldType.PINCODE: re.compile(r"(?<![\dA-Za-z])[1-9]\d{2}[\s-]?\d{3}(?![\dA-Za-z])"),
    FieldType.PAN: re.compile(r"(?<![\dA-Za-z])[A-Za-z]{5}\d{4}[A-Za-z](?![\dA-Za-z])"),
    FieldType.IFSC: re.compile(r"(?<![\dA-Za-z])[A-Za-z]{4}0[A-Za-z0-9]{6}(?![\dA-Za-z])"),
}

# Boxes whose own answer is digits of no fixed shape: a number found in such
# an answer may be a part of it, so nothing is taken out of it.
_NEVER_SPLIT = {FieldType.AADHAAR, FieldType.INR_AMOUNT, FieldType.BOOL, FieldType.ENUM}

# Words that only introduce the value ("PIN code 388001", "મોબાઇલ નંબર ...").
_INTRO = {
    "pin", "pincode", "code", "mobile", "phone", "number", "no", "is", "and", "my", "pan", "ifsc",
    "પિન", "પીન", "કોડ", "મોબાઇલ", "ફોન", "નંબર", "છે", "અને", "મારો", "પાન",
    "पिन", "कोड", "मोबाइल", "फोन", "फ़ोन", "नंबर", "है", "और", "मेरा", "पैन",
    "मोबाईल", "क्रमांक", "आहे", "आणि", "माझा", "माझे", "पॅन",  # Marathi
}


def _label_words(field: FieldDef) -> set[str]:
    words: set[str] = set()
    for label in (field.label.en, field.label.gu, field.label.hi, field.label.mr):
        if label:
            words.update(tokens(label))
    return words


def _strip_intro(before: str, field: FieldDef) -> str:
    """Drop the words that only announce the value, at the end of ``before``."""
    intro = _INTRO | _label_words(field)
    parts = before.rstrip(" ,;:-–.").split()
    while parts and (tokens(parts[-1]) or [""])[0] in intro:
        parts.pop()
    return " ".join(parts)


def split_extra(
    text: str, current: FieldDef, upcoming: Sequence[FieldDef]
) -> tuple[str, list[tuple[str, str]]]:
    """Take out of ``text`` the values that belong to the next boxes.

    Returns the words left for ``current`` and ``(field_id, words)`` for each
    value found. With nothing found the text comes back unchanged.
    """
    if current.type in _NEVER_SPLIT or current.type is None:
        return text, []
    rest = to_ascii_digits(text)  # One character for one: positions stay the same.
    found: list[tuple[str, str]] = []
    taken: set[FieldType] = set()
    for field in list(upcoming)[:LOOK_AHEAD]:
        shape = _SHAPES.get(field.type) if field.type is not None else None
        if shape is None or field.type is current.type or field.type in taken:
            continue
        matches = list(shape.finditer(rest))
        if len(matches) != 1:
            continue  # None, or two candidates: do not guess which one is meant.
        match = matches[0]
        before = _strip_intro(rest[: match.start()], field)
        after = rest[match.end():].lstrip(" ,;:-–.")
        remaining = f"{before} {after}".strip(" ,;:-–")
        if not remaining:
            continue  # The whole answer is that value: it is an answer to the box asked, or an error.
        found.append((field.id, match.group()))
        taken.add(field.type)
        rest = remaining
    return (rest if found else text), found
