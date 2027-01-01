"""Read-only cart preview service recomputing prices, stock, and per-workshop shipping."""

from __future__ import annotations

import uuid
from urllib.parse import quote

from pydantic import BaseModel, Field

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_currency
from app.models.product import Product
from app.repositories.media_repository import MediaRepository
from app.repositories.product_repository import ProductRepository
from app.services.public_workshop_service import _media_url

SHIPPING_FEE_VND = 30_000
FREESHIP_THRESHOLD_VND = 1_000_000
MAX_CART_ITEMS = 50


class CartPreviewItemInput(BaseModel):
    """Single product line submitted by the browser cart drawer."""

    product_id: str
    quantity: int = Field(ge=1, le=100_000)


class CartPreviewRequest(BaseModel):
    """Request body accepted by POST /api/cart/preview."""

    items: list[CartPreviewItemInput] = Field(default_factory=list, max_length=MAX_CART_ITEMS)


class CartWarningItem(BaseModel):
    """Warning describing an unavailable, out-of-stock, or RFQ-only cart item."""

    product_id: str
    product_name: str | None = None
    warning: str
    requested_quantity: int
    available_quantity: int = 0


class CartLineItem(BaseModel):
    """Synchronized cart line item grouped under its owning verified workshop."""

    product_id: str
    slug: str
    name: str
    url: str
    thumb_url: str | None
    unit_price_vnd: int
    unit_price_formatted: str
    quantity: int
    line_total_vnd: int
    line_total_formatted: str
    stock_quantity: int
    sale_enabled: bool
    warning: str | None = None


class CartWorkshopGroup(BaseModel):
    """Items and shipping summary for a single verified Bát Tràng workshop."""

    workshop_id: str
    workshop_slug: str
    workshop_name: str
    workshop_url: str
    supports_vietqr: bool
    items: list[CartLineItem]
    subtotal_vnd: int
    subtotal_formatted: str
    shipping_fee_vnd: int
    shipping_fee_formatted: str
    freeship_remaining_vnd: int
    freeship_remaining_formatted: str
    freeship_progress_pct: int
    total_vnd: int
    total_formatted: str


class CartPreviewPayload(BaseModel):
    """Authoritative server-computed cart preview returned by POST /api/cart/preview."""

    groups: list[CartWorkshopGroup]
    warnings: list[CartWarningItem]
    total_items_count: int
    grand_subtotal_vnd: int
    grand_subtotal_formatted: str
    grand_shipping_vnd: int
    grand_shipping_formatted: str
    grand_total_vnd: int
    grand_total_formatted: str
    rfq_prefill_url: str


def _compute_shipping_fee(subtotal_vnd: int) -> int:
    if subtotal_vnd <= 0 or subtotal_vnd >= FREESHIP_THRESHOLD_VND:
        return 0
    return SHIPPING_FEE_VND


def _resolve_thumb_id(product: Product) -> uuid.UUID | None:
    if product.cover_media_id is not None:
        return product.cover_media_id
    if product.media_items:
        return product.media_items[0].media_asset_id
    return None


