"""Public read-only service for exploring published Bát Tràng ceramic products."""

import math
import uuid
from dataclasses import dataclass
from urllib.parse import urlencode

from pydantic import BaseModel, Field

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_currency
from app.models.batch import BatchType
from app.models.product import Category, GlazeType, Product
from app.models.workshop import Workshop
from app.repositories.batch_repository import BatchRepository
from app.repositories.media_repository import MediaRepository
from app.repositories.product_repository import ProductRepository, ProductSort
from app.repositories.workshop_repository import WorkshopRepository
from app.services.batch_qr_service import BatchQrService
from app.services.public_workshop_service import (
    PublicMediaImage,
    PublicMediaPhoto,
    to_public_media_image,
    to_public_media_photo,
)


def _plain_glaze_label(glaze_value: str, lang: str) -> str:
    return translate(f"artisan_products.glazes.{glaze_value}", lang).replace("\u00a0", " ")


def _resolve_cover_asset_id(product: Product) -> uuid.UUID | None:
    if product.cover_media_id is not None:
        return product.cover_media_id
    if product.media_items:
        return product.media_items[0].media_asset_id
    return None


class PublicProductItem(BaseModel):
    """Localized public product card returned by GET /api/products and rendered on SSR grids."""

    slug: str
    name: str
    price_vnd: int
    price_formatted: str
    workshop_name: str
    workshop_slug: str
    category_name: str
    category_slug: str
    glaze_type: str
    glaze_label: str
    cover_image: PublicMediaImage | None
    url: str


class PublicProductWorkshopCard(BaseModel):
    """Verified workshop summary embedded on a product detail exhibition page."""

    slug: str
    name: str
    artisan_name: str
    address: str
    opening_hours: str
    is_open_now: bool
    supports_vietqr: bool = False


class PublicProductBatchCard(BaseModel):
    """Linked ProductionBatch QR traceability summary shown on /san-pham/{slug}."""

    batch_code: str
    batch_type: str
    title: str
    status: str
    status_label: str
    qr_url: str
    trace_url: str


class PublicProductDetail(BaseModel):
    """Full localized exhibition detail model rendered on /san-pham/{slug}."""

    id: uuid.UUID
    slug: str
    name: str
    description: str
    price_vnd: int
    price_formatted: str
    sale_enabled: bool = True
    stock_quantity: int = 20
    category_name: str
    category_slug: str
    glaze_type: str
    glaze_label: str
    dimensions: str | None
    photos: list[PublicMediaPhoto]
    workshop: PublicProductWorkshopCard
    rfq_url: str
    related_products: list[PublicProductItem]
    primary_batch: PublicProductBatchCard | None = None
    batches: list[PublicProductBatchCard] = Field(default_factory=list)


@dataclass(frozen=True)
class PublicProductPage:
    """Paginated collection of publicly visible ceramic products."""

    items: list[PublicProductItem]
    page: int
    page_size: int
    total: int
    total_pages: int


@dataclass(frozen=True)
class FilterOption:
    """Localized dropdown option (value + display label) for /kham-pha filters."""

    value: str
    label: str


@dataclass(frozen=True)
class ExploreFilterOptions:
    """Available filter choices rendered on /kham-pha."""

    workshops: list[FilterOption]
    categories: list[FilterOption]
    glazes: list[FilterOption]


