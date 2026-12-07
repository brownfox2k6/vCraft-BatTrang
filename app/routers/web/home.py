"""Public homepage presentation router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.media import MediaAsset
from app.models.product import Product
from app.models.workshop import Workshop
from app.repositories.product_repository import ProductRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.dependencies import get_db, get_templates

router = APIRouter(tags=["web"])


@router.get("/", response_class=HTMLResponse)
def read_home(
    request: Request,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    db: Annotated[Session, Depends(get_db)],
) -> HTMLResponse:
    """Render the exhibition with a bounded selection from the public catalog."""
    workshops = db.execute(
        select(Workshop, MediaAsset)
        .outerjoin(MediaAsset, Workshop.cover_media_id == MediaAsset.id)
        .where(*WorkshopRepository.public_filter())
        .order_by(
            Workshop.cover_media_id.is_not(None).desc(), Workshop.created_at.desc(), Workshop.id
        )
        .limit(3)
    ).all()
    products = db.execute(
        select(Product, Workshop, MediaAsset)
        .join(Workshop, Product.workshop_id == Workshop.id)
        .outerjoin(MediaAsset, Product.cover_media_id == MediaAsset.id)
        .where(*ProductRepository.public_filter())
        .order_by(Product.is_featured.desc(), Product.created_at.desc(), Product.id)
        .limit(4)
    ).all()
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={"featured_workshops": workshops, "featured_products": products},
    )
