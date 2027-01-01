"""SSR pages for retail checkout, buyer order history/detail, and Artisan/Admin order portals."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.i18n import Lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.models.auth import UserRole
from app.models.retail_order import RetailOrderStatus, RetailPaymentStatus
from app.repositories.batch_repository import BatchRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.dependencies import (
    get_db,
    get_request_lang,
    get_retail_order_service,
    get_templates,
)
from app.routers.guards import WebForbiddenError, require_roles_web
from app.routers.web.portals import build_admin_sidebar, build_artisan_sidebar
from app.services.auth_service import AuthenticatedUser
from app.services.retail_order_service import RetailOrderError, RetailOrderService

router = APIRouter(tags=["web-orders"])

_TIMELINE_STEPS: tuple[str, ...] = (
    RetailOrderStatus.PENDING.value,
    RetailOrderStatus.CONFIRMED.value,
    RetailOrderStatus.PROCESSING.value,
    RetailOrderStatus.SHIPPING.value,
    RetailOrderStatus.DELIVERED.value,
)
_FILTER_STATUSES: tuple[str, ...] = ("all", *(s.value for s in RetailOrderStatus))


@router.get("/dat-hang", response_class=HTMLResponse)
def checkout_page(
    request: Request,
    buyer: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.BUYER))],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the direct retail checkout page hydrated from localStorage vcraft_cart_v1."""
    return templates.TemplateResponse(
        request=request,
        name="orders/checkout.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("orders.page_title_checkout", lang),
            "portal_user": buyer,
            "checkout_i18n": {
                "vietqrBadge": translate("cart.vietqr_badge", lang),
                "subtotalLabel": translate("orders.subtotal_label", lang),
                "shippingLabel": translate("orders.shipping_label", lang),
                "shippingFree": translate("orders.shipping_free", lang),
                "totalLabel": translate("orders.total_label", lang),
                "submitOrder": translate("orders.submit_order", lang),
                "submittingOrder": translate("orders.submitting_order", lang),
                "vietqrDisabledNote": translate("orders.payment_vietqr_disabled_note", lang),
                "actionFailed": translate("orders.messages.action_failed", lang),
                "warnings": {
                    "unavailable": translate("cart.warnings.unavailable", lang),
                    "sale_disabled": translate("cart.warnings.sale_disabled", lang),
                    "insufficient_stock": translate(
                        "cart.warnings.insufficient_stock", lang, available="{available}"
                    ),
                },
                "errors": {
                    "recipient_name": translate("orders.errors.recipient_name_invalid", lang),
                    "recipient_phone": translate("orders.errors.recipient_phone_invalid", lang),
                    "shipping_address": translate("orders.errors.shipping_address_invalid", lang),
                    "buyer_note": translate("orders.errors.buyer_note_too_long", lang),
                },
            },
        },
    )


@router.get("/don-hang", response_class=HTMLResponse)
def buyer_orders_page(
    request: Request,
    buyer: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.BUYER))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    created: Annotated[str | None, Query(max_length=300)] = None,
) -> HTMLResponse:
    """Render the authenticated Buyer's retail order list."""
    orders = service.list_buyer_orders(buyer, lang=lang)
    created_codes = [part.strip() for part in (created or "").split(",") if part.strip()]
    return templates.TemplateResponse(
        request=request,
        name="orders/list.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("orders.page_title_list", lang),
            "orders": orders,
            "created_codes": created_codes,
        },
    )


