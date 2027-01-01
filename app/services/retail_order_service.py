"""Domain service for retail ceramic orders (COD & VietQR), locking, and lifecycle flows."""

from __future__ import annotations

import re
import secrets
import uuid
from collections.abc import Callable
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import pick_localized
from app.i18n.formatting import VIETNAM_TZ, format_currency, format_datetime
from app.models.auth import UserRole
from app.models.batch import ProductionBatch
from app.models.product import Product
from app.models.retail_order import (
    RetailOrder,
    RetailOrderItem,
    RetailOrderStatus,
    RetailPaymentMethod,
    RetailPaymentStatus,
)
from app.models.workshop import Workshop
from app.repositories.batch_repository import BatchRepository
from app.repositories.retail_order_repository import RetailOrderRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.cart_service import FREESHIP_THRESHOLD_VND, MAX_CART_ITEMS, SHIPPING_FEE_VND
from app.services.vietqr_service import SUPPORTED_BANK_BINS, build_vietqr_png

_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s().]{8,32}$")
_CODE_ALPHABET = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_VALID_STATUSES: frozenset[str] = frozenset(item.value for item in RetailOrderStatus)
_VALID_PAYMENT_METHODS: frozenset[str] = frozenset(item.value for item in RetailPaymentMethod)

_ALLOWED_ARTISAN_TRANSITIONS: dict[str, str] = {
    RetailOrderStatus.PENDING.value: RetailOrderStatus.CONFIRMED.value,
    RetailOrderStatus.CONFIRMED.value: RetailOrderStatus.PROCESSING.value,
    RetailOrderStatus.PROCESSING.value: RetailOrderStatus.SHIPPING.value,
    RetailOrderStatus.SHIPPING.value: RetailOrderStatus.DELIVERED.value,
}


def _clean_line(raw: str | None, *, max_length: int) -> str:
    if raw is None:
        return ""
    return " ".join(raw.split())[:max_length]


def _compute_shipping_fee(subtotal_vnd: int) -> int:
    if subtotal_vnd <= 0 or subtotal_vnd >= FREESHIP_THRESHOLD_VND:
        return 0
    return SHIPPING_FEE_VND


