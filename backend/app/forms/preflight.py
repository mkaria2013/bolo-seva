"""The checks that run before the download unlocks. Tasks A3.1 and A3.2.

docs/design-rules.md asks one question: will a bank accept this printed form?
We cannot promise that. We can refuse to hand over a form that a clerk will
certainly reject. That is what this module does.

A blocker stops the render. A warning goes on the cover sheet and the user
decides. We never silently print a form that we know is wrong.
"""

from __future__ import annotations

import datetime as dt

from app.clock import today as india_today
import logging
from dataclasses import dataclass, field as dataclass_field
from typing import Literal, Mapping, Sequence

from app.forms import filler, fonts
from app.forms.models import (
    CheckboxGroupPlacement,
    CombPlacement,
    FieldDef,
    FieldType,
    FieldValue,
    Language,
    LinePlacement,
)
from app.forms.pack import FormPack

log = logging.getLogger("app.forms.preflight")

Severity = Literal["blocker", "warning"]

CheckCode = Literal[
    "not_confirmed",
    "missing_required",
    "overflow",
    "bad_value",
    "unknown_option",
    "signature_marked",
    "unverified_field_map",
    "no_values",
    "render_issue",
]


@dataclass(frozen=True)
class Finding:
    code: CheckCode
    severity: Severity
    message: str
    field_id: str | None = None

    def as_detail(self) -> dict[str, str | None]:
        """The shape that goes in the API error body."""
        return {
            "code": self.code,
            "severity": self.severity,
            "field_id": self.field_id,
            "message": self.message,
        }


@dataclass
class Report:
    findings: list[Finding] = dataclass_field(default_factory=list)

    @property
    def blockers(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "blocker"]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "warning"]

    @property
    def ok(self) -> bool:
        """True when nothing blocks the render."""
        return not self.blockers

    def add(
        self,
        code: CheckCode,
        severity: Severity,
        message: str,
        field_id: str | None = None,
    ) -> None:
        self.findings.append(Finding(code, severity, message, field_id))


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------


def _check_confirmed(report: Report, confirmed: bool) -> None:
    """Rule 3 of docs/design-rules.md Nothing prints without an explicit yes."""
    if not confirmed:
        report.add(
            "not_confirmed",
            "blocker",
            "The user has not confirmed the form. Read it back and ask for a yes.",
        )


def _check_required(
    report: Report,
    pack: FormPack,
    values: Mapping[str, FieldValue],
    required_ids: Sequence[str],
) -> None:
    """Every field the service needs has a value, or the render stops."""
    for field_id in required_ids:
        fld = pack.fieldmap.get(field_id)
        if fld is None:
            report.add(
                "missing_required",
                "warning",
                f"The service asks for {field_id!r}, and the field map has no such field.",
                field_id,
            )
            continue
        if fld.render.leave_blank:
            continue
        raw = values.get(field_id)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            label = fld.label.en
            report.add(
                "missing_required",
                "blocker",
                f"{label} is empty. The bank needs it.",
                field_id,
            )


def _check_value(
    report: Report,
    fld: FieldDef,
    raw: FieldValue,
    language: Language,
) -> str | None:
    """Format one value. Report a bad value. Return the text to measure."""
    text, issue = filler.format_value(fld, raw, language)
    if issue is not None:
        severity: Severity = "blocker"
        code: CheckCode = "unknown_option" if issue.kind == "unknown_option" else "bad_value"
        report.add(code, severity, f"{fld.label.en}: {issue.detail}", fld.id)
        return None
    return text


