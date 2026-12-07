"""Public homepage presentation router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.i18n import Lang
from app.routers.dependencies import (
    get_public_product_service,
    get_public_workshop_service,
    get_request_lang,
    get_templates,
)
from app.services.public_product_service import PublicProductService
from app.services.public_workshop_service import PublicWorkshopService

router = APIRouter(tags=["web"])


@router.get("/", response_class=HTMLResponse)
def read_home(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    workshop_service: Annotated[PublicWorkshopService, Depends(get_public_workshop_service)],
    product_service: Annotated[PublicProductService, Depends(get_public_product_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the vCraft Bát Tràng exhibition homepage backed by live PostgreSQL catalog data."""
    featured_workshops = workshop_service.list_featured_workshops(lang=lang, limit=6)
    featured_products = product_service.list_featured_products(lang=lang, limit=8)
    categories = product_service.list_public_categories(lang=lang)
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "featured_workshops": featured_workshops,
            "featured_products": featured_products,
            "categories": categories,
        },
    )
