"""Private Buyer quotation pages with public product prefill."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n.catalog import translate
from app.i18n.formatting import VIETNAM_TZ
from app.models.auth import UserRole
from app.models.product import Category, Product
from app.models.workshop import Workshop
from app.repositories.product_repository import ProductRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.dependencies import get_db, get_request_lang, get_templates
from app.routers.guards import WebForbiddenError, require_roles_web
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_service import buyer_requests, get_rfq, view

router = APIRouter(prefix="/yeu-cau-bao-gia", tags=["web-rfqs"])
Database = Annotated[Session, Depends(get_db)]
Templates = Annotated[Jinja2Templates, Depends(get_templates)]
Buyer = Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.BUYER))]


@router.get("", response_class=HTMLResponse)
def listing(request: Request, db: Database, templates: Templates, buyer: Buyer) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="rfqs/list.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("rfq.list_title", get_request_lang(request)),
            "items": buyer_requests(db, buyer.id),
        },
    )


def render_editor(
    request: Request, db: Session, templates: Jinja2Templates, values: dict[str, Any]
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="rfqs/editor.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": values.get("rfq_code")
            or translate("rfq.create_title", get_request_lang(request)),
            "rfq": values,
            "today": request.app.state.clock().astimezone(VIETNAM_TZ).date().isoformat(),
            "categories": db.scalars(
                select(Category).order_by(Category.sort_order, Category.slug)
            ).all(),
            "workshops": db.scalars(
                select(Workshop)
                .where(*WorkshopRepository.public_filter())
                .order_by(Workshop.name_vi, Workshop.id)
            ).all(),
        },
    )


@router.get("/tao", response_class=HTMLResponse)
def create_page(
    request: Request,
    db: Database,
    templates: Templates,
    buyer: Buyer,
    product: str | None = None,
    workshop: str | None = None,
    category: str | None = None,
) -> HTMLResponse:
    values: dict[str, Any] = {}
    source = (
        db.scalar(
            select(Product)
            .join(Workshop)
            .where(Product.slug == product, *ProductRepository.public_filter())
        )
        if product
        else None
    )
    if source:
        values.update(
            source_product_id=str(source.id),
            title_vi=source.name_vi,
            title_en=source.name_en,
            category_id=str(source.category_id),
            target_workshop_ids=[str(source.workshop_id)],
            glaze_requirement=translate(
                "artisan_products.glazes." + source.glaze_type, get_request_lang(request)
            ),
        )
    else:
        if category:
            category_id = db.scalar(select(Category.id).where(Category.slug == category))
            if category_id:
                values["category_id"] = str(category_id)
        if workshop:
            shop_id = db.scalar(
                select(Workshop.id).where(
                    Workshop.slug == workshop, *WorkshopRepository.public_filter()
                )
            )
            if shop_id:
                values["target_workshop_ids"] = [str(shop_id)]
    return render_editor(request, db, templates, values)


@router.get("/{code}", response_class=HTMLResponse)
def detail_page(
    request: Request, code: str, db: Database, templates: Templates, buyer: Buyer
) -> HTMLResponse:
    row = get_rfq(db, code)
    if row.buyer_user_id != buyer.id:
        raise WebForbiddenError()
    return render_editor(request, db, templates, view(row).model_dump(mode="json"))
