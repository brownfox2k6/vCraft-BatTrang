"""Public JSON API router for exploring published Bát Tràng ceramic products (/api/products)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.models.product import GlazeType
from app.repositories.product_repository import ProductSort
from app.routers.api.workshops import parse_bounded_int_query
from app.routers.dependencies import get_public_product_service, get_request_lang
from app.services.public_product_service import PublicProductItem, PublicProductService

router = APIRouter(prefix="/api/products", tags=["products"])


def parse_glaze_query(raw: str | None) -> GlazeType | None:
    """Parse an optional GlazeType query string, treating blanks as unset."""
    if raw is None or not raw.strip():
        return None
    try:
        return GlazeType(raw.strip().lower())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid glaze parameter") from exc


def parse_sort_query(raw: str | None) -> ProductSort:
    """Parse a ProductSort query string, defaulting blanks to newest."""
    if raw is None or not raw.strip():
        return ProductSort.NEWEST
    try:
        return ProductSort(raw.strip().lower())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid sort parameter") from exc


@router.get("", response_model=ApiResponse[list[PublicProductItem]])
def list_public_products(
    service: Annotated[PublicProductService, Depends(get_public_product_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    workshop: Annotated[str | None, Query(max_length=140)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    glaze: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[str | None, Query()] = None,
    page_size: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[PublicProductItem]]:
    """Return paginated published products from verified active workshops."""
    resolved_glaze = parse_glaze_query(glaze)
    resolved_sort = parse_sort_query(sort)
    resolved_page = parse_bounded_int_query(page, field_name="page", default=1, minimum=1)
    resolved_page_size = parse_bounded_int_query(
        page_size,
        field_name="page_size",
        default=12,
        minimum=1,
        maximum=48,
    )
    result = service.list_products(
        lang=lang,
        workshop=workshop,
        category=category,
        glaze=resolved_glaze,
        q=q,
        sort=resolved_sort,
        page=resolved_page,
        page_size=resolved_page_size,
    )
    return ApiResponse[list[PublicProductItem]](
        data=result.items,
        meta={
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
            "total_pages": result.total_pages,
        },
    )
