"""Public read-only service for QR traceability landing pages (/lo-gom/{batch_code})."""

import re
import uuid
from datetime import date

from pydantic import BaseModel

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_currency, format_date, format_short_date
from app.models.batch import BatchStatus
from app.models.product import Product
from app.repositories.batch_repository import BatchRepository
from app.repositories.media_repository import MediaRepository
from app.services.batch_qr_service import BatchQrService
from app.services.public_product_service import PublicProductItem
from app.services.public_workshop_service import (
    PublicMediaPhoto,
    to_public_media_image,
    to_public_media_photo,
)


def _resolve_product_cover_id(product: Product) -> uuid.UUID | None:
    if product.cover_media_id is not None:
        return product.cover_media_id
    if product.media_items:
        return product.media_items[0].media_asset_id
    return None


class BatchLookup(BaseModel):
    exists: bool
    batch_code: str | None = None
    trace_url: str | None = None
    title: str | None = None


class FeaturedBatch(BaseModel):
    batch_code: str
    title: str
    workshop_name: str
    photo: PublicMediaPhoto | None


class PublicBatchWorkshop(BaseModel):
    """Publicly safe verified workshop summary rendered on /lo-gom/{batch_code}."""

    slug: str
    name: str
    tagline: str | None
    artisan_name: str
    is_verified: bool
    is_active: bool


class PublicBatchMilestone(BaseModel):
    """Single numbered crafting timeline step with optional WebP proof photo."""

    step_number: int
    milestone_date: date
    short_date_display: str
    date_display: str
    title: str
    description: str
    photo: PublicMediaPhoto | None


class PublicBatchTraceDetail(BaseModel):
    """Complete public traceability view model for /lo-gom/{batch_code}."""

    batch_code: str
    batch_type: str
    title: str
    quantity: int
    completed_quantity: int
    status: str
    status_label: str
    is_completed: bool
    completed_at: date | None
    completed_at_display: str | None
    qr_url: str
    trace_url: str
    hero_photo: PublicMediaPhoto | None
    workshop: PublicBatchWorkshop
    milestones: list[PublicBatchMilestone]
    products: list[PublicProductItem]


