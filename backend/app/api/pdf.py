"""POST /api/sessions/{id}/render — the filled PDF. Tasks A3.5 and A4.5.

The order of work is fixed, and each step can stop the download:

1. The session must exist.
2. The user must have confirmed the form. Rule 3 of PLAN.md section 2.
3. Preflight must pass. A form that a clerk will reject never leaves here.
4. The filler draws the values on the bank's own PDF.
5. The cover sheet goes in front, as page 1.

The response is one file: the cover sheet, then the filled form. Task A4.5
joins several forms of one session into that same file.

Privacy: the values hold the full Aadhaar and PAN, because the bank's form
needs them. This module never writes a value to a log.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import io
import logging

from fastapi import APIRouter, HTTPException, Request, Response

from app.agent import planner
from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.forms import cover, filler, preflight
from app.forms.models import ErrorResponse, Language
from app.forms.pack import FormPack, PackRegistry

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


def _blocked(report: preflight.Report) -> HTTPException:
    """A 409 that names every reason, so the interface can show them."""
    first = report.blockers[0]
    return HTTPException(
        status_code=409,
        detail=first.message,
        headers=None,
    )


def _merge(parts: list[bytes]) -> bytes:
    """Join several PDFs into one file, in order. Task A4.5."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for blob in parts:
        for page in PdfReader(io.BytesIO(blob)).pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _product_lines(bank_code: str, service_id: str, language: Language) -> list[str]:
    """The spoken product facts for the cover sheet. Best effort.

    A missing product pack is normal. The cover sheet then omits the section.
    We never invent a figure here.
    """
    try:
        from app.products import facts
    except ImportError:
        return []
    # Facts belong to one bank. A Bank of Baroda form never gets SBI's figures,
    # even for a service with the same id ("savings_regular").
    prefix = f"{bank_code.lower()}_"
    product_id = service_id if service_id.startswith(prefix) else prefix + service_id
    try:
        pack_of = facts.default_registry().get(product_id)
        if pack_of is None or pack_of.bank_code.upper() != bank_code.upper():
            return []
        entries = facts.headline_facts(product_id, language)
    except Exception:  # a missing pack or an unknown id is not an error here
        return []
    lines: list[str] = []
    for entry in entries:
        # A fact we do not have says so out loud in the conversation, which is
        # right. On paper it is noise, so the section only carries what we know.
        if not getattr(entry, "known", True):
            continue
        say = getattr(entry, "say", None)
        if not say:
            continue
        for extra in ("hedge", "caution"):
            note = getattr(entry, extra, None)
            if note:
                say = f"{say} ({note})"
        lines.append(say)
    return lines


def _filename(pack: FormPack, day: dt.date) -> str:
    stem = pack.form_id.replace("/", "_")
    return f"bolo-seva-{stem}-{day:%Y%m%d}.pdf"


@router.post(
    "/{session_id}/render",
    responses=RESPONSES,
    response_class=Response,
    summary="Render the filled PDF for this session",
)
def render(session_id: str, request: Request) -> Response:
    engine = _engine(request)
    try:
        state = engine.get(session_id)
    except SessionNotFound:
        raise HTTPException(status_code=404, detail=f"No session {session_id!r}.") from None

    if not state.confirmed:
        raise HTTPException(
            status_code=409,
            detail="The user has not confirmed the form. Read it back and ask for a yes.",
        )
    if not state.form_id or not state.service_id:
        raise HTTPException(
            status_code=409, detail="This session has no form and no service yet."
        )

    pack = _registry(request).get(state.form_id)
    if pack is None:
        raise HTTPException(status_code=404, detail=f"No form pack {state.form_id!r}.")

    values = engine.session_values(session_id)
    plan = planner.plan(pack, state.service_id, values)
    language = state.language
    # A long value continues on its wrap_to lines (the address on three lines, like the paper form).
    values = filler.apply_wrap(pack, filler.apply_derived(pack, values), language)

    report = preflight.run(
        pack,
        values,
        required_ids=plan.required,
        confirmed=True,
        language=language,
    )
    if not report.ok:
        log.info(
            "Render refused for %s: %d blocker(s).", pack.form_id, len(report.blockers)
        )
        raise _blocked(report)

    # The bundled copy is the reviewed one. A live copy is used only when its
    # hash matches, which app.forms.source checks.
    pdf_bytes: bytes | None = None
    origin = "bundled"
    try:
        from app.forms.source import resolve_pdf

        resolved = resolve_pdf(pack, request.app.state.settings)
        origin = resolved.origin
        if resolved.origin == "live":
            pdf_bytes = resolved.path.read_bytes()
        if resolved.note:
            report.add("render_issue", "warning", resolved.note)
    except Exception as exc:  # a live fetch must never break the download
        log.info("Live form source unavailable: %s", type(exc).__name__)

    result = filler.fill(pack, values, language=language, pdf_bytes=pdf_bytes)
    preflight.merge_render_issues(report, result.issues)
    if not report.ok:
        log.info("Render produced %d blocker(s) after the draw.", len(report.blockers))
        raise _blocked(report)

    service = pack.services.get(state.service_id)
    service_label = service.label.en if service else state.service_id
    data = cover.collect(
        pack,
        values,
        language=language,
        service_label=service_label,
        filled_ids=result.filled,
        report=report,
        product_facts=_product_lines(pack.source.bank.code, state.service_id, language),
        form_origin=origin,
    )
    day = india_today()
    merged = _merge([cover.build(data, today=day), result.pdf])

    log.info(
        "Rendered %s for session %s: %d page(s), %d field(s).",
        pack.form_id,
        session_id[:8],
        len(result.filled),
        len(result.filled),
    )
    return Response(
        content=merged,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{_filename(pack, day)}"',
            "Cache-Control": "no-store",
            "X-Bolo-Seva-Warnings": str(len(report.warnings)),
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
    plan = planner.plan(pack, state.service_id, values)
    values = filler.apply_wrap(pack, filler.apply_derived(pack, values), state.language)
    report = preflight.run(
        pack,
        values,
        required_ids=plan.required,
        confirmed=state.confirmed,
        language=state.language,
    )
    return {
        "ok": report.ok,
        "findings": [f.as_detail() for f in report.findings],
        "required": len(plan.required),
        "filled": sum(1 for fid in plan.required if values.get(fid) not in (None, "")),
    }