class RetailOrderError(Exception):
    """Typed retail order domain error carrying HTTP status, code, and i18n keys."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message_key: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message_key = message_key
        self.field_errors = field_errors or {}


class RetailOrderItemInput(BaseModel):
    """Single checkout line item submitted to POST /api/orders."""

    model_config = ConfigDict(extra="ignore")

    product_id: str
    quantity: int = Field(ge=1, le=100_000)


class RetailOrderCreateInput(BaseModel):
    """Checkout request payload submitted by a Buyer on POST /api/orders."""

    model_config = ConfigDict(extra="ignore")

    recipient_name: str
    recipient_phone: str
    shipping_address: str
    buyer_note: str | None = None
    payment_method: str
    items: list[RetailOrderItemInput] = Field(default_factory=list)


class RetailOrderConfirmPaymentInput(BaseModel):
    """Bank transfer reference confirmation payload for Artisans."""

    model_config = ConfigDict(extra="ignore")

    payment_reference: str


class RetailOrderStatusUpdateInput(BaseModel):
    """Order status transition payload for Artisans."""

    model_config = ConfigDict(extra="ignore")

    status: str
    cancel_reason: str | None = None


class RetailOrderBatchLinkInput(BaseModel):
    """Optional ProductionBatch attachment payload for an order line item."""

    model_config = ConfigDict(extra="ignore")

    batch_id: str | None = None


class RetailOrderAdminCancelInput(BaseModel):
    """Incident cancellation payload requiring an explicit reason from Admin."""

    model_config = ConfigDict(extra="ignore")

    cancel_reason: str


class RetailOrderItemView(BaseModel):
    """Serialized order line item with optional linked QR batch traceability."""

    id: uuid.UUID
    product_id: uuid.UUID
    batch_id: uuid.UUID | None
    batch_code: str | None
    batch_trace_url: str | None
    product_name: str
    product_name_snapshot_vi: str
    product_name_snapshot_en: str | None
    unit_price_vnd: int
    unit_price_formatted: str
    quantity: int
    line_total_vnd: int
    line_total_formatted: str


class RetailOrderBankTransferInfo(BaseModel):
    """Private payment transfer details shown strictly to order Buyer / Artisan / Admin."""

    bank_bin: str
    bank_name: str
    bank_account_number: str
    bank_account_holder: str
    amount_vnd: int
    amount_formatted: str
    transfer_content: str
    qr_url: str


class RetailOrderSummary(BaseModel):
    """Compact serialized retail order returned by checkout and list APIs."""

    id: uuid.UUID
    order_code: str
    detail_url: str
    workshop_id: uuid.UUID
    workshop_slug: str
    workshop_name: str
    buyer_user_id: uuid.UUID
    buyer_email: str | None = None
    recipient_name: str
    recipient_phone: str
    shipping_address: str
    buyer_note: str | None
    payment_method: str
    payment_status: str
    payment_reference: str | None
    status: str
    subtotal_vnd: int
    subtotal_formatted: str
    shipping_fee_vnd: int
    shipping_fee_formatted: str
    total_vnd: int
    total_formatted: str
    cancel_reason: str | None
    paid_at: datetime | None
    paid_at_display: str | None
    created_at: datetime
    created_at_display: str
    items: list[RetailOrderItemView]
    vietqr_info: RetailOrderBankTransferInfo | None = None


class RetailOrderService:
    """Orchestrate retail order creation, locking, payment confirmation, and QR linking."""

    def __init__(
        self,
        *,
        order_repository: RetailOrderRepository,
        workshop_repository: WorkshopRepository,
        batch_repository: BatchRepository,
        audit_service: AuditService,
        clock: Callable[[], datetime],
    ) -> None:
        self._orders = order_repository
        self._workshops = workshop_repository
        self._batches = batch_repository
        self._audit = audit_service
        self._clock = clock

    def _generate_order_code(self) -> str:
        year = self._clock().astimezone(VIETNAM_TZ).year
        for _ in range(25):
            suffix = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
            candidate = f"DH-{year}-{suffix}"
            if not self._orders.order_code_exists(candidate):
                return candidate
        raise RetailOrderError(
            status_code=500,
            code="ORDER_CODE_EXHAUSTED",
            message_key="orders.errors.create_failed",
        )

    def _serialize_orders(
        self,
        orders: list[RetailOrder],
        *,
        lang: str,
        include_vietqr: bool = False,
    ) -> list[RetailOrderSummary]:
        if not orders:
            return []
        resolved_lang = normalize_lang(lang)
        workshops = self._orders.load_workshops_by_ids([order.workshop_id for order in orders])
        users = self._orders.load_users_by_ids([order.buyer_user_id for order in orders])
        batch_ids = [
            item.batch_id for order in orders for item in order.items if item.batch_id is not None
        ]
        batches_by_id: dict[uuid.UUID, ProductionBatch] = {}
        for batch_id in dict.fromkeys(batch_ids):
            batch = self._batches.get_by_id(batch_id)
            if batch is not None:
                batches_by_id[batch_id] = batch

        results: list[RetailOrderSummary] = []
        for order in orders:
            ws = workshops.get(order.workshop_id)
            buyer = users.get(order.buyer_user_id)
            item_views: list[RetailOrderItemView] = []
            for item in order.items:
                batch = batches_by_id.get(item.batch_id) if item.batch_id is not None else None
                item_views.append(
                    RetailOrderItemView(
                        id=item.id,
                        product_id=item.product_id,
                        batch_id=item.batch_id,
                        batch_code=batch.batch_code if batch is not None else None,
                        batch_trace_url=(
                            f"/lo-gom/{batch.batch_code}" if batch is not None else None
                        ),
                        product_name=pick_localized(
                            item.product_name_snapshot_vi,
                            item.product_name_snapshot_en,
                            resolved_lang,
                        ),
                        product_name_snapshot_vi=item.product_name_snapshot_vi,
                        product_name_snapshot_en=item.product_name_snapshot_en,
                        unit_price_vnd=item.unit_price_vnd,
                        unit_price_formatted=format_currency(item.unit_price_vnd, resolved_lang),
                        quantity=item.quantity,
                        line_total_vnd=item.line_total_vnd,
                        line_total_formatted=format_currency(item.line_total_vnd, resolved_lang),
                    )
                )

            vietqr_info: RetailOrderBankTransferInfo | None = None
            if (
                include_vietqr
                and order.payment_method == RetailPaymentMethod.BANK_TRANSFER.value
                and order.payment_status == RetailPaymentStatus.UNPAID.value
                and order.status != RetailOrderStatus.CANCELLED.value
                and ws is not None
                and ws.supports_vietqr
                and ws.bank_bin
                and ws.bank_account_number
                and ws.bank_account_holder
            ):
                vietqr_info = RetailOrderBankTransferInfo(
                    bank_bin=ws.bank_bin,
                    bank_name=SUPPORTED_BANK_BINS.get(ws.bank_bin, ws.bank_bin),
                    bank_account_number=ws.bank_account_number,
                    bank_account_holder=ws.bank_account_holder,
                    amount_vnd=order.total_vnd,
                    amount_formatted=format_currency(order.total_vnd, resolved_lang),
                    transfer_content=order.order_code,
                    qr_url=f"/api/orders/{order.order_code}/vietqr",
                )

            results.append(
                RetailOrderSummary(
                    id=order.id,
                    order_code=order.order_code,
                    detail_url=f"/don-hang/{order.order_code}",
                    workshop_id=order.workshop_id,
                    workshop_slug=ws.slug if ws is not None else "",
                    workshop_name=(
                        pick_localized(ws.name_vi, ws.name_en, resolved_lang)
                        if ws is not None
                        else ""
                    ),
                    buyer_user_id=order.buyer_user_id,
                    buyer_email=buyer.email if buyer is not None else None,
                    recipient_name=order.recipient_name,
                    recipient_phone=order.recipient_phone,
                    shipping_address=order.shipping_address,
                    buyer_note=order.buyer_note,
                    payment_method=order.payment_method,
                    payment_status=order.payment_status,
                    payment_reference=order.payment_reference,
                    status=order.status,
                    subtotal_vnd=order.subtotal_vnd,
                    subtotal_formatted=format_currency(order.subtotal_vnd, resolved_lang),
                    shipping_fee_vnd=order.shipping_fee_vnd,
                    shipping_fee_formatted=format_currency(order.shipping_fee_vnd, resolved_lang),
                    total_vnd=order.total_vnd,
                    total_formatted=format_currency(order.total_vnd, resolved_lang),
                    cancel_reason=order.cancel_reason,
                    paid_at=order.paid_at,
                    paid_at_display=(
                        format_datetime(order.paid_at, resolved_lang)
                        if order.paid_at is not None
                        else None
                    ),
                    created_at=order.created_at,
                    created_at_display=format_datetime(order.created_at, resolved_lang),
                    items=item_views,
                    vietqr_info=vietqr_info,
                )
            )
        return results

    def _serialize_one(
        self,
        order: RetailOrder,
        *,
        lang: str,
        include_vietqr: bool = False,
    ) -> RetailOrderSummary:
        return self._serialize_orders([order], lang=lang, include_vietqr=include_vietqr)[0]

    def _restore_order_stock(self, order: RetailOrder) -> None:
        product_ids = [item.product_id for item in order.items]
        locked = self._orders.lock_products_by_ids(product_ids)
        products_by_id = {prod.id: prod for prod, _ws, _owner in locked}
        for item in order.items:
            product = products_by_id.get(item.product_id)
            if product is not None:
                product.stock_quantity += item.quantity

    def create_orders(
        self,
        buyer: AuthenticatedUser,
        payload: RetailOrderCreateInput,
        *,
        idempotency_key: str | None = None,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> tuple[list[RetailOrderSummary], bool]:
        """Atomically validate, row-lock inventory, split per workshop, and create orders."""
        clean_idem = (idempotency_key or "").strip()[:64] or None
        if clean_idem is not None:
            existing = self._orders.list_by_buyer_and_idempotency_key(buyer.id, clean_idem)
            if existing:
                return self._serialize_orders(existing, lang=lang, include_vietqr=True), True

        field_errors: dict[str, str] = {}
        recipient_name = _clean_line(payload.recipient_name, max_length=160)
        if len(recipient_name) < 2 or len(recipient_name) > 120:
            field_errors["recipient_name"] = "orders.errors.recipient_name_invalid"

        recipient_phone = _clean_line(payload.recipient_phone, max_length=40)
        digits = "".join(ch for ch in recipient_phone if ch.isdigit())
        if not _PHONE_ALLOWED_RE.fullmatch(recipient_phone) or len(digits) < 8 or len(digits) > 15:
            field_errors["recipient_phone"] = "orders.errors.recipient_phone_invalid"

        shipping_address = _clean_line(payload.shipping_address, max_length=340)
        if len(shipping_address) < 5 or len(shipping_address) > 300:
            field_errors["shipping_address"] = "orders.errors.shipping_address_invalid"

        buyer_note_clean = (payload.buyer_note or "").strip() or None
        if buyer_note_clean is not None and len(buyer_note_clean) > 500:
            field_errors["buyer_note"] = "orders.errors.buyer_note_too_long"

        payment_method = (payload.payment_method or "").strip()
        if payment_method not in _VALID_PAYMENT_METHODS:
            field_errors["payment_method"] = "orders.errors.payment_method_invalid"

        if not payload.items:
            field_errors["items"] = "orders.errors.items_empty"
        elif len(payload.items) > MAX_CART_ITEMS:
            field_errors["items"] = "orders.errors.items_too_many"

        merged_qty: dict[uuid.UUID, int] = {}
        for entry in payload.items:
            try:
                pid = uuid.UUID(entry.product_id.strip())
            except (ValueError, AttributeError):
                field_errors["items"] = "orders.errors.item_invalid"
                break
            merged_qty[pid] = merged_qty.get(pid, 0) + entry.quantity

        if field_errors:
            raise RetailOrderError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        locked_rows = self._orders.lock_products_by_ids(list(merged_qty.keys()))
        by_product_id = {prod.id: (prod, ws, owner) for prod, ws, owner in locked_rows}

        if len(by_product_id) != len(merged_qty):
            raise RetailOrderError(
                status_code=404,
                code="PRODUCT_UNAVAILABLE",
                message_key="orders.errors.product_unavailable",
            )

        grouped: dict[uuid.UUID, tuple[Workshop, list[tuple[Product, int]]]] = {}
        for pid in sorted(merged_qty.keys()):
            qty = merged_qty[pid]
            product, workshop, owner = by_product_id[pid]
            if (
                not product.is_published
                or not workshop.is_verified
                or not workshop.is_active
                or not owner.is_active
            ):
                raise RetailOrderError(
                    status_code=409,
                    code="PRODUCT_UNAVAILABLE",
                    message_key="orders.errors.product_unavailable",
                )
            if not product.sale_enabled:
                raise RetailOrderError(
                    status_code=409,
                    code="SALE_DISABLED",
                    message_key="orders.errors.sale_disabled",
                )
            if product.stock_quantity < qty:
                raise RetailOrderError(
                    status_code=409,
                    code="INSUFFICIENT_STOCK",
                    message_key="orders.errors.insufficient_stock",
                )
            if workshop.id not in grouped:
                grouped[workshop.id] = (workshop, [])
            grouped[workshop.id][1].append((product, qty))

        if payment_method == RetailPaymentMethod.BANK_TRANSFER.value:
            for workshop, _lines in grouped.values():
                if not workshop.supports_vietqr:
                    raise RetailOrderError(
                        status_code=400,
                        code="VIETQR_NOT_CONFIGURED",
                        message_key="orders.errors.vietqr_not_configured",
                    )

        created_orders: list[RetailOrder] = []
        now = self._clock()
        try:
            for ws_id in sorted(grouped.keys()):
                workshop, lines = grouped[ws_id]
                subtotal = sum(product.price_vnd * qty for product, qty in lines)
                shipping_fee = _compute_shipping_fee(subtotal)
                total = subtotal + shipping_fee

                order = RetailOrder(
                    order_code=self._generate_order_code(),
                    idempotency_key=clean_idem,
                    buyer_user_id=buyer.id,
                    workshop_id=workshop.id,
                    recipient_name=recipient_name,
                    recipient_phone=recipient_phone,
                    shipping_address=shipping_address,
                    buyer_note=buyer_note_clean,
                    payment_method=payment_method,
                    payment_status=RetailPaymentStatus.UNPAID.value,
                    status=RetailOrderStatus.PENDING.value,
                    subtotal_vnd=subtotal,
                    shipping_fee_vnd=shipping_fee,
                    total_vnd=total,
                    created_at=now,
                    updated_at=now,
                )
                for product, qty in lines:
                    product.stock_quantity -= qty
                    order.items.append(
                        RetailOrderItem(
                            product_id=product.id,
                            product_name_snapshot_vi=product.name_vi,
                            product_name_snapshot_en=product.name_en,
                            unit_price_vnd=product.price_vnd,
                            quantity=qty,
                            line_total_vnd=product.price_vnd * qty,
                        )
                    )
                self._orders.add_order(order)
                self._audit.record(
                    action=AuditAction.ORDER_CREATED.value,
                    actor_user_id=buyer.id,
                    actor_email=buyer.email,
                    target_type="retail_order",
                    target_id=str(order.id),
                    ip_address=ip_address,
                    user_agent=user_agent,
                    details={
                        "order_code": order.order_code,
                        "workshop_id": str(workshop.id),
                        "payment_method": payment_method,
                        "total_vnd": total,
                    },
                    commit=False,
                )
                created_orders.append(order)
            self._orders.commit()
        except IntegrityError as exc:
            self._orders.rollback()
            if clean_idem is not None:
                existing = self._orders.list_by_buyer_and_idempotency_key(buyer.id, clean_idem)
                if existing:
                    return self._serialize_orders(existing, lang=lang, include_vietqr=True), True
            raise RetailOrderError(
                status_code=409,
                code="ORDER_CONFLICT",
                message_key="orders.errors.create_failed",
            ) from exc

        return self._serialize_orders(created_orders, lang=lang, include_vietqr=True), False

    def _require_artisan_workshop(self, artisan: AuthenticatedUser) -> Workshop:
        workshop = self._workshops.get_by_owner_user_id(artisan.id)
        if workshop is None:
            raise RetailOrderError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        return workshop

    def list_buyer_orders(
        self,
        buyer: AuthenticatedUser,
        *,
        lang: str = DEFAULT_LANG,
    ) -> list[RetailOrderSummary]:
        orders = self._orders.list_by_buyer(buyer.id)
        return self._serialize_orders(orders, lang=lang, include_vietqr=True)

    def get_order_for_viewer(
        self,
        order_code: str,
        viewer: AuthenticatedUser,
        *,
        lang: str = DEFAULT_LANG,
    ) -> RetailOrderSummary:
        order = self._orders.get_by_code(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if viewer.role == UserRole.BUYER:
            if order.buyer_user_id != viewer.id:
                raise RetailOrderError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="auth.errors.forbidden",
                )
        elif viewer.role == UserRole.ARTISAN:
            workshop = self._workshops.get_by_owner_user_id(viewer.id)
            if workshop is None or order.workshop_id != workshop.id:
                raise RetailOrderError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="auth.errors.forbidden",
                )
        return self._serialize_one(order, lang=lang, include_vietqr=True)

    def render_order_vietqr_png(self, order_code: str, viewer: AuthenticatedUser) -> bytes:
        """Render the dynamic EMVCo VietQR PNG exclusively for owner / workshop / admin."""
        order = self._orders.get_by_code(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if viewer.role == UserRole.BUYER:
            if order.buyer_user_id != viewer.id:
                raise RetailOrderError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="auth.errors.forbidden",
                )
        elif viewer.role == UserRole.ARTISAN:
            workshop = self._workshops.get_by_owner_user_id(viewer.id)
            if workshop is None or order.workshop_id != workshop.id:
                raise RetailOrderError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="auth.errors.forbidden",
                )
        if (
            order.payment_method != RetailPaymentMethod.BANK_TRANSFER.value
            or order.payment_status != RetailPaymentStatus.UNPAID.value
            or order.status == RetailOrderStatus.CANCELLED.value
        ):
            raise RetailOrderError(
                status_code=404,
                code="VIETQR_UNAVAILABLE",
                message_key="orders.errors.vietqr_unavailable",
            )
        workshop = self._orders.load_workshops_by_ids([order.workshop_id]).get(order.workshop_id)
        if (
            workshop is None
            or not workshop.bank_bin
            or not workshop.bank_account_number
            or not workshop.bank_account_holder
        ):
            raise RetailOrderError(
                status_code=404,
                code="VIETQR_UNAVAILABLE",
                message_key="orders.errors.vietqr_unavailable",
            )
        return build_vietqr_png(
            workshop.bank_bin,
            workshop.bank_account_number,
            order.total_vnd,
            order.order_code,
        )

    def buyer_cancel_order(
        self,
        order_code: str,
        buyer: AuthenticatedUser,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RetailOrderSummary:
        order = self._orders.get_by_code_for_update(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if order.buyer_user_id != buyer.id:
            raise RetailOrderError(
                status_code=403,
                code="FORBIDDEN",
                message_key="auth.errors.forbidden",
            )
        if (
            order.status != RetailOrderStatus.PENDING.value
            or order.payment_status != RetailPaymentStatus.UNPAID.value
        ):
            raise RetailOrderError(
                status_code=409,
                code="CANCEL_NOT_ALLOWED",
                message_key="orders.errors.cancel_not_allowed",
            )
        order.status = RetailOrderStatus.CANCELLED.value
        self._restore_order_stock(order)
        self._audit.record(
            action=AuditAction.ORDER_CANCELLED.value,
            actor_user_id=buyer.id,
            actor_email=buyer.email,
            target_type="retail_order",
            target_id=str(order.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"order_code": order.order_code, "by_role": "buyer"},
            commit=False,
        )
        self._orders.commit()
        return self._serialize_one(order, lang=lang)

    def list_artisan_orders(
        self,
        artisan: AuthenticatedUser,
        *,
        status: str | None = None,
        lang: str = DEFAULT_LANG,
    ) -> list[RetailOrderSummary]:
        workshop = self._require_artisan_workshop(artisan)
        normalized = status if status in _VALID_STATUSES else None
        orders = self._orders.list_by_workshop(workshop.id, status=normalized)
        return self._serialize_orders(orders, lang=lang, include_vietqr=True)

    def artisan_confirm_payment(
        self,
        order_code: str,
        artisan: AuthenticatedUser,
        payload: RetailOrderConfirmPaymentInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RetailOrderSummary:
        workshop = self._require_artisan_workshop(artisan)
        order = self._orders.get_by_code_for_update(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if order.workshop_id != workshop.id:
            raise RetailOrderError(
                status_code=403,
                code="FORBIDDEN",
                message_key="auth.errors.forbidden",
            )
        reference = _clean_line(payload.payment_reference, max_length=120)
        if len(reference) < 3 or len(reference) > 120:
            raise RetailOrderError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors={"payment_reference": "orders.errors.payment_reference_invalid"},
            )
        if order.status == RetailOrderStatus.CANCELLED.value:
            raise RetailOrderError(
                status_code=409,
                code="INVALID_STATUS",
                message_key="orders.errors.invalid_status_transition",
            )
        if order.payment_status == RetailPaymentStatus.PAID.value:
            raise RetailOrderError(
                status_code=409,
                code="ALREADY_PAID",
                message_key="orders.errors.already_paid",
            )
        if self._orders.payment_reference_exists(reference, exclude_order_id=order.id):
            raise RetailOrderError(
                status_code=409,
                code="PAYMENT_REFERENCE_DUPLICATE",
                message_key="orders.errors.payment_reference_duplicate",
            )

        order.payment_reference = reference
        order.payment_status = RetailPaymentStatus.PAID.value
        order.paid_at = self._clock()
        if (
            order.payment_method == RetailPaymentMethod.BANK_TRANSFER.value
            and order.status == RetailOrderStatus.PENDING.value
        ):
            order.status = RetailOrderStatus.CONFIRMED.value

        self._audit.record(
            action=AuditAction.ORDER_PAYMENT_CONFIRMED.value,
            actor_user_id=artisan.id,
            actor_email=artisan.email,
            target_type="retail_order",
            target_id=str(order.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"order_code": order.order_code, "payment_reference": reference},
            commit=False,
        )
        try:
            self._orders.commit()
        except IntegrityError as exc:
            self._orders.rollback()
            raise RetailOrderError(
                status_code=409,
                code="PAYMENT_REFERENCE_DUPLICATE",
                message_key="orders.errors.payment_reference_duplicate",
            ) from exc
        return self._serialize_one(order, lang=lang)

    def artisan_update_status(
        self,
        order_code: str,
        artisan: AuthenticatedUser,
        payload: RetailOrderStatusUpdateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RetailOrderSummary:
        workshop = self._require_artisan_workshop(artisan)
        order = self._orders.get_by_code_for_update(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if order.workshop_id != workshop.id:
            raise RetailOrderError(
                status_code=403,
                code="FORBIDDEN",
                message_key="auth.errors.forbidden",
            )
        next_status = (payload.status or "").strip()
        if next_status not in _VALID_STATUSES:
            raise RetailOrderError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors={"status": "orders.errors.invalid_status_transition"},
            )

        if next_status == RetailOrderStatus.CANCELLED.value:
            if order.payment_status != RetailPaymentStatus.UNPAID.value or order.status in {
                RetailOrderStatus.DELIVERED.value,
                RetailOrderStatus.CANCELLED.value,
            }:
                raise RetailOrderError(
                    status_code=409,
                    code="CANCEL_NOT_ALLOWED",
                    message_key="orders.errors.cancel_not_allowed",
                )
            reason = _clean_line(payload.cancel_reason, max_length=300) or None
            order.status = RetailOrderStatus.CANCELLED.value
            order.cancel_reason = reason
            self._restore_order_stock(order)
            action = AuditAction.ORDER_CANCELLED.value
        else:
            expected_next = _ALLOWED_ARTISAN_TRANSITIONS.get(order.status)
            if next_status != expected_next:
                raise RetailOrderError(
                    status_code=409,
                    code="INVALID_STATUS_TRANSITION",
                    message_key="orders.errors.invalid_status_transition",
                )
            if (
                order.status == RetailOrderStatus.PENDING.value
                and next_status == RetailOrderStatus.CONFIRMED.value
                and order.payment_method == RetailPaymentMethod.BANK_TRANSFER.value
                and order.payment_status != RetailPaymentStatus.PAID.value
            ):
                raise RetailOrderError(
                    status_code=409,
                    code="PAYMENT_REQUIRED_BEFORE_CONFIRM",
                    message_key="orders.errors.payment_required_before_confirm",
                )
            order.status = next_status
            action = AuditAction.ORDER_STATUS_CHANGED.value

        self._audit.record(
            action=action,
            actor_user_id=artisan.id,
            actor_email=artisan.email,
            target_type="retail_order",
            target_id=str(order.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"order_code": order.order_code, "status": order.status},
            commit=False,
        )
        self._orders.commit()
        return self._serialize_one(order, lang=lang)

    def artisan_link_item_batch(
        self,
        order_code: str,
        item_id: uuid.UUID,
        artisan: AuthenticatedUser,
        payload: RetailOrderBatchLinkInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RetailOrderSummary:
        workshop = self._require_artisan_workshop(artisan)
        order = self._orders.get_by_code_for_update(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if order.workshop_id != workshop.id:
            raise RetailOrderError(
                status_code=403,
                code="FORBIDDEN",
                message_key="auth.errors.forbidden",
            )
        item = self._orders.get_item_for_order(order.id, item_id)
        if item is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_ITEM_NOT_FOUND",
                message_key="orders.errors.not_found",
            )

        linked_batch_code: str | None = None
        raw_batch_id = (payload.batch_id or "").strip()
        if not raw_batch_id:
            item.batch_id = None
        else:
            try:
                batch_uuid = uuid.UUID(raw_batch_id)
            except ValueError as exc:
                raise RetailOrderError(
                    status_code=422,
                    code="VALIDATION_ERROR",
                    message_key="auth.errors.validation_failed",
                    field_errors={"batch_id": "orders.errors.batch_invalid"},
                ) from exc
            batch = self._batches.get_by_id(batch_uuid)
            if batch is None:
                raise RetailOrderError(
                    status_code=404,
                    code="BATCH_NOT_FOUND",
                    message_key="orders.errors.batch_invalid",
                )
            if batch.workshop_id != workshop.id:
                raise RetailOrderError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="orders.errors.batch_forbidden",
                )
            item.batch_id = batch.id
            linked_batch_code = batch.batch_code

        self._audit.record(
            action=AuditAction.ORDER_BATCH_LINKED.value,
            actor_user_id=artisan.id,
            actor_email=artisan.email,
            target_type="retail_order",
            target_id=str(order.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "order_code": order.order_code,
                "item_id": str(item.id),
                "batch_code": linked_batch_code,
            },
            commit=False,
        )
        self._orders.commit()
        return self._serialize_one(order, lang=lang)

    def list_admin_orders(
        self,
        *,
        status: str | None = None,
        lang: str = DEFAULT_LANG,
    ) -> list[RetailOrderSummary]:
        normalized = status if status in _VALID_STATUSES else None
        orders = self._orders.list_all(status=normalized)
        return self._serialize_orders(orders, lang=lang, include_vietqr=True)

    def admin_cancel_order(
        self,
        order_code: str,
        admin: AuthenticatedUser,
        payload: RetailOrderAdminCancelInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> RetailOrderSummary:
        reason = _clean_line(payload.cancel_reason, max_length=300)
        if len(reason) < 3:
            raise RetailOrderError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors={"cancel_reason": "orders.errors.cancel_reason_required"},
            )
        order = self._orders.get_by_code_for_update(order_code)
        if order is None:
            raise RetailOrderError(
                status_code=404,
                code="ORDER_NOT_FOUND",
                message_key="orders.errors.not_found",
            )
        if order.status in {RetailOrderStatus.DELIVERED.value, RetailOrderStatus.CANCELLED.value}:
            raise RetailOrderError(
                status_code=409,
                code="CANCEL_NOT_ALLOWED",
                message_key="orders.errors.cancel_not_allowed",
            )
        order.status = RetailOrderStatus.CANCELLED.value
        order.cancel_reason = reason
        self._restore_order_stock(order)
        self._audit.record(
            action=AuditAction.ORDER_CANCELLED.value,
            actor_user_id=admin.id,
            actor_email=admin.email,
            target_type="retail_order",
            target_id=str(order.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"order_code": order.order_code, "by_role": "admin", "reason": reason},
            commit=False,
        )
        self._orders.commit()
        return self._serialize_one(order, lang=lang)