class PublicBatchService:
    """Fetch and localize publicly traceable production batch journeys."""

    def __init__(
        self,
        *,
        batch_repository: BatchRepository,
        media_repository: MediaRepository,
    ) -> None:
        self._batches = batch_repository
        self._media = media_repository

    def featured(self, *, lang: str) -> list[FeaturedBatch]:
        return [
            FeaturedBatch(
                batch_code=batch.batch_code,
                title=localized_field(batch, "title", lang),
                workshop_name=localized_field(workshop, "name", lang),
                photo=to_public_media_photo(asset) if asset else None,
            )
            for batch, workshop, asset in self._batches.latest_completed()
        ]

    def lookup(self, code: str, *, lang: str) -> BatchLookup:
        normalized = code.strip().upper()
        if not re.fullmatch(r"[A-Z0-9-]{3,32}", normalized):
            return BatchLookup(exists=False)
        found = self._batches.get_public_by_batch_code(normalized)
        if found is None:
            return BatchLookup(exists=False)
        batch, _ = found
        return BatchLookup(
            exists=True,
            batch_code=normalized,
            trace_url=BatchQrService.trace_path(normalized),
            title=localized_field(batch, "title", lang),
        )

    def get_batch_by_code(
        self,
        batch_code: str,
        *,
        lang: str = DEFAULT_LANG,
    ) -> PublicBatchTraceDetail | None:
        """Return public traceability detail for a batch code, or None when unavailable."""
        cleaned = batch_code.strip()
        if not BatchQrService.is_safe_batch_code(cleaned):
            return None

        found = self._batches.get_public_by_batch_code(cleaned)
        if found is None:
            return None

        batch, ws = found
        resolved_lang = normalize_lang(lang)
        product_rows = (
            self._batches.list_published_products_for_batch(batch.id) if ws.is_active else []
        )

        ordered_milestones = sorted(
            batch.milestones,
            key=lambda ms: (ms.sort_order, ms.milestone_date, ms.created_at),
        )

        media_ids: list[uuid.UUID] = []
        if batch.hero_media_id is not None:
            media_ids.append(batch.hero_media_id)
        for ms in ordered_milestones:
            if ms.media_asset_id is not None:
                media_ids.append(ms.media_asset_id)
        product_cover_ids: dict[uuid.UUID, uuid.UUID | None] = {}
        for prod, _cat in product_rows:
            cover_id = _resolve_product_cover_id(prod)
            product_cover_ids[prod.id] = cover_id
            if cover_id is not None:
                media_ids.append(cover_id)

        assets_by_id = {
            asset.id: asset
            for asset in self._media.get_assets_by_ids(list(dict.fromkeys(media_ids)))
        }

        hero_asset = (
            assets_by_id.get(batch.hero_media_id) if batch.hero_media_id is not None else None
        )
        if hero_asset is None:
            for prod, _cat in product_rows:
                fallback_id = product_cover_ids.get(prod.id)
                if fallback_id is not None and fallback_id in assets_by_id:
                    hero_asset = assets_by_id[fallback_id]
                    break

        milestones = [
            PublicBatchMilestone(
                step_number=index + 1,
                milestone_date=ms.milestone_date,
                short_date_display=format_short_date(ms.milestone_date, resolved_lang),
                date_display=format_date(ms.milestone_date, resolved_lang),
                title=localized_field(ms, "title", resolved_lang),
                description=localized_field(ms, "description", resolved_lang),
                photo=(
                    to_public_media_photo(assets_by_id[ms.media_asset_id])
                    if ms.media_asset_id is not None and ms.media_asset_id in assets_by_id
                    else None
                ),
            )
            for index, ms in enumerate(ordered_milestones)
        ]

        workshop_name = localized_field(ws, "name", resolved_lang)
        products: list[PublicProductItem] = []
        for prod, cat in product_rows:
            cover_id = product_cover_ids.get(prod.id)
            cover_asset = assets_by_id.get(cover_id) if cover_id is not None else None
            products.append(
                PublicProductItem(
                    slug=prod.slug,
                    name=localized_field(prod, "name", resolved_lang),
                    price_vnd=prod.price_vnd,
                    price_formatted=format_currency(prod.price_vnd, resolved_lang),
                    workshop_name=workshop_name,
                    workshop_slug=ws.slug,
                    category_name=localized_field(cat, "name", resolved_lang),
                    category_slug=cat.slug,
                    glaze_type=prod.glaze_type,
                    glaze_label=translate(
                        f"artisan_products.glazes.{prod.glaze_type}",
                        resolved_lang,
                    ).replace("\u00a0", " "),
                    cover_image=to_public_media_image(cover_asset)
                    if cover_asset is not None
                    else None,
                    url=f"/san-pham/{prod.slug}",
                )
            )

        raw_tagline = localized_field(ws, "tagline", resolved_lang).strip()
        status_label = translate(
            f"artisan_batches.statuses.{batch.status}",
            resolved_lang,
        ).replace("\u00a0", " ")

        return PublicBatchTraceDetail(
            batch_code=batch.batch_code,
            batch_type=batch.batch_type,
            title=localized_field(batch, "title", resolved_lang),
            quantity=batch.quantity,
            completed_quantity=batch.completed_quantity,
            status=batch.status,
            status_label=status_label,
            is_completed=batch.status == BatchStatus.COMPLETED.value,
            completed_at=batch.completed_at,
            completed_at_display=(
                format_date(batch.completed_at, resolved_lang)
                if batch.completed_at is not None
                else None
            ),
            qr_url=BatchQrService.qr_url(batch.batch_code),
            trace_url=BatchQrService.trace_path(batch.batch_code),
            hero_photo=to_public_media_photo(hero_asset) if hero_asset is not None else None,
            workshop=PublicBatchWorkshop(
                slug=ws.slug,
                name=workshop_name,
                tagline=raw_tagline or None,
                artisan_name=ws.artisan_name,
                is_verified=ws.is_verified,
                is_active=ws.is_active,
            ),
            milestones=milestones,
            products=products,
        )
