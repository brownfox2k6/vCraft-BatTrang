"""Domain service for Artisan Workspace ceramic product CRUD with ownership and media guards."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.core.slugs import generate_unique_slug
from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import localized_field
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.workshop import Workshop
from app.repositories.media_repository import MediaRepository
from app.repositories.product_repository import ProductRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.guards import require_owner_or_admin
from app.services.artisan_workshop_service import ArtisanMediaItem
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser

_VALID_GLAZE_TYPES: frozenset[str] = frozenset(item.value for item in GlazeType)
_MAX_PRICE_VND = 10_000_000_000
_MAX_STOCK_QUANTITY = 100_000
_DEFAULT_STOCK_QUANTITY = 20
_MAX_MEDIA_PER_PRODUCT = 10


def _media_url(relative_path: str) -> str:
    return f"/media/{relative_path.lstrip('/')}"


def _to_media_item(asset: MediaAsset) -> ArtisanMediaItem:
    return ArtisanMediaItem(
        id=asset.id,
        category=asset.category,
        width=asset.width,
        height=asset.height,
        thumb_url=_media_url(asset.thumb_path),
        medium_url=_media_url(asset.medium_path),
        large_url=_media_url(asset.large_path),
    )


def _clean_line(raw: str | None, *, max_length: int) -> str:
    if raw is None:
        return ""
    return " ".join(raw.split())[:max_length]


def _clean_optional_line(raw: str | None, *, max_length: int) -> str | None:
    cleaned = _clean_line(raw, max_length=max_length)
    return cleaned or None


def _clean_multiline(raw: str | None, *, max_length: int = 5000) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    return cleaned[:max_length] if cleaned else None


def _parse_positive_price(raw: int | str | None) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    else:
        cleaned = str(raw).strip().replace(".", "").replace(",", "").replace(" ", "")
        if not cleaned or not cleaned.isdigit():
            return None
        value = int(cleaned)
    if value <= 0 or value > _MAX_PRICE_VND:
        return None
    return value


def _parse_stock_quantity(raw: int | str | None) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    else:
        cleaned = str(raw).strip()
        if not cleaned or not cleaned.isdigit():
            return None
        value = int(cleaned)
    if value < 0 or value > _MAX_STOCK_QUANTITY:
        return None
    return value


def _parse_uuid_list(raw_ids: list[str] | None) -> list[uuid.UUID] | None:
    if raw_ids is None:
        return None
    parsed: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for raw in raw_ids:
        try:
            uid = uuid.UUID(str(raw).strip())
        except (ValueError, AttributeError):
            return None
        if uid not in seen:
            seen.add(uid)
            parsed.append(uid)
    return parsed


def _parse_optional_uuid(raw: str | None) -> uuid.UUID | None:
    if raw is None or not str(raw).strip():
        return None
    return uuid.UUID(str(raw).strip())


class ArtisanProductItem(BaseModel):
    """Serialized ceramic product returned to its verified Artisan owner."""

    id: uuid.UUID
    workshop_id: uuid.UUID
    category_id: uuid.UUID
    category_slug: str
    category_name: str
    slug: str
    name_vi: str
    name_en: str | None
    description_vi: str
    description_en: str | None
    glaze_type: str
    price_vnd: int
    dimensions: str | None
    cover_media_id: uuid.UUID | None
    is_published: bool
    is_featured: bool
    sale_enabled: bool = True
    stock_quantity: int = _DEFAULT_STOCK_QUANTITY
    media: list[ArtisanMediaItem]
    created_at: datetime
    updated_at: datetime


class ArtisanProductCreateInput(BaseModel):
    """Payload accepted by POST /api/artisan/products (ignores client workshop_id/slug)."""

    model_config = ConfigDict(extra="ignore")

    category_id: str
    name_vi: str
    name_en: str | None = None
    description_vi: str
    description_en: str | None = None
    glaze_type: str
    price_vnd: int | str
    dimensions: str | None = None
    is_published: bool = True
    sale_enabled: bool = True
    stock_quantity: int | str = _DEFAULT_STOCK_QUANTITY
    media_ids: list[str] = Field(default_factory=list)
    cover_media_id: str | None = None


class ArtisanProductUpdateInput(BaseModel):
    """Partial update payload accepted by PATCH /api/artisan/products/{product_id}."""

    model_config = ConfigDict(extra="ignore")

    category_id: str | None = None
    name_vi: str | None = None
    name_en: str | None = None
    description_vi: str | None = None
    description_en: str | None = None
    glaze_type: str | None = None
    price_vnd: int | str | None = None
    dimensions: str | None = None
    is_published: bool | None = None
    sale_enabled: bool | None = None
    stock_quantity: int | str | None = None
    media_ids: list[str] | None = None
    cover_media_id: str | None = None


class ArtisanProductError(Exception):
    """Typed Artisan product service error carrying HTTP status, code, and i18n keys."""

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


class ArtisanProductService:
    """Service managing Artisan ceramic product CRUD with strict ownership isolation."""

    def __init__(
        self,
        *,
        product_repository: ProductRepository,
        workshop_repository: WorkshopRepository,
        media_repository: MediaRepository,
        audit_service: AuditService,
        max_media_per_product: int = _MAX_MEDIA_PER_PRODUCT,
    ) -> None:
        self._products = product_repository
        self._workshops = workshop_repository
        self._media = media_repository
        self._audit = audit_service
        self._max_media = max(1, max_media_per_product)

    def _require_artisan_workshop(self, current_user: AuthenticatedUser) -> Workshop:
        workshop = self._workshops.get_by_owner_user_id(current_user.id)
        if workshop is None:
            raise ArtisanProductError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        if not workshop.is_verified or not workshop.is_active:
            raise ArtisanProductError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )
        return workshop

    def _validate_media_ids(
        self,
        *,
        owner_user_id: uuid.UUID,
        media_uuids: list[uuid.UUID] | None,
        cover_uuid: uuid.UUID | None,
        field_errors: dict[str, str],
    ) -> None:
        all_ids: list[uuid.UUID] = []
        if media_uuids:
            all_ids.extend(media_uuids)
        if cover_uuid is not None:
            all_ids.append(cover_uuid)
        if not all_ids:
            return

        unique_ids = list(dict.fromkeys(all_ids))
        assets_by_id = {asset.id: asset for asset in self._media.get_assets_by_ids(unique_ids)}

        for uid in media_uuids or []:
            asset = assets_by_id.get(uid)
            if asset is None:
                field_errors["media_ids"] = "artisan_products.errors.media_invalid"
                return
            if asset.owner_user_id != owner_user_id:
                raise ArtisanProductError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="artisan_products.errors.media_forbidden",
                )
            if asset.category != MediaCategory.PRODUCT.value:
                field_errors["media_ids"] = "artisan_products.errors.media_invalid"
                return

        if cover_uuid is not None:
            cover_asset = assets_by_id.get(cover_uuid)
            if cover_asset is None:
                field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"
                return
            if cover_asset.owner_user_id != owner_user_id:
                raise ArtisanProductError(
                    status_code=403,
                    code="FORBIDDEN",
                    message_key="artisan_products.errors.media_forbidden",
                )
            if cover_asset.category != MediaCategory.PRODUCT.value:
                field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"

    def _serialize_products(
        self,
        products: list[Product],
        *,
        lang: str,
    ) -> list[ArtisanProductItem]:
        resolved_lang = normalize_lang(lang)
        categories_by_id: dict[uuid.UUID, Category] = {
            cat.id: cat for cat in self._products.list_categories()
        }
        all_asset_ids: list[uuid.UUID] = []
        for product in products:
            if product.cover_media_id is not None:
                all_asset_ids.append(product.cover_media_id)
            for item in product.media_items:
                all_asset_ids.append(item.media_asset_id)

        assets_by_id = {
            asset.id: asset
            for asset in self._media.get_assets_by_ids(list(dict.fromkeys(all_asset_ids)))
        }

        serialized: list[ArtisanProductItem] = []
        for product in products:
            cat = categories_by_id.get(product.category_id)
            ordered_media = sorted(product.media_items, key=lambda m: (m.sort_order, m.created_at))
            media_list = [
                _to_media_item(assets_by_id[m.media_asset_id])
                for m in ordered_media
                if m.media_asset_id in assets_by_id
            ]
            serialized.append(
                ArtisanProductItem(
                    id=product.id,
                    workshop_id=product.workshop_id,
                    category_id=product.category_id,
                    category_slug=cat.slug if cat else "",
                    category_name=localized_field(cat, "name", resolved_lang) if cat else "",
                    slug=product.slug,
                    name_vi=product.name_vi,
                    name_en=product.name_en,
                    description_vi=product.description_vi,
                    description_en=product.description_en,
                    glaze_type=product.glaze_type,
                    price_vnd=product.price_vnd,
                    dimensions=product.dimensions,
                    cover_media_id=product.cover_media_id,
                    is_published=product.is_published,
                    is_featured=product.is_featured,
                    sale_enabled=product.sale_enabled,
                    stock_quantity=product.stock_quantity,
                    media=media_list,
                    created_at=product.created_at,
                    updated_at=product.updated_at,
                )
            )
        return serialized

    def _serialize_one(
        self,
        product: Product,
        media_items: list[ProductMedia],
        *,
        lang: str,
    ) -> ArtisanProductItem:
        product.media_items = media_items
        return self._serialize_products([product], lang=lang)[0]

    def list_products_for_user(
        self,
        current_user: AuthenticatedUser,
        *,
        lang: str = DEFAULT_LANG,
    ) -> list[ArtisanProductItem]:
        """List all ceramic products belonging to the authenticated Artisan's workshop."""
        workshop = self._require_artisan_workshop(current_user)
        products = self._products.list_by_workshop_id(workshop.id)
        return self._serialize_products(products, lang=lang)

    def create_product_for_user(
        self,
        current_user: AuthenticatedUser,
        payload: ArtisanProductCreateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanProductItem:
        """Create a new ceramic product owned by the authenticated Artisan's workshop."""
        workshop = self._require_artisan_workshop(current_user)
        field_errors: dict[str, str] = {}

        category_uuid: uuid.UUID | None = None
        try:
            category_uuid = uuid.UUID(payload.category_id.strip())
        except (ValueError, AttributeError):
            field_errors["category_id"] = "artisan_products.errors.category_invalid"
        else:
            if self._products.get_category_by_id(category_uuid) is None:
                field_errors["category_id"] = "artisan_products.errors.category_invalid"

        name_vi = _clean_line(payload.name_vi, max_length=240)
        if len(name_vi) < 2 or len(name_vi) > 200:
            field_errors["name_vi"] = "artisan_products.errors.name_vi_invalid"

        description_vi = (payload.description_vi or "").strip()
        if len(description_vi) < 10 or len(description_vi) > 5000:
            field_errors["description_vi"] = "artisan_products.errors.description_vi_invalid"

        glaze_type = (payload.glaze_type or "").strip()
        if glaze_type not in _VALID_GLAZE_TYPES:
            field_errors["glaze_type"] = "artisan_products.errors.glaze_invalid"

        price_vnd = _parse_positive_price(payload.price_vnd)
        if price_vnd is None:
            field_errors["price_vnd"] = "artisan_products.errors.price_invalid"

        stock_quantity = _parse_stock_quantity(payload.stock_quantity)
        if stock_quantity is None:
            field_errors["stock_quantity"] = "artisan_products.errors.stock_invalid"

        media_uuids = _parse_uuid_list(payload.media_ids)
        if media_uuids is None or len(media_uuids) > self._max_media:
            field_errors["media_ids"] = "artisan_products.errors.media_invalid"
            media_uuids = []

        parsed_cover_uuid: uuid.UUID | None = None
        if payload.cover_media_id is not None and str(payload.cover_media_id).strip():
            try:
                parsed_cover_uuid = _parse_optional_uuid(payload.cover_media_id)
            except ValueError:
                field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"

        self._validate_media_ids(
            owner_user_id=workshop.owner_user_id,
            media_uuids=media_uuids,
            cover_uuid=parsed_cover_uuid,
            field_errors=field_errors,
        )

        if (
            parsed_cover_uuid is not None
            and "cover_media_id" not in field_errors
            and parsed_cover_uuid not in media_uuids
        ):
            field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"

        if field_errors or category_uuid is None or price_vnd is None or stock_quantity is None:
            raise ArtisanProductError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        effective_cover = parsed_cover_uuid or (media_uuids[0] if media_uuids else None)
        slug = generate_unique_slug(
            name_vi,
            self._products.slug_exists,
            fallback="tac-pham-gom",
            max_length=180,
        )

        product = Product(
            workshop_id=workshop.id,
            category_id=category_uuid,
            slug=slug,
            name_vi=name_vi,
            name_en=_clean_optional_line(payload.name_en, max_length=200),
            description_vi=description_vi,
            description_en=_clean_multiline(payload.description_en),
            glaze_type=glaze_type,
            price_vnd=price_vnd,
            dimensions=_clean_optional_line(payload.dimensions, max_length=120),
            cover_media_id=effective_cover,
            is_published=bool(payload.is_published),
            is_featured=False,
            sale_enabled=bool(payload.sale_enabled),
            stock_quantity=stock_quantity,
        )
        self._products.create_product(product)
        media_items = self._products.replace_media_items(
            product_id=product.id,
            media_asset_ids=media_uuids,
        )
        self._audit.record(
            action=AuditAction.PRODUCT_CREATED.value,
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            target_type="product",
            target_id=str(product.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": product.slug, "workshop_id": str(workshop.id)},
            commit=False,
        )
        self._products.commit()
        return self._serialize_one(product, media_items, lang=lang)

    def _load_owned_product_for_update(
        self,
        product_id: uuid.UUID,
        current_user: AuthenticatedUser,
    ) -> tuple[Product, Workshop]:
        product = self._products.get_by_id_for_update(product_id)
        if product is None:
            raise ArtisanProductError(
                status_code=404,
                code="PRODUCT_NOT_FOUND",
                message_key="artisan_products.errors.product_not_found",
            )
        owner_workshop = self._workshops.get_by_id_for_update(product.workshop_id)
        if owner_workshop is None:
            raise ArtisanProductError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        require_owner_or_admin(owner_workshop.owner_user_id, current_user, api=True)
        if not owner_workshop.is_verified or not owner_workshop.is_active:
            raise ArtisanProductError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )
        return product, owner_workshop

    def update_product_by_id(
        self,
        product_id: uuid.UUID,
        current_user: AuthenticatedUser,
        payload: ArtisanProductUpdateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanProductItem:
        """Update a ceramic product after verifying workshop ownership and media ownership."""
        product, owner_workshop = self._load_owned_product_for_update(product_id, current_user)
        fields = payload.model_fields_set
        field_errors: dict[str, str] = {}

        next_category_id = product.category_id
        if "category_id" in fields:
            try:
                parsed_cat = uuid.UUID((payload.category_id or "").strip())
            except ValueError:
                field_errors["category_id"] = "artisan_products.errors.category_invalid"
            else:
                if self._products.get_category_by_id(parsed_cat) is None:
                    field_errors["category_id"] = "artisan_products.errors.category_invalid"
                else:
                    next_category_id = parsed_cat

        next_name_vi = product.name_vi
        if "name_vi" in fields:
            cleaned_name = _clean_line(payload.name_vi, max_length=240)
            if len(cleaned_name) < 2 or len(cleaned_name) > 200:
                field_errors["name_vi"] = "artisan_products.errors.name_vi_invalid"
            else:
                next_name_vi = cleaned_name

        next_description_vi = product.description_vi
        if "description_vi" in fields:
            cleaned_desc = (payload.description_vi or "").strip()
            if len(cleaned_desc) < 10 or len(cleaned_desc) > 5000:
                field_errors["description_vi"] = "artisan_products.errors.description_vi_invalid"
            else:
                next_description_vi = cleaned_desc

        next_glaze_type = product.glaze_type
        if "glaze_type" in fields:
            cleaned_glaze = (payload.glaze_type or "").strip()
            if cleaned_glaze not in _VALID_GLAZE_TYPES:
                field_errors["glaze_type"] = "artisan_products.errors.glaze_invalid"
            else:
                next_glaze_type = cleaned_glaze

        next_price = product.price_vnd
        if "price_vnd" in fields:
            parsed_price = _parse_positive_price(payload.price_vnd)
            if parsed_price is None:
                field_errors["price_vnd"] = "artisan_products.errors.price_invalid"
            else:
                next_price = parsed_price

        next_stock_quantity = product.stock_quantity
        if "stock_quantity" in fields:
            parsed_stock = _parse_stock_quantity(payload.stock_quantity)
            if parsed_stock is None:
                field_errors["stock_quantity"] = "artisan_products.errors.stock_invalid"
            else:
                next_stock_quantity = parsed_stock

        media_uuids: list[uuid.UUID] | None = None
        if "media_ids" in fields:
            media_uuids = _parse_uuid_list(payload.media_ids)
            if media_uuids is None or len(media_uuids) > self._max_media:
                field_errors["media_ids"] = "artisan_products.errors.media_invalid"
                media_uuids = None

        parsed_cover_uuid: uuid.UUID | None = None
        cover_explicitly_set = "cover_media_id" in fields
        if cover_explicitly_set:
            try:
                parsed_cover_uuid = _parse_optional_uuid(payload.cover_media_id)
            except ValueError:
                field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"

        self._validate_media_ids(
            owner_user_id=owner_workshop.owner_user_id,
            media_uuids=media_uuids,
            cover_uuid=parsed_cover_uuid,
            field_errors=field_errors,
        )

        existing_media = self._products.list_media_items(product.id)
        effective_media_ids = (
            media_uuids
            if media_uuids is not None
            else [item.media_asset_id for item in existing_media]
        )

        if (
            cover_explicitly_set
            and parsed_cover_uuid is not None
            and "cover_media_id" not in field_errors
            and parsed_cover_uuid not in effective_media_ids
        ):
            field_errors["cover_media_id"] = "artisan_products.errors.cover_media_invalid"

        if field_errors:
            raise ArtisanProductError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        product.category_id = next_category_id
        product.name_vi = next_name_vi
        product.description_vi = next_description_vi
        product.glaze_type = next_glaze_type
        product.price_vnd = next_price
        product.stock_quantity = next_stock_quantity

        if "name_en" in fields:
            product.name_en = _clean_optional_line(payload.name_en, max_length=200)
        if "description_en" in fields:
            product.description_en = _clean_multiline(payload.description_en)
        if "dimensions" in fields:
            product.dimensions = _clean_optional_line(payload.dimensions, max_length=120)
        if "is_published" in fields and isinstance(payload.is_published, bool):
            product.is_published = payload.is_published
        if "sale_enabled" in fields and isinstance(payload.sale_enabled, bool):
            product.sale_enabled = payload.sale_enabled

        if media_uuids is not None:
            refreshed_media = self._products.replace_media_items(
                product_id=product.id,
                media_asset_ids=media_uuids,
            )
        else:
            refreshed_media = existing_media

        if cover_explicitly_set:
            product.cover_media_id = (
                parsed_cover_uuid
                if parsed_cover_uuid is not None
                else (effective_media_ids[0] if effective_media_ids else None)
            )
        elif product.cover_media_id not in effective_media_ids:
            product.cover_media_id = effective_media_ids[0] if effective_media_ids else None

        self._audit.record(
            action=AuditAction.PRODUCT_UPDATED.value,
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            target_type="product",
            target_id=str(product.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": product.slug, "updated_fields": sorted(fields)},
            commit=False,
        )
        self._products.commit()
        return self._serialize_one(product, refreshed_media, lang=lang)

    def delete_product_by_id(
        self,
        product_id: uuid.UUID,
        current_user: AuthenticatedUser,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> str:
        """Delete an owned ceramic product and return its slug for audit/confirmation."""
        product, owner_workshop = self._load_owned_product_for_update(product_id, current_user)
        deleted_slug = product.slug
        self._products.delete_product(product)
        self._audit.record(
            action=AuditAction.PRODUCT_DELETED.value,
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            target_type="product",
            target_id=str(product_id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": deleted_slug, "workshop_id": str(owner_workshop.id)},
            commit=False,
        )
        self._products.commit()
        return deleted_slug
