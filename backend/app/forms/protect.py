"""Password protection for a PDF that leaves the device.

A filled form holds an Aadhaar number and an address. Downloaded at the desk
it stays with the helper and the customer. Sent by WhatsApp or email it sits
in a chat history or an inbox, so it is encrypted (AES-256) first.

The password is something the customer already knows and nobody has to send:
their date of birth as DDMMYYYY, or else the last six digits of the mobile
number the file is sent to. The message says which rule applies. It never
carries the password itself.
"""

from __future__ import annotations

import datetime as dt
import io
import re
import secrets
from collections.abc import Mapping

from app.forms.models import FieldType, FieldValue
from app.forms.pack import FormPack

RULE_DOB = "dob"  # The password is the date of birth, DDMMYYYY.
RULE_MOBILE = "mobile6"  # The password is the last six digits of the mobile number.

# Boxes that hold the applicant's own date of birth, in the order we trust them.
# A slip's transaction "date" is not a birthday and must never be a password:
# anyone can guess today's date.
_DOB_IDS = ("dob", "applicant_dob", "date_of_birth")


def _birth_date(pack: FormPack, values: Mapping[str, FieldValue]) -> dt.date | None:
    candidates = [i for i in _DOB_IDS if pack.fieldmap.get(i) is not None]
    candidates += [
        f.id
        for f in pack.fieldmap.fields
        if f.type is FieldType.DATE
        and f.id not in candidates
        and re.search(r"(^|_)(dob|birth)", f.id)
        and not re.search(r"guardian|nominee|father|mother|spouse", f.id)
    ]
    for field_id in candidates:
        raw = values.get(field_id)
        if not raw:
            continue
        try:
            return dt.date.fromisoformat(str(raw))
        except ValueError:
            continue
    return None


def delivery_password(
    pack: FormPack, values: Mapping[str, FieldValue], mobile: str | None
) -> tuple[str, str] | None:
    """The password for a file sent off the device, and the rule that explains it.

    ``None`` when there is neither a date of birth nor a mobile number: the
    caller must then refuse to send and offer the download.
    """
    born = _birth_date(pack, values)
    if born is not None:
        return born.strftime("%d%m%Y"), RULE_DOB
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) >= 6:
        return digits[-6:], RULE_MOBILE
    return None


def protect(pdf: bytes, password: str) -> bytes:
    """Return the PDF encrypted with AES-256. It opens only with ``password``.

    The owner password is random and thrown away: nobody, including us, can
    lift the restrictions later.
    """
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    writer.encrypt(
        user_password=password,
        owner_password=secrets.token_urlsafe(24),
        algorithm="AES-256",
    )
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