class CartService:
    """Recompute cart line prices, stock availability, and per-workshop shipping from DB."""

    def __init__(
        self,
        *,
        product_repository: ProductRepository,
        media_repository: MediaRepository,
    ) -> None:
        self._products = product_repository
        self._media = media_repository

    def preview_cart(
        self,
        items: list[CartPreviewItemInput],
        *,
        lang: str = DEFAULT_LANG,
    ) -> CartPreviewPayload:
        resolved_lang = normalize_lang(lang)
        # Merge duplicate product_ids (normalizing UUID casing) preserving first-seen order.
        merged: dict[str, int] = {}
        uuid_by_key: dict[str, uuid.UUID] = {}
        for entry in items:
            raw_id = entry.product_id.strip()
            if not raw_id:
                continue
            try:
                parsed_uuid = uuid.UUID(raw_id)
                key = str(parsed_uuid)
                uuid_by_key[key] = parsed_uuid
            except ValueError:
                key = raw_id
            merged[key] = merged.get(key, 0) + entry.quantity

        rows = self._products.list_by_ids_with_workshop_and_category(
            list(dict.fromkeys(uuid_by_key.values()))
        )
        by_id = {prod.id: (prod, ws, cat) for prod, ws, cat in rows}

        thumb_ids = [
            tid
            for prod, ws, _cat in rows
            if prod.is_published and ws.is_verified and ws.is_active
            if (tid := _resolve_thumb_id(prod)) is not None
        ]
        assets_by_id = {
            asset.id: asset
            for asset in self._media.get_assets_by_ids(list(dict.fromkeys(thumb_ids)))
        }

        warnings: list[CartWarningItem] = []
        grouped_lines: dict[uuid.UUID, list[CartLineItem]] = {}
        grouped_workshops: dict[uuid.UUID, tuple[str, str, bool]] = {}
        rfq_pairs: list[str] = []

        for raw_id, qty in merged.items():
            parsed_id = uuid_by_key.get(raw_id)
            row = by_id.get(parsed_id) if parsed_id is not None else None
            if row is None:
                warnings.append(
                    CartWarningItem(
                        product_id=raw_id,
                        warning="unavailable",
                        requested_quantity=qty,
                    )
                )
                continue

            prod, ws, _cat = row
            prod_name = localized_field(prod, "name", resolved_lang)
            if not prod.is_published or not ws.is_verified or not ws.is_active:
                warnings.append(
                    CartWarningItem(
                        product_id=str(prod.id),
                        product_name=prod_name,
                        warning="unavailable",
                        requested_quantity=qty,
                    )
                )
                continue

            rfq_pairs.append(f"{prod.id}:{qty}")
            item_warning: str | None = None
            if not prod.sale_enabled:
                item_warning = "sale_disabled"
                warnings.append(
                    CartWarningItem(
                        product_id=str(prod.id),
                        product_name=prod_name,
                        warning="sale_disabled",
                        requested_quantity=qty,
                        available_quantity=prod.stock_quantity,
                    )
                )
            elif qty > prod.stock_quantity:
                item_warning = "insufficient_stock"
                warnings.append(
                    CartWarningItem(
                        product_id=str(prod.id),
                        product_name=prod_name,
                        warning="insufficient_stock",
                        requested_quantity=qty,
                        available_quantity=prod.stock_quantity,
                    )
                )

            cover_id = _resolve_thumb_id(prod)
            asset = assets_by_id.get(cover_id) if cover_id is not None else None
            # Only sellable items with sufficient quantity contribute to retail subtotal.
            line_total = (
                prod.price_vnd * qty if prod.sale_enabled and qty <= prod.stock_quantity else 0
            )
            line = CartLineItem(
                product_id=str(prod.id),
                slug=prod.slug,
                name=prod_name,
                url=f"/san-pham/{prod.slug}",
                thumb_url=_media_url(asset.thumb_path) if asset is not None else None,
                unit_price_vnd=prod.price_vnd,
                unit_price_formatted=format_currency(prod.price_vnd, resolved_lang),
                quantity=qty,
                line_total_vnd=line_total,
                line_total_formatted=format_currency(line_total, resolved_lang),
                stock_quantity=prod.stock_quantity,
                sale_enabled=prod.sale_enabled,
                warning=item_warning,
            )
            grouped_lines.setdefault(ws.id, []).append(line)
            grouped_workshops[ws.id] = (
                ws.slug,
                localized_field(ws, "name", resolved_lang),
                ws.supports_vietqr,
            )

        groups: list[CartWorkshopGroup] = []
        grand_subtotal = 0
        grand_shipping = 0
        total_items_count = 0

        for ws_id, lines in grouped_lines.items():
            ws_slug, ws_name, supports_vietqr = grouped_workshops[ws_id]
            subtotal = sum(line.line_total_vnd for line in lines)
            shipping = _compute_shipping_fee(subtotal)
            total = subtotal + shipping
            remaining = max(0, FREESHIP_THRESHOLD_VND - subtotal) if subtotal > 0 else 0
            progress = (
                100
                if subtotal >= FREESHIP_THRESHOLD_VND
                else int(round(subtotal * 100 / FREESHIP_THRESHOLD_VND))
            )

            grand_subtotal += subtotal
            grand_shipping += shipping
            total_items_count += sum(line.quantity for line in lines)

            groups.append(
                CartWorkshopGroup(
                    workshop_id=str(ws_id),
                    workshop_slug=ws_slug,
                    workshop_name=ws_name,
                    workshop_url=f"/xuong/{ws_slug}",
                    supports_vietqr=supports_vietqr,
                    items=lines,
                    subtotal_vnd=subtotal,
                    subtotal_formatted=format_currency(subtotal, resolved_lang),
                    shipping_fee_vnd=shipping,
                    shipping_fee_formatted=format_currency(shipping, resolved_lang),
                    freeship_remaining_vnd=remaining,
                    freeship_remaining_formatted=format_currency(remaining, resolved_lang),
                    freeship_progress_pct=max(0, min(100, progress)),
                    total_vnd=total,
                    total_formatted=format_currency(total, resolved_lang),
                )
            )

        rfq_prefill_url = (
            f"/yeu-cau-bao-gia/tao?cart_items={quote(','.join(rfq_pairs), safe=',:')}"
            if rfq_pairs
            else "/yeu-cau-bao-gia/tao"
        )
        grand_total = grand_subtotal + grand_shipping
        return CartPreviewPayload(
            groups=groups,
            warnings=warnings,
            total_items_count=total_items_count,
            grand_subtotal_vnd=grand_subtotal,
            grand_subtotal_formatted=format_currency(grand_subtotal, resolved_lang),
            grand_shipping_vnd=grand_shipping,
            grand_shipping_formatted=format_currency(grand_shipping, resolved_lang),
            grand_total_vnd=grand_total,
            grand_total_formatted=format_currency(grand_total, resolved_lang),
            rfq_prefill_url=rfq_prefill_url,
        )
