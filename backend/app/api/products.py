"""GET /api/products and GET /api/products/{product_id}. Contract section 5.3.

The interface shows these facts on the product card: the interest, the
minimum balance and the debit card fee. Each fact carries the date it was
published and a link to the bank's own page.

A fact we do not have is absent. The agent then says that it does not know it.
Nothing here invents a figure.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.forms.models import ErrorResponse, Language
from app.products import facts

log = logging.getLogger("app.api.products")

router = APIRouter(prefix="/products", tags=["products"])

NOT_FOUND = {
    404: {"model": ErrorResponse, "description": "No product pack has this id."}
}


def _registry(request: Request) -> facts.ProductRegistry:
    registry = getattr(request.app.state, "products", None)
    if registry is None:
        registry = facts.default_registry()
        request.app.state.products = registry
    return registry


@router.get("", summary="List the product packs")
def list_products(request: Request) -> list[dict[str, Any]]:
    registry = _registry(request)
    out: list[dict[str, Any]] = []
    for product_id, pack in sorted(registry.packs.items()):
        out.append(
            {
                "product_id": product_id,
                "bank_code": pack.bank_code,
                "name": pack.name.model_dump(),
                "as_of": str(pack.as_of),
                "staleness": facts.staleness(pack),
                "verified": pack.verified,
            }
        )
    return out


@router.get("/{product_id}", responses=NOT_FOUND, summary="The facts of one product")
def get_product(
    request: Request,
    product_id: str,
    lang: Language = Query(default=Language.EN, description="The spoken language"),
) -> dict[str, Any]:
    registry = _registry(request)
    pack = registry.get(product_id)
    if pack is None:
        raise HTTPException(status_code=404, detail=f"No product pack {product_id!r}.")

    state = facts.staleness(pack)
    return {
        "product_id": product_id,
        "bank_code": pack.bank_code,
        "name": pack.name.model_dump(),
        "as_of": str(pack.as_of),
        # "fresh", "stale" or "expired". The interface shows an amber badge
        # for anything that is not fresh.
        "staleness": state,
        "may_drive_choice": state != "expired",
        "verified": pack.verified,
        "official_pages": [str(u) for u in pack.official_pages],
        "headline": [
            entry.model_dump() if hasattr(entry, "model_dump") else entry
            for entry in facts.headline_facts(product_id, lang, registry)
        ],
        "card_variants": [
            variant.model_dump() if hasattr(variant, "model_dump") else variant
            for variant in facts.card_variants(product_id, registry)
        ],
        "absent": list(pack.absent),
        "alternatives": list(pack.alternatives),
        "disclaimer": facts.disclaimer(pack, lang),
    }


@router.get(
    "/{product_id}/compare/{other_id}",
    responses=NOT_FOUND,
    summary="Two products side by side, with no recommendation",
)
def compare(
    request: Request,
    product_id: str,
    other_id: str,
    lang: Language = Query(default=Language.EN),
) -> dict[str, Any]:
    """A fact table only.

    PLAN.md section 9 rule 7: we state the terms and we do not rank them. The
    response always carries the refusal line, so the interface can show it.
    """
    registry = _registry(request)
    result = facts.compare(product_id, other_id, lang, registry)
    if result is None:
        raise HTTPException(
            status_code=404, detail=f"No product pack {product_id!r} or {other_id!r}."
        )
    return result.model_dump() if hasattr(result, "model_dump") else result
