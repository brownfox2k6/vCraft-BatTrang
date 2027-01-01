"""Private Buyer quotation pages with public product prefill."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.i18n.formatting import VIETNAM_TZ
from app.models.auth import UserRole
from app.models.batch import ProductionBatch
from app.models.product import Category, Product
from app.models.rfq import RfqAllocation, RfqStatus
from app.models.workshop import Workshop
from app.repositories.product_repository import ProductRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.dependencies import get_db, get_request_lang, get_templates
from app.routers.guards import require_owner_or_admin, require_roles_web
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_comparison import DeliveryWindow, Simulation, current_offers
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


def _parse_cart_items_param(raw: str | None) -> list[tuple[uuid.UUID, int]]:
    if not raw or not raw.strip():
        return []
    merged: dict[uuid.UUID, int] = {}
    for token in raw.split(",")[:50]:
        parts = token.strip().split(":", 1)
        if len(parts) != 2:
            continue
        try:
            pid = uuid.UUID(parts[0].strip())
            qty = int(parts[1].strip())
        except ValueError:
            continue
        if qty < 1 or qty > 100_000:
            continue
        merged[pid] = merged.get(pid, 0) + qty
    return list(merged.items())


def _apply_cart_prefill(
    db: Session,
    values: dict[str, Any],
    cart_items_raw: str,
    lang: str,
) -> int:
    parsed = _parse_cart_items_param(cart_items_raw)
    if not parsed:
        return 0
    repo = ProductRepository(db)
    rows = repo.list_by_ids_with_workshop_and_category([pid for pid, _ in parsed])
    by_id = {
        prod.id: (prod, ws, cat)
        for prod, ws, cat in rows
        if prod.is_published and ws.is_verified and ws.is_active
    }
    valid_entries: list[tuple[Product, Workshop, Category, int]] = []
    for pid, qty in parsed:
        hit = by_id.get(pid)
        if hit is not None:
            valid_entries.append((hit[0], hit[1], hit[2], qty))
    if not valid_entries:
        return 0

    first_prod, _first_ws, first_cat, _first_qty = valid_entries[0]
    first_en = localized_field(first_prod, "name", "en")
    extra_count = len(valid_entries) - 1
    if extra_count > 0:
        vi_suffix = f" (+ {extra_count} mẫu)"
        en_suffix = f" (+ {extra_count} more)"
        vi_prefix = "Yêu cầu báo giá sỉ: "
        en_prefix = "Wholesale quote request: "
        vi_name = first_prod.name_vi[: max(1, 200 - len(vi_prefix) - len(vi_suffix))]
        en_name = first_en[: max(1, 200 - len(en_prefix) - len(en_suffix))]
        values["title_vi"] = f"{vi_prefix}{vi_name}{vi_suffix}"
        values["title_en"] = f"{en_prefix}{en_name}{en_suffix}"
    else:
        vi_prefix = "Yêu cầu báo giá sỉ: "
        en_prefix = "Wholesale quote request: "
        values["title_vi"] = f"{vi_prefix}{first_prod.name_vi}"[:200]
        values["title_en"] = f"{en_prefix}{first_en}"[:200]
        values["source_product_id"] = str(first_prod.id)
        values["category_id"] = str(first_cat.id)
        values["glaze_requirement"] = translate(
            "artisan_products.glazes." + first_prod.glaze_type, lang
        )

    vi_lines = ["Danh sách sản phẩm tham khảo từ giỏ hàng:"]
    en_lines = ["Reference items from cart:"]
    for idx, (prod, ws, _cat, qty) in enumerate(valid_entries, start=1):
        vi_lines.append(f"{idx}. {prod.name_vi} — {ws.name_vi} (SL: {qty})")
        en_prod = localized_field(prod, "name", "en")
        en_ws = localized_field(ws, "name", "en")
        en_lines.append(f"{idx}. {en_prod} — {en_ws} (Qty: {qty})")

    values["description_vi"] = "\n".join(vi_lines)
    values["description_en"] = "\n".join(en_lines)
    values["quantity"] = sum(qty for _, _, _, qty in valid_entries)
    values["target_workshop_ids"] = list(dict.fromkeys(str(ws.id) for _, ws, _, _ in valid_entries))
    return len(valid_entries)


@router.get("/tao", response_class=HTMLResponse)
def create_page(
    request: Request,
    db: Database,
    templates: Templates,
    buyer: Buyer,
    product: str | None = None,
    workshop: str | None = None,
    category: str | None = None,
    cart_items: str | None = None,
) -> HTMLResponse:
    values: dict[str, Any] = {}
    lang = get_request_lang(request)
    cart_prefill_count = 0
    if cart_items:
        cart_prefill_count = _apply_cart_prefill(db, values, cart_items, lang)
    if cart_prefill_count > 0:
        values["cart_prefill_count"] = cart_prefill_count
        return render_editor(request, db, templates, values)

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
            glaze_requirement=translate("artisan_products.glazes." + source.glaze_type, lang),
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
    request: Request,
    code: str,
    db: Database,
    templates: Templates,
    viewer: Annotated[
        AuthenticatedUser, Depends(require_roles_web(UserRole.BUYER, UserRole.ADMIN))
    ],
    edit: bool = False,
) -> HTMLResponse:
    row = get_rfq(db, code)
    require_owner_or_admin(row.buyer_user_id, viewer, api=False)
    owner = viewer.role == UserRole.BUYER and viewer.id == row.buyer_user_id
    if edit and owner and row.status == RfqStatus.DRAFT:
        return render_editor(request, db, templates, view(row).model_dump(mode="json"))
    accepted = row.status in (RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION, RfqStatus.DELIVERED)
    allocations = (
        db.execute(
            select(RfqAllocation, Workshop, ProductionBatch.batch_code)
            .join(Workshop, Workshop.id == RfqAllocation.workshop_id)
            .outerjoin(ProductionBatch, ProductionBatch.id == RfqAllocation.production_batch_id)
            .where(RfqAllocation.rfq_id == row.id)
            .order_by(Workshop.name_vi, Workshop.id)
        ).all()
        if accepted
        else []
    )
    offers = [] if accepted else current_offers(db, row.id)
    window = DeliveryWindow.for_order(row.deadline, row.status, request.app.state.clock())
    plan = Simulation().calculate(row.quantity, offers)
    lead = max((a.promised_lead_time_days for a, _, _ in allocations), default=plan.lead_time_days)
    steps = [status.value for status in RfqStatus if status != RfqStatus.CANCELLED]
    return templates.TemplateResponse(
        request=request,
        name="rfqs/compare.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": localized_field(row, "title", get_request_lang(request)),
            "rfq": row,
            "offers": offers,
            "plan": plan,
            "window": window,
            "plan_days_late": window.days_late(lead),
            "steps": steps,
            "step_index": steps.index(row.status) if row.status in steps else -1,
            "owner": owner,
            "accepted": accepted,
            "allocations": allocations,
            "accepted_cost": sum(
                a.allocated_quantity * a.locked_unit_price_vnd for a, _, _ in allocations
            ),
        },
    )