class PublicProductService:
    """Query, filter, sort, and localize published products from verified active workshops."""

    def __init__(
        self,
        *,
        product_repository: ProductRepository,
        workshop_repository: WorkshopRepository,
        media_repository: MediaRepository,
        batch_repository: BatchRepository | None = None,
    ) -> None:
        self._products = product_repository
        self._workshops = workshop_repository
        self._media = media_repository
        self._batches = batch_repository

    def _hydrate_product_items(
        self,
        rows: list[tuple[Product, Workshop, Category]],
        *,
        lang: str,
    ) -> list[PublicProductItem]:
        if not rows:
            return []

        cover_ids: list[uuid.UUID] = []
        cover_by_product: dict[uuid.UUID, uuid.UUID] = {}
        for product, _ws, _cat in rows:
            asset_id = _resolve_cover_asset_id(product)
            if asset_id is not None:
                cover_by_product[product.id] = asset_id
                cover_ids.append(asset_id)

        unique_cover_ids = list(dict.fromkeys(cover_ids))
        assets_by_id = {
            asset.id: asset for asset in self._media.get_assets_by_ids(unique_cover_ids)
        }

        items: list[PublicProductItem] = []
        for product, ws, cat in rows:
            cover_id = cover_by_product.get(product.id)
            asset = assets_by_id.get(cover_id) if cover_id is not None else None
            items.append(
                PublicProductItem(
                    slug=product.slug,
                    name=localized_field(product, "name", lang),
                    price_vnd=product.price_vnd,
                    price_formatted=format_currency(product.price_vnd, lang),
                    workshop_name=localized_field(ws, "name", lang),
                    workshop_slug=ws.slug,
                    category_name=localized_field(cat, "name", lang),
                    category_slug=cat.slug,
                    glaze_type=product.glaze_type,
                    glaze_label=_plain_glaze_label(product.glaze_type, lang),
                    cover_image=to_public_media_image(asset) if asset is not None else None,
                    url=f"/san-pham/{product.slug}",
                )
            )
        return items

    def list_featured_products(
        self,
        *,
        lang: str = DEFAULT_LANG,
        limit: int = 8,
    ) -> list[PublicProductItem]:
        """Return localized featured/newest public products for the exhibition homepage."""
        resolved_lang = normalize_lang(lang)
        rows = self._products.list_featured_public_products(limit=limit)
        return self._hydrate_product_items(rows, lang=resolved_lang)

    def list_products(
        self,
        *,
        lang: str = DEFAULT_LANG,
        workshop: str | None = None,
        category: str | None = None,
        glaze: GlazeType | None = None,
        q: str | None = None,
        sort: ProductSort = ProductSort.NEWEST,
        page: int = 1,
        page_size: int = 12,
    ) -> PublicProductPage:
        """List published products of verified active workshops with localized display fields."""
        resolved_lang = normalize_lang(lang)
        safe_page = max(1, page)
        safe_page_size = max(1, min(page_size, 48))

        rows, total = self._products.list_public_products(
            workshop_slug=workshop,
            category_slug=category,
            glaze=glaze,
            q=q,
            sort=sort,
            page=safe_page,
            page_size=safe_page_size,
        )
        items = self._hydrate_product_items(rows, lang=resolved_lang)
        total_pages = max(1, math.ceil(total / safe_page_size)) if total > 0 else 1
        return PublicProductPage(
            items=items,
            page=safe_page,
            page_size=safe_page_size,
            total=total,
            total_pages=total_pages,
        )

    def get_product_by_slug(
        self,
        slug: str,
        *,
        lang: str = DEFAULT_LANG,
    ) -> PublicProductDetail | None:
        """Fetch a single published product of a verified active workshop with photos & related."""
        resolved_lang = normalize_lang(lang)
        row = self._products.get_public_by_slug(slug)
        if row is None:
            return None

        product, ws, cat = row
        ordered_asset_ids: list[uuid.UUID] = []
        if product.cover_media_id is not None:
            ordered_asset_ids.append(product.cover_media_id)
        for media_item in product.media_items:
            if media_item.media_asset_id not in ordered_asset_ids:
                ordered_asset_ids.append(media_item.media_asset_id)

        assets_by_id = {
            asset.id: asset for asset in self._media.get_assets_by_ids(ordered_asset_ids)
        }
        photos = [
            to_public_media_photo(assets_by_id[asset_id])
            for asset_id in ordered_asset_ids
            if asset_id in assets_by_id
        ]

        related_rows = self._products.list_related_public_products(
            product_id=product.id,
            workshop_id=ws.id,
            category_id=cat.id,
            limit=4,
        )
        related_products = self._hydrate_product_items(related_rows, lang=resolved_lang)

        rfq_query = urlencode(
            {
                "product": product.slug,
                "workshop": ws.slug,
                "category": cat.slug,
            }
        )
        dimensions = product.dimensions.strip() if product.dimensions else None

        linked_batches: list[PublicProductBatchCard] = []
        if self._batches is not None:
            raw_batches = self._batches.list_by_product_id(product.id)
            exhibition_batches = [
                b for b in raw_batches if b.batch_type == BatchType.EXHIBITION.value
            ]
            # Prioritize exhibition batches and never expose private rfq_order codes alongside them
            visible_batches = exhibition_batches if exhibition_batches else raw_batches[:1]
            for batch in visible_batches:
                linked_batches.append(
                    PublicProductBatchCard(
                        batch_code=batch.batch_code,
                        batch_type=batch.batch_type,
                        title=localized_field(batch, "title", resolved_lang),
                        status=batch.status,
                        status_label=translate(
                            f"artisan_batches.statuses.{batch.status}",
                            resolved_lang,
                        ).replace("\u00a0", " "),
                        qr_url=BatchQrService.qr_url(batch.batch_code),
                        trace_url=BatchQrService.trace_path(batch.batch_code),
                    )
                )

        return PublicProductDetail(
            id=product.id,
            slug=product.slug,
            name=localized_field(product, "name", resolved_lang),
            description=localized_field(product, "description", resolved_lang),
            price_vnd=product.price_vnd,
            price_formatted=format_currency(product.price_vnd, resolved_lang),
            sale_enabled=product.sale_enabled,
            stock_quantity=product.stock_quantity,
            category_name=localized_field(cat, "name", resolved_lang),
            category_slug=cat.slug,
            glaze_type=product.glaze_type,
            glaze_label=_plain_glaze_label(product.glaze_type, resolved_lang),
            dimensions=dimensions or None,
            photos=photos,
            workshop=PublicProductWorkshopCard(
                slug=ws.slug,
                name=localized_field(ws, "name", resolved_lang),
                artisan_name=ws.artisan_name,
                address=localized_field(ws, "address", resolved_lang),
                opening_hours=ws.opening_hours,
                is_open_now=ws.is_open_now,
                supports_vietqr=ws.supports_vietqr,
            ),
            rfq_url=f"/yeu-cau-bao-gia/tao?{rfq_query}",
            related_products=related_products,
            primary_batch=linked_batches[0] if linked_batches else None,
            batches=linked_batches,
        )

    def list_public_categories(self, *, lang: str = DEFAULT_LANG) -> list[FilterOption]:
        """Return localized ceramic product categories ordered for exhibition navigation."""
        resolved_lang = normalize_lang(lang)
        return [
            FilterOption(value=cat.slug, label=localized_field(cat, "name", resolved_lang))
            for cat in self._products.list_categories()
        ]

    def list_filter_options(self, *, lang: str = DEFAULT_LANG) -> ExploreFilterOptions:
        """Return localized dropdown options for verified active workshops, categories, glazes."""
        resolved_lang = normalize_lang(lang)
        workshops = [
            FilterOption(value=ws.slug, label=localized_field(ws, "name", resolved_lang))
            for ws in self._workshops.list_active_workshops()
        ]
        categories = self.list_public_categories(lang=resolved_lang)
        glazes = [
            FilterOption(
                value=glaze.value,
                label=_plain_glaze_label(glaze.value, resolved_lang),
            )
            for glaze in GlazeType
        ]
        return ExploreFilterOptions(workshops=workshops, categories=categories, glazes=glazes)
