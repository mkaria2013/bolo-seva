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
    "auto_mapped",
    "left_blank",
    "no_values",
    "render_issue",
    "cross_field",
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


# The one sentence for a form nobody curated. The cover sheet prints the same words.
AUTO_MAPPED_NOTE = "Auto-mapped form — check every box before you submit."


def _check_auto_mapped(report: Report, pack: FormPack) -> None:
    """An uploaded form is a warning, never a blocker.

    The scanner placed every box and no human compared the map with the
    paper. The user may still print it; they must know to read it first.
    """
    if pack.auto_mapped:
        report.add("auto_mapped", "warning", AUTO_MAPPED_NOTE)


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
    service_id: str | None = None,
    today: dt.date | None = None,
    left_blank: Sequence[str] = (),
) -> Report:
    """Check everything. The caller renders only when ``report.ok`` is True.

    ``service_id`` is the service the plan settled on; the check that a
    minor's account has a minor's date of birth needs it. ``left_blank`` are
    boxes the customer had no value for and chose to leave empty: the form
    still prints, and the sheet tells them to write those by hand.
    Never log ``values``. It holds the full Aadhaar and PAN.
    """
    report = Report()
    _check_confirmed(report, confirmed)
    _check_auto_mapped(report, pack)
    names = [f.label.en for i in left_blank if (f := pack.fieldmap.get(i)) is not None]
    if names:
        report.add(
            "left_blank",
            "warning",
            f"You left {len(names)} box(es) empty: {', '.join(names)}. Write them by hand at the bank.",
        )

    if not values:
        report.add("no_values", "blocker", "The form has no values yet.")
        return report

    _check_required(report, pack, values, required_ids)
    _check_signatures(report, pack, values)
    _check_verified(report, pack, required_ids)

    # Answers that do not agree with each other (app.forms.crosscheck).
    from app.forms import crosscheck

    for finding in crosscheck.run(pack, values, service_id=service_id, today=today):
        report.add("cross_field", finding.severity, finding.message, finding.field_ids[0])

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


# ---------------------------------------------------------------------------
# The bank-ready checklist
# ---------------------------------------------------------------------------
#
# The findings above say what is wrong. The checklist also says what is right:
# a person holding the print cannot see that the checksum ran or that every
# value was measured against its box. Each line is one of those facts.

CheckStatus = Literal["pass", "fail", "warn", "todo"]

# English text of each line, for the cover sheet and as the API's fallback.
# The interface has its own words in three languages, keyed by the id.
CHECK_LABELS: dict[str, str] = {
    "required_filled": "All {n} required boxes are filled",
    "numbers_valid": "{n} number(s) pass their checks (checksum and format)",
    "values_fit": "Every value fits its box on the form",
    "answers_agree": "The answers agree with each other (PIN and state, IFSC and bank, dates)",
    "signature_blank": "{n} signature / photo box(es) left empty for you",
    "customer_confirmed": "Read back and confirmed by the customer",
    "left_blank": "{n} box(es) left empty by the customer: write them by hand at the bank",
    "map_verified": "Box positions checked against a branch copy",
    "auto_mapped": "Boxes found by the scanner, not reviewed by a person",
}

# The same lines when they did not pass. A line without an entry keeps its text.
CHECK_NOT_PASSED: dict[str, str] = {
    "required_filled": "Some of the {n} required boxes are still empty",
    "numbers_valid": "A number does not pass its check",
    "values_fit": "A value does not fit its box on the form",
    "answers_agree": "Two answers do not agree with each other: check them on the print",
    "signature_blank": "A signature / photo box is not empty",
    "customer_confirmed": "Not yet confirmed by the customer",
    "map_verified": "Box positions are not yet checked against a branch copy: read the print",
}

_NUMBER_CHECKS = {
    FieldType.AADHAAR: "validate_aadhaar",
    FieldType.PAN: "validate_pan",
    FieldType.IFSC: "validate_ifsc",
    FieldType.MOBILE_IN: "validate_mobile",
    FieldType.PINCODE: "validate_pincode",
}


@dataclass(frozen=True)
class Check:
    id: str
    status: CheckStatus
    count: int | None = None

    @property
    def label(self) -> str:
        # A line that did not pass must not read like one that did.
        text = CHECK_NOT_PASSED.get(self.id) if self.status in ("warn", "fail", "todo") else None
        return (text or CHECK_LABELS[self.id]).format(n=self.count if self.count is not None else "")

    def as_detail(self) -> dict[str, str | int | None]:
        return {"id": self.id, "status": self.status, "count": self.count, "label": self.label}


def _numbers(pack: FormPack, values: Mapping[str, FieldValue]) -> tuple[int, int]:
    """How many identity and contact numbers the form holds, and how many fail their check.

    The same validators the conversation used. Running them again here means
    the line on the checklist is a fact about this print, not a memory.
    """
    from app import validators

    total = bad = 0
    for fld in pack.fieldmap.fields:
        name = _NUMBER_CHECKS.get(fld.type) if fld.type is not None else None
        raw = values.get(fld.id)
        if name is None or raw in (None, ""):
            continue
        total += 1
        if not getattr(validators, name)(str(raw)).ok:
            bad += 1
    return total, bad


def checklist(
    report: Report,
    pack: FormPack,
    values: Mapping[str, FieldValue],
    required_ids: Sequence[str],
    *,
    confirmed: bool,
) -> list[Check]:
    """The visible checklist for a report from ``run``. Never log ``values``."""
    codes = {f.code for f in report.blockers}
    required = [i for i in required_ids if (f := pack.fieldmap.get(i)) is not None and not f.render.leave_blank]
    checks = [
        Check(
            "required_filled",
            "fail" if codes & {"missing_required", "no_values"} else "pass",
            len(required),
        )
    ]
    total, bad = _numbers(pack, values)
    if total:
        checks.append(Check("numbers_valid", "fail" if bad else "pass", total))
    checks.append(
        Check("values_fit", "fail" if codes & {"overflow", "bad_value", "unknown_option", "render_issue"} else "pass")
    )
    cross = [f for f in report.findings if f.code == "cross_field"]
    if any(f.severity == "blocker" for f in cross):
        checks.append(Check("answers_agree", "fail"))
    else:
        checks.append(Check("answers_agree", "warn" if cross else "pass"))
    blanks = sum(1 for f in pack.fieldmap.fields if f.render.leave_blank)
    if blanks:
        checks.append(Check("signature_blank", "fail" if "signature_marked" in codes else "pass", blanks))
    checks.append(Check("customer_confirmed", "pass" if confirmed else "todo"))
    if any(f.code == "left_blank" for f in report.warnings):
        message = next(f.message for f in report.warnings if f.code == "left_blank")
        checks.append(Check("left_blank", "warn", int(message.split()[2])))
    if pack.auto_mapped:
        checks.append(Check("auto_mapped", "warn"))
    else:
        unverified = any(f.code == "unverified_field_map" for f in report.warnings)
        checks.append(Check("map_verified", "warn" if unverified else "pass"))
    return checks


def merge_render_issues(report: Report, issues: Sequence[filler.FillIssue]) -> Report:
    """Fold the filler's own issues into the report, after a draw."""
    for issue in issues:
        severity: Severity = "warning" if issue.kind == "anchor_unsupported" else "blocker"
        report.add("render_issue", severity, f"{issue.kind}: {issue.detail}", issue.field_id)
    return report


def today() -> dt.date:
    """One place for the date, so a test can replace it."""
    return india_today()
