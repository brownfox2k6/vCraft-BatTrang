"""Public QR traceability landing page SSR router (/lo-gom/{batch_code})."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app.i18n import Lang
from app.i18n.catalog import translate
from app.routers.dependencies import get_public_batch_service, get_request_lang, get_templates
from app.services.public_batch_service import PublicBatchService

router = APIRouter(tags=["web-batches"])


@router.get("/truy-xuat", response_class=HTMLResponse)
def batch_lookup_page(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicBatchService, Depends(get_public_batch_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    code: str = "",
) -> Response:
    if code.strip():
        result = service.lookup(code, lang=lang)
        if result.trace_url:
            return RedirectResponse(result.trace_url, status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="batches/lookup.html",
        context={
            "page_title": translate("batch_lookup.page_title", lang),
            "code": code,
            "featured": service.featured(lang=lang),
        },
    )


@router.get("/lo-gom/{batch_code}", response_class=HTMLResponse)
def public_batch_traceability_page(
    batch_code: str,
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    service: Annotated[PublicBatchService, Depends(get_public_batch_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render the public QR provenance journey page for a ceramic production batch."""
    batch = service.get_batch_by_code(batch_code, lang=lang)
    if batch is None:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "active_nav": "explore",
                "error_heading": translate("batch_trace.not_found_heading", lang),
                "error_message": translate("batch_trace.not_found_message", lang),
                "primary_cta_href": "/kham-pha",
                "primary_cta_label": translate("product_detail.browse_catalog", lang),
                "secondary_cta_href": "/",
                "secondary_cta_label": translate("errors.404.back_home", lang),
            },
            status_code=404,
        )

    # A saved page must remain safe to open after logout on a shared device.
    if request.headers.get("X-Vcraft-Offline") == "1":
        request.state.current_user = None
        request.state.csrf_token = ""
    return templates.TemplateResponse(
        request=request,
        name="batches/trace.html",
        headers={"Cache-Control": "private, no-store"} if request.state.current_user else {},
        context={
            "page_title": batch.title,
            "active_nav": "explore",
            "batch": batch,
        },
    )
