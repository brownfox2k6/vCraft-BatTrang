"""Public workshop directory, detail profile, and household registration SSR router."""

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.core.config import Settings
from app.i18n import Lang
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.api.workshops import parse_bounded_int_query, parse_optional_bool_query
from app.routers.dependencies import (
    get_public_product_service,
    get_public_workshop_service,
    get_request_lang,
    get_settings,
    get_templates,
)
from app.services.auth_service import AuthenticatedUser
from app.services.public_product_service import PublicProductService
from app.services.public_workshop_service import PublicWorkshopService
from app.services.visit_booking_service import visit_window

router = APIRouter(tags=["web-workshops"])


def _build_directory_url(
    *,
    q: str,
    open_now: bool | None,
    has_experience: bool | None,
    page: int,
) -> str:
    params: dict[str, str] = {}
    if q:
        params["q"] = q
    if open_now is not None:
        params["open_now"] = "true" if open_now else "false"
    if has_experience is not None:
        params["has_experience"] = "true" if has_experience else "false"
    if page > 1:
        params["page"] = str(page)
    return f"/xuong?{urlencode(params)}" if params else "/xuong"


@router.get("/xuong", response_class=HTMLResponse)
def public_workshops_directory_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    q: Annotated[str | None, Query(max_length=120)] = None,
    open_now: Annotated[str | None, Query()] = None,
    has_experience: Annotated[str | None, Query()] = None,
    page: Annotated[str | None, Query()] = None,
) -> Response:
    """Render the public directory of verified, active Bát Tràng ceramic workshops."""
    cleaned_q = (q or "").strip()
    resolved_open_now = parse_optional_bool_query(open_now, field_name="open_now")
    resolved_has_exp = parse_optional_bool_query(has_experience, field_name="has_experience")
    resolved_page = parse_bounded_int_query(page, field_name="page", default=1, minimum=1)
    result = service.list_workshops(
        lang=lang,
        q=cleaned_q or None,
        open_now=resolved_open_now,
        has_experience=resolved_has_exp,
        page=resolved_page,
        page_size=12,
    )
    prev_url = (
        _build_directory_url(
            q=cleaned_q,
            open_now=resolved_open_now,
            has_experience=resolved_has_exp,
            page=result.page - 1,
        )
        if result.page > 1
        else None
    )
    next_url = (
        _build_directory_url(
            q=cleaned_q,
            open_now=resolved_open_now,
            has_experience=resolved_has_exp,
            page=result.page + 1,
        )
        if result.page < result.total_pages
        else None
    )
    has_active_filters = (
        bool(cleaned_q) or resolved_open_now is not None or resolved_has_exp is not None
    )

    return templates.TemplateResponse(
        request=request,
        name="workshops/list.html",
        context={
            "page_title": translate("workshops_public.list.page_title", lang),
            "active_nav": "workshops",
            "workshops": result.items,
            "page": result.page,
            "total_pages": result.total_pages,
            "total": result.total,
            "filter_q": cleaned_q,
            "filter_open_now": resolved_open_now,
            "filter_has_experience": resolved_has_exp,
            "has_active_filters": has_active_filters,
            "prev_url": prev_url,
            "next_url": next_url,
        },
    )


@router.get("/xuong/{slug}", response_class=HTMLResponse)
def public_workshop_detail_page(
    slug: str,
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    product_service: Annotated[PublicProductService, Depends(get_public_product_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render a verified workshop's public profile, or uniform bilingual 404 when unavailable."""
    workshop = service.get_workshop_by_slug(slug, lang=lang)
    if workshop is None:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "active_nav": "workshops",
                "error_heading": translate("workshops_public.detail.not_found_heading", lang),
                "error_message": translate("workshops_public.detail.not_found_message", lang),
                "primary_cta_href": "/xuong",
                "primary_cta_label": translate("errors.404.browse_workshops", lang),
                "secondary_cta_href": "/",
                "secondary_cta_label": translate("errors.404.back_home", lang),
            },
            status_code=404,
        )

    products_page = product_service.list_products(
        lang=lang,
        workshop=workshop.slug,
        page=1,
        page_size=12,
    )

    return templates.TemplateResponse(
        request=request,
        name="workshops/detail.html",
        context={
            "page_title": workshop.name,
            "visit_window": visit_window(request.app.state.clock()),
            "active_nav": "workshops",
            "workshop": workshop,
            "workshop_products": products_page.items,
            "workshop_products_total": products_page.total,
        },
    )


@router.get("/dang-ky-xuong/cap-nhat", response_class=HTMLResponse)
@router.get("/dang-ky-xuong", response_class=HTMLResponse)
def workshop_application_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    settings: Annotated[Settings, Depends(get_settings)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render the public household workshop registration form (redirecting active Artisans)."""
    editing = request.url.path == "/dang-ky-xuong/cap-nhat"
    current_user = getattr(request.state, "current_user", None)
    if isinstance(current_user, AuthenticatedUser) and current_user.role == UserRole.ARTISAN:
        return RedirectResponse(url="/nghe-nhan", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="workshops/apply.html",
        headers={"Cache-Control": "private, no-store"} if editing else {},
        context={
            "page_title": translate(
                "resubmit.page_title" if editing else "workshop_apply.page_title", lang
            ),
            "editing": editing,
            "active_nav": "workshops",
            "max_files": settings.media_max_files_per_request,
            "max_bytes": settings.media_max_bytes,
            "max_mb": max(1, settings.media_max_bytes // (1024 * 1024)),
        },
    )


@router.get("/ban-do", response_class=HTMLResponse)
def village_map_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    workshop: Annotated[str | None, Query(max_length=140)] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    open_now: Annotated[str | None, Query()] = None,
    has_experience: Annotated[str | None, Query()] = None,
) -> Response:
    """Render the interactive Bát Tràng village map page with verified workshop pins."""
    cleaned_q = (q or "").strip()
    resolved_open_now = parse_optional_bool_query(open_now, field_name="open_now")
    resolved_has_exp = parse_optional_bool_query(has_experience, field_name="has_experience")
    map_data = service.get_map_data(
        lang=lang,
        q=cleaned_q or None,
        open_now=resolved_open_now,
        has_experience=resolved_has_exp,
    )
    focus_workshop = (workshop or "").strip()
    open_count = sum(1 for item in map_data.workshops if item.is_open_now)
    has_active_filters = bool(cleaned_q) or resolved_open_now is True or resolved_has_exp is True
    return templates.TemplateResponse(
        request=request,
        name="map/village_map.html",
        context={
            "page_title": translate("village_map.page_title", lang),
            "active_nav": "map",
            "map_data": map_data,
            "workshops": map_data.workshops,
            "total_workshops": len(map_data.workshops),
            "open_count": open_count,
            "focus_workshop": focus_workshop,
            "filter_q": cleaned_q,
            "filter_open_now": resolved_open_now is True,
            "filter_has_experience": resolved_has_exp is True,
            "has_active_filters": has_active_filters,
        },
    )