@router.get("/don-hang/{order_code}", response_class=HTMLResponse)
def order_detail_page(
    order_code: str,
    request: Request,
    viewer: Annotated[
        AuthenticatedUser,
        Depends(require_roles_web(UserRole.BUYER, UserRole.ARTISAN, UserRole.ADMIN)),
    ],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render order detail, timeline, VietQR payment card, and linked QR batch traces."""
    if viewer.role == UserRole.ARTISAN:
        back_href, back_label_key = "/nghe-nhan/don-hang", "orders.nav_artisan"
    elif viewer.role == UserRole.ADMIN:
        back_href, back_label_key = "/quan-tri/don-hang", "orders.nav_admin"
    else:
        back_href, back_label_key = "/don-hang", "orders.nav_buyer"

    try:
        order = service.get_order_for_viewer(order_code, viewer, lang=lang)
    except RetailOrderError as exc:
        if exc.status_code == 403:
            raise WebForbiddenError(exc.message_key) from exc
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            headers={"Cache-Control": "private, no-store"},
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_heading": translate("orders.errors.not_found", lang),
                "error_message": translate("orders.errors.not_found", lang),
                "primary_cta_href": back_href,
                "primary_cta_label": translate(back_label_key, lang),
            },
            status_code=404,
        )

    step_index = _TIMELINE_STEPS.index(order.status) if order.status in _TIMELINE_STEPS else -1
    can_buyer_cancel = (
        viewer.role == UserRole.BUYER
        and viewer.id == order.buyer_user_id
        and order.status == RetailOrderStatus.PENDING.value
        and order.payment_status == RetailPaymentStatus.UNPAID.value
    )
    return templates.TemplateResponse(
        request=request,
        name="orders/detail.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": order.order_code,
            "order": order,
            "back_href": back_href,
            "steps": _TIMELINE_STEPS,
            "step_index": step_index,
            "can_buyer_cancel": can_buyer_cancel,
            "copy_label": translate("orders.copy_button", lang),
            "copied_label": translate("orders.copied_button", lang),
            "cancel_confirm": translate("orders.cancel_confirm", lang),
            "action_failed": translate("orders.messages.action_failed", lang),
        },
    )


@router.get("/nghe-nhan/don-hang", response_class=HTMLResponse)
def artisan_orders_page(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str, Query()] = "all",
) -> Response:
    """Render the Artisan Workspace retail order management dashboard."""
    normalized_status = status.strip().lower()
    if normalized_status not in _FILTER_STATUSES:
        normalized_status = "all"
    try:
        orders = service.list_artisan_orders(
            artisan,
            status=None if normalized_status == "all" else normalized_status,
            lang=lang,
        )
    except RetailOrderError as exc:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_heading": translate("workshops_public.detail.not_found_heading", lang),
                "error_message": translate(exc.message_key, lang),
                "primary_cta_href": "/nghe-nhan",
                "primary_cta_label": translate("portals.artisan.nav_overview", lang),
            },
            status_code=404,
        )

    workshop = WorkshopRepository(db).get_by_owner_user_id(artisan.id)
    batches = (
        [
            {
                "id": str(batch.id),
                "batch_code": batch.batch_code,
                "title": localized_field(batch, "title", lang),
            }
            for batch in BatchRepository(db).list_by_workshop_id(workshop.id)
        ]
        if workshop is not None
        else []
    )
    next_status_map = {
        "pending": "confirmed",
        "confirmed": "processing",
        "processing": "shipping",
        "shipping": "delivered",
    }
    return templates.TemplateResponse(
        request=request,
        name="artisan/orders.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("orders.page_title_artisan", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href="/nghe-nhan/don-hang", db=db, owner_user_id=artisan.id
            ),
            "portal_user": artisan,
            "orders": orders,
            "batches": batches,
            "filter_statuses": _FILTER_STATUSES,
            "active_status": normalized_status,
            "next_status_map": next_status_map,
            "cancel_confirm": translate("orders.cancel_confirm", lang),
            "action_failed": translate("orders.messages.action_failed", lang),
        },
    )


@router.get("/quan-tri/don-hang", response_class=HTMLResponse)
def admin_orders_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str, Query()] = "all",
) -> HTMLResponse:
    """Render the Management Board village-wide retail orders oversight table."""
    normalized_status = status.strip().lower()
    if normalized_status not in _FILTER_STATUSES:
        normalized_status = "all"
    orders = service.list_admin_orders(
        status=None if normalized_status == "all" else normalized_status,
        lang=lang,
    )
    return templates.TemplateResponse(
        request=request,
        name="admin/orders.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("orders.page_title_admin", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href="/quan-tri/don-hang", db=db),
            "portal_user": admin,
            "orders": orders,
            "filter_statuses": _FILTER_STATUSES,
            "active_status": normalized_status,
            "cancel_confirm": translate("orders.cancel_confirm", lang),
            "action_failed": translate("orders.messages.action_failed", lang),
        },
    )
