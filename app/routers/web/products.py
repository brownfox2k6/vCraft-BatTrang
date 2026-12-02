"""Public explore catalog SSR router (/kham-pha)."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from app.i18n import Lang
from app.i18n.catalog import translate
from app.models.product import GlazeType
from app.repositories.product_repository import ProductSort
from app.routers.dependencies import get_public_product_service, get_request_lang, get_templates
from app.services.public_product_service import PublicProductService

router = APIRouter(tags=["web-products"])


def _safe_glaze(raw: str | None) -> GlazeType | None:
    if raw is None or not raw.strip():
        return None
    try:
        return GlazeType(raw.strip().lower())
    except ValueError:
        return None


def _safe_sort(raw: str | None) -> ProductSort:
    if raw is None or not raw.strip():
        return ProductSort.NEWEST
    try:
        return ProductSort(raw.strip().lower())
    except ValueError:
        return ProductSort.NEWEST


def _safe_page(raw: str | None) -> int:
    if raw is None or not raw.strip():
        return 1
    try:
        parsed = int(raw.strip())
    except ValueError:
        return 1
    return max(1, parsed)


def _build_explore_url(
    *,
    workshop: str,
    category: str,
    glaze: GlazeType | None,
    q: str,
    sort: ProductSort,
    page: int,
) -> str:
    params: dict[str, str] = {}
    if q:
        params["q"] = q
    if workshop:
        params["workshop"] = workshop
    if category:
        params["category"] = category
    if glaze is not None:
        params["glaze"] = glaze.value
    if sort != ProductSort.NEWEST:
        params["sort"] = sort.value
    if page > 1:
        params["page"] = str(page)
    return f"/kham-pha?{urlencode(params)}" if params else "/kham-pha"


@router.get("/kham-pha", response_class=HTMLResponse)
def explore_catalog_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicProductService, Depends(get_public_product_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    workshop: Annotated[str | None, Query(max_length=140)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None,
    glaze: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    sort: Annotated[str | None, Query(max_length=32)] = None,
    page: Annotated[str | None, Query()] = None,
) -> Response:
    """Render the public image-centric ceramic exhibition catalog (/kham-pha)."""
    cleaned_workshop = (workshop or "").strip()
    cleaned_category = (category or "").strip()
    cleaned_q = (q or "").strip()
    resolved_glaze = _safe_glaze(glaze)
    resolved_sort = _safe_sort(sort)
    resolved_page = _safe_page(page)

    result = service.list_products(
        lang=lang,
        workshop=cleaned_workshop or None,
        category=cleaned_category or None,
        glaze=resolved_glaze,
        q=cleaned_q or None,
        sort=resolved_sort,
        page=resolved_page,
        page_size=12,
    )
    options = service.list_filter_options(lang=lang)
    has_active_filters = (
        bool(cleaned_q)
        or bool(cleaned_workshop)
        or bool(cleaned_category)
        or resolved_glaze is not None
        or resolved_sort != ProductSort.NEWEST
    )

    prev_url = (
        _build_explore_url(
            workshop=cleaned_workshop,
            category=cleaned_category,
            glaze=resolved_glaze,
            q=cleaned_q,
            sort=resolved_sort,
            page=result.page - 1,
        )
        if result.page > 1
        else None
    )
    next_url = (
        _build_explore_url(
            workshop=cleaned_workshop,
            category=cleaned_category,
            glaze=resolved_glaze,
            q=cleaned_q,
            sort=resolved_sort,
            page=result.page + 1,
        )
        if result.page < result.total_pages
        else None
    )

    return templates.TemplateResponse(
        request=request,
        name="products/explore.html",
        context={
            "page_title": translate("explore.page_title", lang),
            "active_nav": "explore",
            "products": result.items,
            "page": result.page,
            "page_size": result.page_size,
            "total": result.total,
            "total_pages": result.total_pages,
            "filter_workshop": cleaned_workshop,
            "filter_category": cleaned_category,
            "filter_glaze": resolved_glaze.value if resolved_glaze is not None else "",
            "filter_q": cleaned_q,
            "filter_sort": resolved_sort.value,
            "has_active_filters": has_active_filters,
            "options": options,
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )


@router.get("/san-pham/{slug}", response_class=HTMLResponse)
def public_product_detail_page(
    slug: str,
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicProductService, Depends(get_public_product_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render a published ceramic piece's exhibition page, or bilingual 404 when unavailable."""
    product = service.get_product_by_slug(slug, lang=lang)
    if product is None:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "active_nav": "explore",
                "error_heading": translate("product_detail.not_found_heading", lang),
                "error_message": translate("product_detail.not_found_message", lang),
                "primary_cta_href": "/kham-pha",
                "primary_cta_label": translate("product_detail.browse_catalog", lang),
                "secondary_cta_href": "/",
                "secondary_cta_label": translate("errors.404.back_home", lang),
            },
            status_code=404,
        )

    return templates.TemplateResponse(
        request=request,
        name="products/detail.html",
        context={
            "page_title": product.name,
            "active_nav": "explore",
            "product": product,
        },
    )
