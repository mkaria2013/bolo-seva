"""Build a form pack in memory from a scanner proposal.

``ingest.propose`` says where the boxes of an unknown PDF are. This module
turns that into the same ``FormPack`` the conversation engine and the filler
already use, so an uploaded form runs through exactly the code a reviewed
pack runs through.

Nothing here writes to the disk. A citizen's upload must never land in the
shared ``form_packs`` directory, and it lives only as long as its session.

Every field is ``"verified": false`` and the pack is ``auto_mapped``: no human
has compared this map with the paper.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import logging
import re
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.forms.ingest import ProposedField, Proposal
from app.forms.models import (
    TODAY_TOKEN,
    FieldDef,
    FieldMap,
    FieldType,
    FormSource,
    LocalizedText,
    PageSize,
    ServiceDef,
)
from app.forms.pack import FormPack

log = logging.getLogger(__name__)

# The one service of an uploaded form: "fill this form".
UPLOAD_SERVICE_ID = "fill"
# An upload's form id starts with this, so it can never collide with a reviewed pack.
UPLOAD_PREFIX = "up_"
# FormSource wants a four-letter bank code. An upload has no bank we can vouch for.
UPLOAD_BANK_CODE = "USER"

DEFAULT_SIZE = 10.0
MIN_SIZE = 6.0


class PackBuildError(Exception):
    """The proposal cannot become a pack, for example it has no box to fill."""


def _font_size(height: float) -> float:
    """A size that sits inside a box of this height."""
    return round(min(DEFAULT_SIZE, max(MIN_SIZE, height * 0.7)), 1)


def _acroform_box(f: ProposedField) -> dict[str, Any] | None:
    """Turn an AcroForm widget rectangle into a placement the filler can draw.

    The filler stamps an overlay; it does not write AcroForm values. The
    widget rectangle is exact, so an absolute box loses nothing.
    """
    if not f.rect or len(f.rect) != 4:
        return None
    x0, x1 = sorted((f.rect[0], f.rect[2]))
    y0, y1 = sorted((f.rect[1], f.rect[3]))
    width, height = x1 - x0, y1 - y0
    if width < 1.0 or height < 1.0 or x0 < 0 or y0 < 0:
        return None
    if f.comb and f.max_chars:
        return {
            "type": "comb",
            "x": round(x0, 2),
            "y": round(y0, 2),
            "cells": f.max_chars,
            "cell_width": round(width / f.max_chars, 3),
            "height": round(height, 2),
        }
    return {
        "type": "line",
        "x": round(x0, 2),
        "y": round(y0, 2),
        "width": round(width, 2),
        "height": round(height, 2),
    }


def _blank_field(f: ProposedField) -> dict[str, Any]:
    """A signature, thumb or photo area. It is in the map so the filler leaves it empty."""
    placement = f.placement
    if placement.get("type") == "acroform":
        box = _acroform_box(f) or {}
        placement = {
            "type": "region",
            "x": box.get("x", 0.0),
            "y": box.get("y", 0.0),
            "w": box.get("width", 1.0),
            "h": box.get("height", 1.0),
        }
    return {
        "id": f"blank_{f.id}"[:60],
        "page": f.page,
        "label": {"en": f.label},
        "placement": placement,
        "render": {"leave_blank": True, "reason": "signature_required_in_person"},
        "verified": False,
    }


def _value_field(f: ProposedField) -> dict[str, Any] | None:
    """A box the agent asks for. ``None`` when the placement cannot be drawn."""
    placement = dict(f.placement)
    if placement.get("type") == "acroform":
        box = _acroform_box(f)
        if box is None:
            return None
        placement = box
    kind = placement.get("type")
    if kind not in ("comb", "line"):
        return None
    render = dict(f.render) or {"font": "mono", "size": DEFAULT_SIZE}
    if kind == "line":
        render["size"] = _font_size(float(placement.get("height", 14.0)))
    out: dict[str, Any] = {
        "id": f.id,
        "page": f.page,
        "type": f.type_guess or "text",
        "label": {"en": f.label},
        "placement": placement,
        "render": render,
        "verified": False,
    }
    if out["type"] == "enum":
        if not f.options:
            out["type"] = "text"
        else:
            out["options"] = f.options
    if f.max_chars:
        cells = placement.get("cells")
        out["max_chars"] = min(f.max_chars, cells) if cells else f.max_chars
    return out


def fieldmap_from_proposal(proposal: Proposal) -> tuple[FieldMap, list[str]]:
    """Build the field map. Return it with the ids of the boxes that were dropped.

    A box is dropped, never guessed at, when its placement does not pass the
    same contract a reviewed pack passes. One bad box must not lose the form.
    """
    fields: list[FieldDef] = []
    dropped: list[str] = []
    seen: set[str] = set()
    for f in proposal.fields:
        if f.skip_reason == "signature":
            raw: dict[str, Any] | None = _blank_field(f)
        elif f.ask:
            raw = _value_field(f)
        else:
            continue  # Not asked and not printed: office use, unsure, read-only...
        if raw is None or raw["id"] in seen:
            dropped.append(f.id)
            continue
        try:
            field = FieldDef.model_validate(raw)
        except ValidationError:
            dropped.append(f.id)
            continue
        if field.page > max(proposal.pages, 1):
            dropped.append(f.id)
            continue
        seen.add(field.id)
        fields.append(field)
    if not any(not f.render.leave_blank for f in fields):
        raise PackBuildError("no box to fill was found on this form")
    notes = (
        "Auto-mapped from an uploaded file by app/forms/ingest.py. Nobody has "
        "compared this map with the paper. Every field is unverified."
    )
    return FieldMap(strategy_notes=notes, fields=fields), dropped


def _localized(title: str | dict[str, str] | LocalizedText) -> LocalizedText:
    if isinstance(title, LocalizedText):
        return title
    return LocalizedText(en=title) if isinstance(title, str) else LocalizedText(**title)


def service_from_proposal(
    proposal: Proposal, fieldmap: FieldMap, title: str | dict[str, str] | LocalizedText
) -> ServiceDef:
    """The single "fill this form" service of an upload.

    A box the form marks with a star is required; the rest are offered at the
    end ("anything else to fill?"). Many forms mark nothing at all. Then every
    box is required, because asking nothing would return an empty form.
    """
    labels = {f.id: f.label for f in proposal.fields}
    fillable = [f for f in fieldmap.fields if not f.render.leave_blank]
    # A plain "Date" box is the day the form is filled: written by us, never asked.
    today_ids = [f.id for f in fillable if f.type is FieldType.DATE and is_form_date_label(labels.get(f.id, ""))]
    asked = [f.id for f in fillable if f.id not in today_ids]
    if not asked:  # A form with only a date box: ask it after all, or there is no question.
        asked, today_ids = [f.id for f in fillable], []
    starred = {f.id for f in proposal.fields if f.required_guess}
    required = [i for i in asked if i in starred]
    if not required:
        required = asked
    optional = [i for i in asked if i not in set(required)]
    return ServiceDef(
        label=_localized(title),
        require=required,
        optional=optional,
        force={i: TODAY_TOKEN for i in today_ids},
    )


# Labels that mean "the date today". Anything about birth, expiry or an event is asked.
_FORM_DATE_LABELS = {
    "date", "dated", "date of application", "application date", "date of request", "today's date",
    "તારીખ", "દિનાંક", "दिनांक", "तारीख", "तिथि",
}


def is_form_date_label(label: str) -> bool:
    """True when a box's label is just "Date": the day the form is filled."""
    # A hint in brackets ("(DD/MM/YYYY)") is not part of the name of the box.
    cleaned = " ".join(re.sub(r"\([^()]*\)", " ", label.lower()).split())
    return cleaned.strip(" :.*-") in _FORM_DATE_LABELS


