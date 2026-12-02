"""Build the finished PDF for a session: summary sheet, the filled form, the verify page.

One function, used by every way the PDF leaves: the download button, WhatsApp,
email. They must all hand over exactly the same file after exactly the same
checks, so the checks cannot live in an HTTP handler.

``build_filled_pdf`` returns the file or raises ``RenderRefused`` with the
reason. It never logs a value.
"""

from __future__ import annotations

import datetime as dt
import io
import logging
from dataclasses import dataclass, field
from typing import Any

from app.agent import planner
from app.agent.orchestrator import ConversationEngine, SessionNotFound
from app.clock import today as india_today
from app.config import Settings
from app.db.store import PURGE_AFTER_HOURS
from app.forms import cover, filler, fonts, preflight
from app.forms.models import FieldValue, Language
from app.forms.pack import FormPack, PackRegistry

log = logging.getLogger("app.forms.render")


@dataclass(frozen=True)
class RenderedPdf:
    data: bytes
    filename: str
    warnings: int
    form_id: str
    language: Language
    # The values that were printed, for a caller that needs one of them (the
    # date of birth is the password of a file sent off the device). Never log it.
    values: dict[str, FieldValue] = field(default_factory=dict, repr=False)
    pack: FormPack | None = field(default=None, repr=False)


class RenderRefused(Exception):
    """The form may not be made. ``status`` is the HTTP status a web caller answers with."""

    def __init__(self, status: int, message: str, report: preflight.Report | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.report = report


def merge(parts: list[bytes]) -> bytes:
    """Join several PDFs into one file, in order."""
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for blob in parts:
        for page in PdfReader(io.BytesIO(blob)).pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def product_lines(bank_code: str, service_id: str, language: Language) -> list[str]:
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


def filename_for(pack: FormPack, day: dt.date) -> str:
    stem = pack.form_id.replace("/", "_")
    return f"bolo-seva-{stem}-{day:%Y%m%d}.pdf"


def _refuse(report: preflight.Report) -> RenderRefused:
    """A 409 that names the first reason, so the interface can show it."""
    return RenderRefused(409, report.blockers[0].message, report)


def build_filled_pdf(
    engine: ConversationEngine,
    registry: PackRegistry,
    settings: Settings,
    session_id: str,
    *,
    signing_key: Any = None,
) -> RenderedPdf:
    """Check the session and build its PDF. Raises ``RenderRefused``.

    ``signing_key`` signs the Branch Verify page (``app.forms.verify_qr``).
    Without one the page is left out; the form itself is never held back for it.
    """
    try:
        state = engine.get(session_id)
    except SessionNotFound:
        raise RenderRefused(404, f"No session {session_id!r}.") from None

    if not state.confirmed:
        raise RenderRefused(409, "The user has not confirmed the form. Read it back and ask for a yes.")
    if not state.form_id or not state.service_id:
        raise RenderRefused(409, "This session has no form and no service yet.")

    pack = registry.get(state.form_id)
    if pack is None:
        raise RenderRefused(404, f"No form pack {state.form_id!r}.")

    values = engine.session_values(session_id)
    # The plan as the conversation left it: an optional box the customer added is
    # in, and a box they chose to leave empty is out.
    plan = engine.session_plan(session_id) or planner.plan(pack, state.service_id, values)
    language = state.language
    # A long value continues on its wrap_to lines (the address on three lines, like the paper form).
    values = filler.apply_wrap(pack, filler.apply_derived(pack, values), language)

    report = preflight.run(
        pack,
        values,
        required_ids=plan.required,
        confirmed=True,
        language=language,
        service_id=plan.service_id,
        left_blank=state.blank_by_choice,
    )
    if not report.ok:
        log.info("Render refused for %s: %d blocker(s).", pack.form_id, len(report.blockers))
        raise _refuse(report)

    # The bundled copy is the reviewed one. A live copy is used only when its
    # hash matches, which app.forms.source checks.
    pdf_bytes: bytes | None = None
    origin = "bundled"
    try:
        from app.forms.source import resolve_pdf

        resolved = resolve_pdf(pack, settings)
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
        raise _refuse(report)

    service = pack.services.get(state.service_id)
    service_label = service.label.en if service else state.service_id
    data = cover.collect(
        pack,
        values,
        language=language,
        service_label=service_label,
        filled_ids=result.filled,
        report=report,
        product_facts=product_lines(pack.source.bank.code, state.service_id, language),
        form_origin=origin,
    )
    checks = [
        (c.status, c.label)
        for c in preflight.checklist(report, pack, values, plan.required, confirmed=True)
    ]
    # What to carry: in the customer's language when this server can print it, else English.
    final_service = pack.services.get(plan.service_id)
    lang_key = language.value.split("-")[0]
    for doc in final_service.documents if final_service else []:
        own = getattr(doc, lang_key, None)
        data.documents.append(own if own and fonts.can_draw(own) else doc.en)
    consent_at = next((e.at for e in state.audit if e.kind == "consent"), None)
    consent_lines = cover.consent_receipt(session_id, consent_at, len(result.filled), PURGE_AFTER_HOURS)
    day = india_today()
    parts = [cover.build(data, today=day), result.pdf]
    # The Branch Verify page goes last, so the form keeps its page numbers.
    # It is an extra: a failure here must never cost the user their form.
    if signing_key is not None:
        try:
            from app.forms import verify_qr

            printed = {i: values.get(i) for i in result.filled}
            code = verify_qr.make_code(pack, state.service_id, printed, language.value, signing_key)
            parts.append(
                cover.build_verify_page(
                    cover.VerifySheet(
                        url=verify_qr.verify_url(settings.public_base_url, code),
                        human_code=code.human_code,
                        generated=day.strftime("%d %B %Y"),
                        demo_key=signing_key.demo,
                        hashed_fields=len(code.hashed_fields),
                        auto_mapped=pack.auto_mapped,
                        checks=checks,
                        consent_lines=consent_lines,
                    )
                )
            )
        except Exception as exc:
            log.warning("Verify page skipped: %s", type(exc).__name__)

    log.info(
        "Rendered %s for session %s: %d field(s).", pack.form_id, session_id[:8], len(result.filled)
    )
    return RenderedPdf(
        data=merge(parts),
        filename=filename_for(pack, day),
        warnings=len(report.warnings),
        form_id=pack.form_id,
        language=language,
        values=dict(values),
        pack=pack,
    )