def _check_fit(report: Report, fld: FieldDef, text: str) -> None:
    """. Measure with the real font. A box that overflows is a reject."""
    placement = fld.placement
    if not fonts.can_draw(text):
        # The same test the filler makes: say it now, not at the download.
        report.add(
            "bad_value",
            "blocker",
            f"{fld.label.en} has letters this form's font cannot print. Ask for it in English letters.",
            fld.id,
        )
        return
    room = filler.capacity(fld)
    # The values here are already shared across continuation lines (filler.apply_wrap).
    # A value that still does not fit its box did not fit the lines together either:
    # it would print off the page, so it is always a blocker.
    more = " even across its continuation lines" if fld.render.wrap_to else ""
    if room is not None and len(text) > room:
        report.add(
            "overflow",
            "blocker",
            f"{fld.label.en} needs {len(text)} characters and the box holds {room}{more}. "
            f"Ask for a shorter form of it.",
            fld.id,
        )
        return
    if isinstance(placement, LinePlacement):
        width = filler.text_width(text, fld)
        if width > placement.width:
            report.add(
                "overflow",
                "blocker",
                f"{fld.label.en} is {width:.0f} points wide and the box is "
                f"{placement.width:.0f} points{more}. Ask for a shorter form of it.",
                fld.id,
            )


def _check_signatures(
    report: Report, pack: FormPack, values: Mapping[str, FieldValue]
) -> None:
    """. A signature box stays empty. The citizen signs the print."""
    for fld in pack.fieldmap.fields:
        if not fld.render.leave_blank:
            continue
        raw = values.get(fld.id)
        if raw is not None and raw != "":
            report.add(
                "signature_marked",
                "blocker",
                f"{fld.label.en} must stay empty. The user signs the printed form.",
                fld.id,
            )


def _check_verified(report: Report, pack: FormPack, required_ids: Sequence[str]) -> None:
    """An unchecked field map is a warning, never a blocker.

    docs/design-rules.md rule 7 of section 2: a field from a public guide is marked
    ``verified: false`` and shown with a badge. The user must know.
    """
    unverified = [
        fld.id
        for fld in pack.fieldmap.fields
        if not fld.verified and fld.id in set(required_ids)
    ]
    if unverified:
        report.add(
            "unverified_field_map",
            "warning",
            f"{len(unverified)} field position(s) are not checked against a branch copy. "
            f"Check the printed form before you sign it.",
        )


# ---------------------------------------------------------------------------
# The public entry point
# ---------------------------------------------------------------------------


def run(
    pack: FormPack,
    values: Mapping[str, FieldValue],
    *,
    required_ids: Sequence[str] = (),
    confirmed: bool,
    language: Language = Language.EN,
) -> Report:
    """Check everything. The caller renders only when ``report.ok`` is True.

    Never log ``values``. It holds the full Aadhaar and PAN.
    """
    report = Report()
    _check_confirmed(report, confirmed)

    if not values:
        report.add("no_values", "blocker", "The form has no values yet.")
        return report

    _check_required(report, pack, values, required_ids)
    _check_signatures(report, pack, values)
    _check_verified(report, pack, required_ids)

    for fld in pack.fieldmap.fields:
        raw = values.get(fld.id)
        if raw is None or raw == "" or fld.render.leave_blank:
            continue
        if isinstance(fld.placement, CheckboxGroupPlacement):
            if str(raw) not in fld.placement.options:
                report.add(
                    "unknown_option",
                    "blocker",
                    f"{fld.label.en}: {raw!r} has no tick box on the form.",
                    fld.id,
                )
            continue
        text = _check_value(report, fld, raw, language)
        if text:
            _check_fit(report, fld, text)

    log.info(
        "Preflight for %s: %d blocker(s), %d warning(s).",
        pack.form_id,
        len(report.blockers),
        len(report.warnings),
    )
    return report


def merge_render_issues(report: Report, issues: Sequence[filler.FillIssue]) -> Report:
    """Fold the filler's own issues into the report, after a draw."""
    for issue in issues:
        severity: Severity = "warning" if issue.kind == "anchor_unsupported" else "blocker"
        report.add("render_issue", severity, f"{issue.kind}: {issue.detail}", issue.field_id)
    return report


def today() -> dt.date:
    """One place for the date, so a test can replace it."""
    return india_today()