def _page_sizes(pdf_bytes: bytes) -> tuple[PageSize, ...]:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        sizes = tuple(
            PageSize(page=n, width=float(p.mediabox.width), height=float(p.mediabox.height))
            for n, p in enumerate(reader.pages, start=1)
        )
    except Exception as exc:  # pypdf raises many types for a broken file
        raise PackBuildError("the PDF cannot be read") from exc
    if not sizes:
        raise PackBuildError("the PDF has no pages")
    return sizes


def build_pack(
    proposal: Proposal,
    pdf_bytes: bytes,
    *,
    form_id: str,
    title: str | dict[str, str] | LocalizedText = "Uploaded form",
    today: dt.date | None = None,
) -> FormPack:
    """Build an in-memory pack for an uploaded PDF.

    ``form_id`` must start with ``up_``. ``today`` is injectable for tests.
    Raises ``PackBuildError`` when there is nothing to fill.
    """
    if not form_id.startswith(UPLOAD_PREFIX):
        raise PackBuildError(f"an upload's form id starts with {UPLOAD_PREFIX!r}")
    page_sizes = _page_sizes(pdf_bytes)
    proposal = proposal.model_copy(update={"pages": len(page_sizes)})
    fieldmap, dropped = fieldmap_from_proposal(proposal)
    service = service_from_proposal(proposal, fieldmap, title)
    source = FormSource(
        form_id=form_id,
        version="upload",
        bank={"code": UPLOAD_BANK_CODE, "name": {"en": "Uploaded form"}},
        title=_localized(title),
        sha256=hashlib.sha256(pdf_bytes).hexdigest(),
        downloaded_at=today or dt.date.today(),
        pages=len(page_sizes),
        verified=False,
        verification_note=(
            "Auto-mapped from a file the user uploaded. Not a reviewed pack. "
            "Check every box before you submit."
        ),
    )
    # Counts only: a label can carry a person's name on a half-filled form.
    log.info(
        "Upload pack built: %d field(s), %d dropped, %d page(s).",
        len(fieldmap.fields),
        len(dropped),
        len(page_sizes),
    )
    return FormPack(
        path=Path(),  # No directory. read_pdf() serves the bytes.
        source=source,
        fieldmap=fieldmap,
        services={UPLOAD_SERVICE_ID: service},
        rules={},
        page_sizes=page_sizes,
        pdf_bytes=pdf_bytes,
        auto_mapped=True,
    )
