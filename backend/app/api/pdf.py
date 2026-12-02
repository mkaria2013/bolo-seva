"""POST /api/sessions/{id}/render — the filled PDF. Tasks A3.5 and A4.5.

The order of work is fixed, and each step can stop the download:

1. The session must exist.
2. The user must have confirmed the form. Rule 3 of docs/design-rules.md
3. Preflight must pass. A form that a clerk will reject never leaves here.
4. The filler draws the values on the bank's own PDF.
5. The cover sheet goes in front, as page 1.

The work itself is in ``app.forms.render``, because WhatsApp and email send
the same file after the same checks. This module is only the HTTP side.

Privacy: the values hold the full Aadhaar and PAN, because the bank's form
needs them. This module never writes a value to a log.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request, Response

from app.agent import planner
from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.forms import filler, preflight
from app.forms.models import ErrorResponse
from app.forms.pack import PackRegistry
from app.forms.render import RenderRefused, build_filled_pdf
from app.forms.render import product_lines as _product_lines  # noqa: F401 - older tests import it here

log = logging.getLogger("app.api.pdf")

router = APIRouter(prefix="/sessions", tags=["pdf"])

RESPONSES = {
    404: {"model": ErrorResponse, "description": "No session or no form pack has this id."},
    409: {"model": ErrorResponse, "description": "The form is not ready to print."},
}


def _engine(request: Request) -> ConversationEngine:
    return request.app.state.engine


def _registry(request: Request) -> PackRegistry:
    return request.app.state.packs


@router.post(
    "/{session_id}/render",
    responses=RESPONSES,
    response_class=Response,
    summary="Render the filled PDF for this session",
)
def render(session_id: str, request: Request) -> Response:
    from app.api.verify import signing_key

    try:
        key = signing_key(request.app)
    except Exception as exc:  # a broken key setting must not cost the user their form
        log.warning("Verify key unavailable: %s", type(exc).__name__)
        key = None
    try:
        pdf = build_filled_pdf(
            _engine(request), _registry(request), request.app.state.settings, session_id, signing_key=key
        )
    except RenderRefused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None
    return Response(
        content=pdf.data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{pdf.filename}"',
            "Cache-Control": "no-store",
            "X-Bolo-Seva-Warnings": str(pdf.warnings),
        },
    )


@router.get(
    "/{session_id}/render/preflight",
    responses=RESPONSES,
    summary="Check if the form is ready to print, without rendering it",
)
def check(session_id: str, request: Request) -> dict[str, object]:
    """The interface calls this to enable or disable the download button."""
    engine = _engine(request)
    try:
        state = engine.get(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"No session {session_id!r}.") from None

    if not state.form_id or not state.service_id:
        return {"ok": False, "findings": [], "reason": "no form or service yet"}

    pack = _registry(request).get(state.form_id)
    if pack is None:
        raise HTTPException(status_code=404, detail=f"No form pack {state.form_id!r}.")

    values = engine.session_values(session_id)
    plan = engine.session_plan(session_id) or planner.plan(pack, state.service_id, values)
    values = filler.apply_wrap(pack, filler.apply_derived(pack, values), state.language)
    report = preflight.run(
        pack,
        values,
        required_ids=plan.required,
        confirmed=state.confirmed,
        language=state.language,
        service_id=plan.service_id,
        left_blank=state.blank_by_choice,
    )
    checks = preflight.checklist(report, pack, values, plan.required, confirmed=state.confirmed)
    return {
        "ok": report.ok,
        "findings": [f.as_detail() for f in report.findings],
        # The bank-ready checklist: what was checked, line by line, for the screen.
        "checks": [c.as_detail() for c in checks],
        "passed": sum(1 for c in checks if c.status == "pass"),
        "required": len(plan.required),
        "filled": sum(1 for fid in plan.required if values.get(fid) not in (None, "")),
    }
