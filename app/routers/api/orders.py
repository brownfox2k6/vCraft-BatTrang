"""Retail order REST API router for Buyer checkout, Artisan fulfillment, and Admin oversight."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import JSONResponse, Response

from app.core.responses import ApiError, ApiResponse
from app.i18n import Lang
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.auth_cookies import get_client_ip
from app.routers.dependencies import get_request_lang, get_retail_order_service
from app.routers.guards import require_roles_api
from app.services.auth_service import AuthenticatedUser
from app.services.retail_order_service import (
    RetailOrderAdminCancelInput,
    RetailOrderBatchLinkInput,
    RetailOrderConfirmPaymentInput,
    RetailOrderCreateInput,
    RetailOrderError,
    RetailOrderService,
    RetailOrderStatusUpdateInput,
    RetailOrderSummary,
)

router = APIRouter(tags=["orders"])


def _order_error_response(exc: RetailOrderError, lang: str) -> JSONResponse:
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    meta: dict[str, object] = {"field_errors": field_errors} if field_errors else {}
    body = ApiResponse[None](
        meta=meta,
        error=ApiError(code=exc.code, message=translate(exc.message_key, lang)),
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))


@router.post("/api/orders", response_model=ApiResponse[list[RetailOrderSummary]], status_code=201)
def create_retail_orders(
    payload: RetailOrderCreateInput,
    request: Request,
    buyer: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.BUYER))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JSONResponse:
    """Create one or more per-workshop retail orders atomically with FOR UPDATE locking."""
    try:
        orders, replayed = service.create_orders(
            buyer,
            payload,
            idempotency_key=idempotency_key,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)

    status_code = 200 if replayed else 201
    body = ApiResponse[list[RetailOrderSummary]](
        data=orders,
        meta={
            "replayed": replayed,
            "message": translate("orders.messages.created", lang),
        },
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


@router.get("/api/orders", response_model=ApiResponse[list[RetailOrderSummary]])
def list_buyer_orders(
    buyer: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.BUYER))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[list[RetailOrderSummary]]:
    """List the authenticated Buyer's retail orders."""
    return ApiResponse(data=service.list_buyer_orders(buyer, lang=lang))


@router.get("/api/orders/{order_code}", response_model=ApiResponse[RetailOrderSummary])
def get_order_detail(
    order_code: str,
    viewer: Annotated[
        AuthenticatedUser,
        Depends(require_roles_api(UserRole.BUYER, UserRole.ARTISAN, UserRole.ADMIN)),
    ],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Fetch a single retail order strictly for its Buyer, owning Artisan, or Admin."""
    try:
        order = service.get_order_for_viewer(order_code, viewer, lang=lang)
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(data=order)


@router.get("/api/orders/{order_code}/vietqr")
def get_order_vietqr_png(
    order_code: str,
    viewer: Annotated[
        AuthenticatedUser,
        Depends(require_roles_api(UserRole.BUYER, UserRole.ARTISAN, UserRole.ADMIN)),
    ],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render dynamic EMVCo VietQR PNG exclusively for Buyer owner, Workshop Artisan, or Admin."""
    try:
        png_bytes = service.render_order_vietqr_png(order_code, viewer)
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/api/orders/{order_code}/cancel", response_model=ApiResponse[RetailOrderSummary])
def buyer_cancel_order(
    order_code: str,
    request: Request,
    buyer: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.BUYER))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Allow the owning Buyer to cancel a pending unpaid order and restore stock."""
    try:
        order = service.buyer_cancel_order(
            order_code,
            buyer,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(data=order, meta={"message": translate("orders.messages.cancelled", lang)})


@router.get("/api/artisan/orders", response_model=ApiResponse[list[RetailOrderSummary]])
def list_artisan_orders(
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[RetailOrderSummary]] | JSONResponse:
    """List retail orders belonging to the authenticated Artisan's workshop."""
    try:
        orders = service.list_artisan_orders(artisan, status=status, lang=lang)
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(data=orders)


@router.post(
    "/api/artisan/orders/{order_code}/confirm-payment",
    response_model=ApiResponse[RetailOrderSummary],
)
def artisan_confirm_payment(
    order_code: str,
    payload: RetailOrderConfirmPaymentInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Confirm bank transfer receipt with a globally unique payment reference."""
    try:
        order = service.artisan_confirm_payment(
            order_code,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(
        data=order,
        meta={"message": translate("orders.messages.payment_confirmed", lang)},
    )


@router.patch(
    "/api/artisan/orders/{order_code}/status",
    response_model=ApiResponse[RetailOrderSummary],
)
def artisan_update_order_status(
    order_code: str,
    payload: RetailOrderStatusUpdateInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Advance an owned workshop order along its valid lifecycle or cancel when unpaid."""
    try:
        order = service.artisan_update_status(
            order_code,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(
        data=order,
        meta={"message": translate("orders.messages.status_updated", lang)},
    )


@router.patch(
    "/api/artisan/orders/{order_code}/items/{item_id}/batch",
    response_model=ApiResponse[RetailOrderSummary],
)
def artisan_link_order_item_batch(
    order_code: str,
    item_id: uuid.UUID,
    payload: RetailOrderBatchLinkInput,
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Attach or detach an owned ProductionBatch QR record on a retail order item."""
    try:
        order = service.artisan_link_item_batch(
            order_code,
            item_id,
            artisan,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(
        data=order,
        meta={"message": translate("orders.messages.batch_linked", lang)},
    )


@router.get("/api/admin/orders", response_model=ApiResponse[list[RetailOrderSummary]])
def list_admin_orders(
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[RetailOrderSummary]]:
    """List village-wide retail orders for Management Board oversight."""
    return ApiResponse(data=service.list_admin_orders(status=status, lang=lang))


@router.post(
    "/api/admin/orders/{order_code}/cancel",
    response_model=ApiResponse[RetailOrderSummary],
)
def admin_cancel_order(
    order_code: str,
    payload: RetailOrderAdminCancelInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    service: Annotated[RetailOrderService, Depends(get_retail_order_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> ApiResponse[RetailOrderSummary] | JSONResponse:
    """Cancel a non-delivered retail order with a required incident reason and restore stock."""
    try:
        order = service.admin_cancel_order(
            order_code,
            admin,
            payload,
            lang=lang,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except RetailOrderError as exc:
        return _order_error_response(exc, lang)
    return ApiResponse(data=order, meta={"message": translate("orders.messages.cancelled", lang)})
