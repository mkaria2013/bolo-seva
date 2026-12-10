"""Make one finished form for the stage, without a conversation.

    python -m app.demo_seed [--out bolo-seva-demo.pdf] [--form bob_aof_individual]

A live demo can lose its microphone, its network or its speech provider. This
command gives the presenter a fallback that is ready before the talk: a
confirmed session in the application's own database and the filled PDF on
disk, with its summary sheet and its Branch Verify page. Print it; the QR on
the last page verifies like any other.

The person in the form is invented. No real name, number or address is used,
and the values still pass every check a real answer must pass.

In Docker, run it inside the backend container so that it writes to the same
database the running application reads:

    docker compose exec backend python -m app.demo_seed --out /tmp/demo.pdf
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from app.forms.models import FieldDef, FieldType, FieldValue

DEFAULT_FORM = "bob_aof_individual"
DEFAULT_SERVICE = "savings_regular"

# An invented customer. The mobile number is in a range that is not issued.
PERSON: dict[str, FieldValue] = {
    "applicant_first_name": "RAMESHBHAI",
    "applicant_last_name": "PATEL",
    "father_first_name": "KANTILAL",
    "father_last_name": "PATEL",
    "full_name": "RAMESHBHAI PATEL",
    "dob": "1991-04-17",
    "gender": "M",
    "marital_status": "married",
    "mobile": "9876543210",
    "address_line_1": "12 SHANTI NIVAS, STATION ROAD",
    "city_state": "ANAND, GUJARAT",
    "address_pincode": "388001",
    "perm_line_1": "12 SHANTI NIVAS, STATION ROAD",
    "perm_city_state": "ANAND, GUJARAT",
    "perm_country": "INDIA",
    "perm_pincode": "388001",
    "comm_line_1": "12 SHANTI NIVAS, STATION ROAD",
    "comm_city_state": "ANAND, GUJARAT",
    "comm_country": "INDIA",
    "comm_pincode": "388001",
    "occupation": "self_employed",
    "annual_income": 240000,
}

# For a box the table above does not name: a safe value of the right type.
_BY_TYPE: dict[FieldType, FieldValue] = {
    FieldType.NAME: "RAMESHBHAI PATEL",
    FieldType.DATE: "1991-04-17",
    FieldType.MOBILE_IN: "9876543210",
    FieldType.PINCODE: "388001",
    FieldType.INR_AMOUNT: 240000,
    FieldType.TEXT: "ANAND",
    FieldType.BOOL: True,
}


class SeedError(Exception):
    """The demo form could not be made. The message says why, in plain words."""


def sample_value(field: FieldDef) -> FieldValue:
    """The invented value for one box, or None when we have no safe value for its type."""
    if field.id in PERSON:
        return PERSON[field.id]
    if field.type is FieldType.ENUM and field.options:
        return next(iter(field.options))
    return _BY_TYPE.get(field.type) if field.type is not None else None


def seed(
    app: Any, form_id: str = DEFAULT_FORM, service_id: str = DEFAULT_SERVICE, language: str | None = None
) -> tuple[str, bytes]:
    """Create a confirmed session on ``app`` and render it. Return the session id and the PDF.

    ``language``: the customer's language ("en-IN"); none means the app's default, Gujarati.

    The session goes through the application's own engine, preflight and
    render path, so the PDF is exactly what a spoken session would produce.
    """
    from fastapi.testclient import TestClient

    from app.agent.planner import plan

    with TestClient(app) as client:
        engine = app.state.engine
        pack = app.state.packs.get(form_id)
        if pack is None:
            raise SeedError(f"There is no form pack {form_id!r}.")
        if service_id not in pack.services:
            raise SeedError(f"{form_id} has no service {service_id!r}; it has {sorted(pack.services)}.")

        from app.forms.models import Language

        state = engine.create_session(
            form_id=form_id, service_id=service_id, language=Language(language) if language else None
        )
        required = plan(pack, service_id, {}).required
        for field_id in required:
            field = pack.fieldmap.get(field_id)
            value = sample_value(field) if field is not None else None
            if value is None:
                raise SeedError(f"No demo value for the box {field_id!r} ({form_id}).")
            state.values[field_id] = value
        # What a finished conversation leaves behind: consent, the read-back, the final yes.
        state.consent = state.explained = state.optional_done = True
        state.product_stage = "done"
        state.read_ok = list(required)
        state.read_back_ok = state.confirmed = True
        engine.store.save(state)

        response = client.post(f"/api/sessions/{state.session_id}/render", json={})
        if response.status_code != 200:
            reason = response.json().get("error", {}).get("message", response.text[:200])
            raise SeedError(f"The form was refused: {reason}")
        if not engine.get(state.session_id).confirmed:
            raise SeedError("The session was not saved as confirmed.")
        return state.session_id, response.content


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make one finished demo form (a fallback for the stage).")
    parser.add_argument("--out", type=Path, default=Path("bolo-seva-demo.pdf"), help="where to write the PDF")
    parser.add_argument("--form", default=DEFAULT_FORM, help="form pack id")
    parser.add_argument("--service", default=DEFAULT_SERVICE, help="service id of that form")
    args = parser.parse_args(argv)

    from app.main import create_app

    try:
        session_id, pdf = seed(create_app(), args.form, args.service)
    except SeedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    args.out.write_bytes(pdf)
    print(f"Wrote {args.out} ({len(pdf)} bytes).")
    print(f"Session {session_id} is confirmed in the application's database.")
    print("Print the PDF. The last page carries the Branch Verify QR.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
