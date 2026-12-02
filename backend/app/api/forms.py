"""GET /api/forms, GET /api/forms/{form_id} and GET /api/forms/{form_id}/pdf."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from app.forms import filler
from app.forms.models import ErrorResponse, FormDetail, FormSummary, ServiceSummary
from app.forms.pack import FormPack, PackRegistry

router = APIRouter(prefix="/forms", tags=["forms"])

NOT_FOUND = {404: {"model": ErrorResponse, "description": "No form pack has this id."}}


def _registry(request: Request) -> PackRegistry:
    return request.app.state.packs


def _origin(request: Request, pack: FormPack) -> str:
    """Say whether this PDF came from the bank just now or from the bundle.

    A live fetch must never break a page load, so any failure reads as
    "bundled", which is what the user then sees.
    """
    try:
        from app.forms.source import resolve_pdf

        return resolve_pdf(pack, request.app.state.settings).origin
    except Exception:
        return "bundled"


def _pack(request: Request, form_id: str) -> FormPack:
    pack = _registry(request).get(form_id)
    if pack is None:
        raise HTTPException(status_code=404, detail=f"No form pack {form_id!r}.")
    return pack


@router.get("", response_model=list[FormSummary])
def list_forms(request: Request) -> list[FormSummary]:
    return [
        FormSummary(
            form_id=p.form_id,
            version=p.source.version,
            bank=p.source.bank,
            title=p.source.title,
            pages=p.source.pages,
            field_count=len(p.fieldmap.fields),
            services=[
                ServiceSummary(id=sid, label=s.label) for sid, s in p.services.items()
            ],
            verified=p.source.verified,
            specimen=p.source.specimen,
        )
        for p in _registry(request).packs.values()
    ]


@router.get("/{form_id}", response_model=FormDetail, responses=NOT_FOUND)
def get_form(request: Request, form_id: str) -> FormDetail:
    p = _pack(request, form_id)
    return FormDetail(
        form_id=p.form_id,
        source=p.source,
        form_source=_origin(request, p),
        pdf_path=f"/api/forms/{p.form_id}/pdf",
        page_sizes=list(p.page_sizes),
        # Anchored boxes come with their absolute x and y, for the preview (same rule as the filled PDF).
        fields=filler.with_absolute_positions(p),
        services=p.services,
        rules=p.rules,
    )


@router.get(
    "/{form_id}/pdf",
    response_class=FileResponse,
    responses={200: {"content": {"application/pdf": {}}}, **NOT_FOUND},
)
def get_form_pdf(request: Request, form_id: str) -> Response:
    """The blank official PDF, byte for byte. The form viewer shows this file.

    For an uploaded form these are the sanitized bytes held in memory; they
    are private to whoever holds the upload id, so they are never cached.
    """
    p = _pack(request, form_id)
    if p.pdf_bytes is not None:
        return Response(
            content=p.pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'inline; filename="{p.form_id}.pdf"',
                "Cache-Control": "no-store",
            },
        )
    return FileResponse(
        p.pdf_path,
        media_type="application/pdf",
        filename=f"{p.form_id}.pdf",
        content_disposition_type="inline",
    )
