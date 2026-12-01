"""Public read-only service for exploring published Bát Tràng ceramic products."""

import math
import uuid
from dataclasses import dataclass

from pydantic import BaseModel

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_currency
from app.models.product import GlazeType, Product
from app.repositories.media_repository import MediaRepository
from app.repositories.product_repository import ProductRepository, ProductSort
from app.repositories.workshop_repository import WorkshopRepository
from app.services.public_workshop_service import PublicMediaImage, to_public_media_image


def _plain_glaze_label(glaze_value: str, lang: str) -> str:
    return translate(f"artisan_products.glazes.{glaze_value}", lang).replace("\u00a0", " ")


def _resolve_cover_asset_id(product: Product) -> uuid.UUID | None:
    if product.cover_media_id is not None:
        return product.cover_media_id
    if product.media_items:
        return product.media_items[0].media_asset_id
    return None


class PublicProductItem(BaseModel):
    """Localized public product card returned by GET /api/products and rendered on /kham-pha."""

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
    ) -> None:
        self._products = product_repository
        self._workshops = workshop_repository
        self._media = media_repository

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
            glaze_label = _plain_glaze_label(product.glaze_type, resolved_lang)
            items.append(
                PublicProductItem(
                    slug=product.slug,
                    name=localized_field(product, "name", resolved_lang),
                    price_vnd=product.price_vnd,
                    price_formatted=format_currency(product.price_vnd, resolved_lang),
                    workshop_name=localized_field(ws, "name", resolved_lang),
                    workshop_slug=ws.slug,
                    category_name=localized_field(cat, "name", resolved_lang),
                    category_slug=cat.slug,
                    glaze_type=product.glaze_type,
                    glaze_label=glaze_label,
                    cover_image=to_public_media_image(asset) if asset is not None else None,
                    url=f"/san-pham/{product.slug}",
                )
            )

        total_pages = max(1, math.ceil(total / safe_page_size)) if total > 0 else 1
        return PublicProductPage(
            items=items,
            page=safe_page,
            page_size=safe_page_size,
            total=total,
            total_pages=total_pages,
        )

    def list_filter_options(self, *, lang: str = DEFAULT_LANG) -> ExploreFilterOptions:
        """Return localized dropdown options for verified active workshops, categories, glazes."""
        resolved_lang = normalize_lang(lang)
        workshops = [
            FilterOption(value=ws.slug, label=localized_field(ws, "name", resolved_lang))
            for ws in self._workshops.list_active_workshops()
        ]
        categories = [
            FilterOption(value=cat.slug, label=localized_field(cat, "name", resolved_lang))
            for cat in self._products.list_categories()
        ]
        glazes = [
            FilterOption(
                value=glaze.value,
                label=_plain_glaze_label(glaze.value, resolved_lang),
            )
            for glaze in GlazeType
        ]
        return ExploreFilterOptions(workshops=workshops, categories=categories, glazes=glazes)
