"""Domain service for Artisan Workspace ProductionBatch & BatchMilestone CRUD."""

import re
import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from app.i18n import DEFAULT_LANG, normalize_lang
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_date
from app.models.batch import BatchMilestone, BatchStatus, BatchType, ProductionBatch
from app.models.media import MediaAsset, MediaCategory
from app.models.product import Product
from app.models.workshop import Workshop
from app.repositories.batch_repository import BatchRepository
from app.repositories.media_repository import MediaRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.guards import require_owner_or_admin
from app.services.artisan_workshop_service import ArtisanMediaItem
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.batch_qr_service import BatchQrService

_VALID_STATUSES: frozenset[str] = frozenset(item.value for item in BatchStatus)
_BATCH_CODE_PATTERN = re.compile(r"^BT-[A-Z0-9][A-Z0-9-]{1,27}$")
_MAX_QUANTITY = 1_000_000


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


def _parse_int(raw: int | str | None, *, allow_zero: bool) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        value = raw
    else:
        cleaned = str(raw).strip()
        if not cleaned or not cleaned.isascii() or not cleaned.isdigit():
            return None
        value = int(cleaned)
    minimum = 0 if allow_zero else 1
    if value < minimum or value > _MAX_QUANTITY:
        return None
    return value


def _parse_optional_date(raw: date | str | None) -> tuple[date | None, bool]:
    """Parse an optional ISO date (YYYY-MM-DD), returning (value, is_valid)."""
    if raw is None:
        return None, True
    if isinstance(raw, date):
        return raw, True
    cleaned = str(raw).strip()
    if not cleaned:
        return None, True
    try:
        return date.fromisoformat(cleaned), True
    except ValueError:
        return None, False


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


def _parse_optional_uuid(raw: str | None) -> tuple[uuid.UUID | None, bool]:
    if raw is None:
        return None, True
    cleaned = str(raw).strip()
    if not cleaned:
        return None, True
    try:
        return uuid.UUID(cleaned), True
    except ValueError:
        return None, False


class ArtisanBatchProductRef(BaseModel):
    """Summary of a workshop product attached to a production batch."""

    id: uuid.UUID
    slug: str
    name: str
    name_vi: str
    name_en: str | None
    is_published: bool


class ArtisanBatchMilestoneItem(BaseModel):
    """Serialized milestone log entry inside a production batch."""

    id: uuid.UUID
    batch_id: uuid.UUID
    milestone_date: date
    milestone_date_display: str
    title: str
    title_vi: str
    title_en: str | None
    description: str
    description_vi: str
    description_en: str | None
    media_asset_id: uuid.UUID | None
    media: ArtisanMediaItem | None
    sort_order: int
    created_at: datetime


class ArtisanBatchItem(BaseModel):
    """Serialized ProductionBatch with attached products and chronological milestones."""

    id: uuid.UUID
    batch_code: str
    workshop_id: uuid.UUID
    batch_type: str
    title: str
    title_vi: str
    title_en: str | None
    quantity: int
    completed_quantity: int
    status: str
    completed_at: date | None
    completed_at_display: str | None
    hero_media_id: uuid.UUID | None
    hero_media: ArtisanMediaItem | None
    qr_url: str
    qr_download_url: str
    trace_url: str
    products: list[ArtisanBatchProductRef]
    milestones: list[ArtisanBatchMilestoneItem]
    created_at: datetime
    updated_at: datetime


class ArtisanBatchCreateInput(BaseModel):
    """Payload accepted by POST /api/artisan/batches (always creates exhibition batches)."""

    model_config = ConfigDict(extra="ignore")

    batch_code: str | None = None
    title_vi: str
    title_en: str | None = None
    quantity: int | str
    completed_quantity: int | str = 0
    status: str = BatchStatus.PREPARING.value
    completed_at: date | str | None = None
    hero_media_id: str | None = None
    product_ids: list[str] = Field(default_factory=list)


class ArtisanBatchUpdateInput(BaseModel):
    """Partial update payload accepted by PATCH /api/artisan/batches/{batch_id}."""

    model_config = ConfigDict(extra="ignore")

    title_vi: str | None = None
    title_en: str | None = None
    quantity: int | str | None = None
    completed_quantity: int | str | None = None
    status: str | None = None
    completed_at: date | str | None = None
    hero_media_id: str | None = None
    product_ids: list[str] | None = None


class ArtisanMilestoneCreateInput(BaseModel):
    """Payload accepted by POST /api/artisan/batches/{batch_id}/milestones."""

    model_config = ConfigDict(extra="ignore")

    milestone_date: date | str
    title_vi: str
    title_en: str | None = None
    description_vi: str
    description_en: str | None = None
    media_asset_id: str | None = None
    sort_order: int | str | None = None


class ArtisanMilestoneUpdateInput(BaseModel):
    """Partial update payload accepted by PATCH /api/artisan/batches/{batch_id}/milestones/{id}."""

    model_config = ConfigDict(extra="ignore")

    milestone_date: date | str | None = None
    title_vi: str | None = None
    title_en: str | None = None
    description_vi: str | None = None
    description_en: str | None = None
    media_asset_id: str | None = None
    sort_order: int | str | None = None


class ArtisanBatchError(Exception):
    """Typed Artisan batch service error carrying HTTP status, code, and i18n keys."""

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


class ArtisanBatchService:
    """Manage Artisan Workshop production batches and milestone logs with ownership isolation."""

    def __init__(
        self,
        *,
        batch_repository: BatchRepository,
        workshop_repository: WorkshopRepository,
        media_repository: MediaRepository,
        audit_service: AuditService,
    ) -> None:
        self._batches = batch_repository
        self._workshops = workshop_repository
        self._media = media_repository
        self._audit = audit_service

    def _require_owned_workshop(self, actor: AuthenticatedUser) -> Workshop:
        workshop = self._workshops.get_by_owner_user_id(actor.id)
        if workshop is None:
            raise ArtisanBatchError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        if not workshop.is_verified or not workshop.is_active:
            raise ArtisanBatchError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )
        return workshop

    def _require_batch_access(
        self,
        batch_id: uuid.UUID,
        actor: AuthenticatedUser,
    ) -> tuple[ProductionBatch, Workshop]:
        batch = self._batches.get_by_id_for_update(batch_id)
        if batch is None:
            raise ArtisanBatchError(
                status_code=404,
                code="BATCH_NOT_FOUND",
                message_key="artisan_batches.errors.batch_not_found",
            )
        workshop = self._batches.get_workshop_by_id(batch.workshop_id)
        if workshop is None:
            raise ArtisanBatchError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        require_owner_or_admin(workshop.owner_user_id, actor)
        if not workshop.is_verified or not workshop.is_active:
            raise ArtisanBatchError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )
        return batch, workshop

    def _validate_owned_products(
        self,
        *,
        raw_product_ids: list[str],
        workshop: Workshop,
    ) -> list[uuid.UUID]:
        parsed = _parse_uuid_list(raw_product_ids)
        if parsed is None:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors={"product_ids": "artisan_batches.errors.products_invalid"},
            )
        if not parsed:
            return []
        products = self._batches.get_products_by_ids(parsed)
        by_id = {prod.id: prod for prod in products}
        for prod_id in parsed:
            prod = by_id.get(prod_id)
            if prod is None:
                raise ArtisanBatchError(
                    status_code=422,
                    code="VALIDATION_FAILED",
                    message_key="auth.errors.validation_failed",
                    field_errors={"product_ids": "artisan_batches.errors.products_invalid"},
                )
            if prod.workshop_id != workshop.id:
                raise ArtisanBatchError(
                    status_code=403,
                    code="PRODUCT_FORBIDDEN",
                    message_key="artisan_batches.errors.product_forbidden",
                    field_errors={"product_ids": "artisan_batches.errors.product_forbidden"},
                )
        return parsed

    def _validate_owned_media(
        self,
        *,
        raw_media_id: str | None,
        owner_user_id: uuid.UUID,
        field_name: str,
    ) -> uuid.UUID | None:
        media_id, valid_uuid = _parse_optional_uuid(raw_media_id)
        if not valid_uuid:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors={field_name: "artisan_batches.errors.media_invalid"},
            )
        if media_id is None:
            return None
        assets = self._media.get_assets_by_ids([media_id])
        if not assets:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors={field_name: "artisan_batches.errors.media_invalid"},
            )
        asset = assets[0]
        if asset.owner_user_id != owner_user_id:
            raise ArtisanBatchError(
                status_code=403,
                code="MEDIA_FORBIDDEN",
                message_key="artisan_batches.errors.media_forbidden",
                field_errors={field_name: "artisan_batches.errors.media_forbidden"},
            )
        if asset.category != MediaCategory.MILESTONE.value:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors={field_name: "artisan_batches.errors.media_invalid"},
            )
        return asset.id

    def _serialize_milestone(
        self,
        milestone: BatchMilestone,
        *,
        assets_by_id: dict[uuid.UUID, MediaAsset],
        lang: str,
    ) -> ArtisanBatchMilestoneItem:
        asset = (
            assets_by_id.get(milestone.media_asset_id)
            if milestone.media_asset_id is not None
            else None
        )
        return ArtisanBatchMilestoneItem(
            id=milestone.id,
            batch_id=milestone.batch_id,
            milestone_date=milestone.milestone_date,
            milestone_date_display=format_date(milestone.milestone_date, lang),
            title=localized_field(milestone, "title", lang),
            title_vi=milestone.title_vi,
            title_en=milestone.title_en,
            description=localized_field(milestone, "description", lang),
            description_vi=milestone.description_vi,
            description_en=milestone.description_en,
            media_asset_id=milestone.media_asset_id,
            media=_to_media_item(asset) if asset is not None else None,
            sort_order=milestone.sort_order,
            created_at=milestone.created_at,
        )

    def _serialize_batches(
        self,
        batches: list[ProductionBatch],
        *,
        lang: str,
    ) -> list[ArtisanBatchItem]:
        if not batches:
            return []
        resolved_lang = normalize_lang(lang)
        product_ids: list[uuid.UUID] = []
        media_ids: list[uuid.UUID] = []
        for batch in batches:
            if batch.hero_media_id is not None:
                media_ids.append(batch.hero_media_id)
            for link in batch.batch_products:
                product_ids.append(link.product_id)
            for ms in batch.milestones:
                if ms.media_asset_id is not None:
                    media_ids.append(ms.media_asset_id)

        products_by_id: dict[uuid.UUID, Product] = {
            prod.id: prod
            for prod in self._batches.get_products_by_ids(list(dict.fromkeys(product_ids)))
        }
        assets_by_id: dict[uuid.UUID, MediaAsset] = {
            asset.id: asset
            for asset in self._media.get_assets_by_ids(list(dict.fromkeys(media_ids)))
        }

        items: list[ArtisanBatchItem] = []
        for batch in batches:
            hero_asset = (
                assets_by_id.get(batch.hero_media_id) if batch.hero_media_id is not None else None
            )
            linked_products: list[ArtisanBatchProductRef] = []
            for link in batch.batch_products:
                prod = products_by_id.get(link.product_id)
                if prod is None:
                    continue
                linked_products.append(
                    ArtisanBatchProductRef(
                        id=prod.id,
                        slug=prod.slug,
                        name=localized_field(prod, "name", resolved_lang),
                        name_vi=prod.name_vi,
                        name_en=prod.name_en,
                        is_published=prod.is_published,
                    )
                )
            linked_products.sort(key=lambda item: item.name_vi.lower())

            milestones = [
                self._serialize_milestone(ms, assets_by_id=assets_by_id, lang=resolved_lang)
                for ms in batch.milestones
            ]
            items.append(
                ArtisanBatchItem(
                    id=batch.id,
                    batch_code=batch.batch_code,
                    workshop_id=batch.workshop_id,
                    batch_type=batch.batch_type,
                    title=localized_field(batch, "title", resolved_lang),
                    title_vi=batch.title_vi,
                    title_en=batch.title_en,
                    quantity=batch.quantity,
                    completed_quantity=batch.completed_quantity,
                    status=batch.status,
                    completed_at=batch.completed_at,
                    completed_at_display=(
                        format_date(batch.completed_at, resolved_lang)
                        if batch.completed_at is not None
                        else None
                    ),
                    hero_media_id=batch.hero_media_id,
                    hero_media=_to_media_item(hero_asset) if hero_asset is not None else None,
                    qr_url=BatchQrService.qr_url(batch.batch_code),
                    qr_download_url=BatchQrService.qr_download_url(batch.batch_code),
                    trace_url=BatchQrService.trace_path(batch.batch_code),
                    products=linked_products,
                    milestones=milestones,
                    created_at=batch.created_at,
                    updated_at=batch.updated_at,
                )
            )
        return items

    def list_batches_for_user(
        self,
        actor: AuthenticatedUser,
        *,
        lang: str = DEFAULT_LANG,
    ) -> list[ArtisanBatchItem]:
        """List all production batches owned by the authenticated Artisan's verified workshop."""
        workshop = self._require_owned_workshop(actor)
        batches = self._batches.list_by_workshop_id(workshop.id)
        return self._serialize_batches(batches, lang=lang)

    def create_batch_for_user(
        self,
        actor: AuthenticatedUser,
        payload: ArtisanBatchCreateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanBatchItem:
        """Create a new exhibition ProductionBatch for the authenticated Artisan's workshop."""
        workshop = self._require_owned_workshop(actor)
        field_errors: dict[str, str] = {}

        title_vi = _clean_line(payload.title_vi, max_length=200)
        if len(title_vi) < 2:
            field_errors["title_vi"] = "artisan_batches.errors.title_vi_invalid"
        title_en = _clean_optional_line(payload.title_en, max_length=200)

        quantity = _parse_int(payload.quantity, allow_zero=False)
        if quantity is None:
            field_errors["quantity"] = "artisan_batches.errors.quantity_invalid"

        completed_quantity = _parse_int(payload.completed_quantity, allow_zero=True)
        if completed_quantity is None:
            field_errors["completed_quantity"] = "artisan_batches.errors.completed_quantity_invalid"
        elif quantity is not None and completed_quantity > quantity:
            field_errors["completed_quantity"] = "artisan_batches.errors.completed_exceeds_quantity"

        status_val = _clean_line(payload.status, max_length=24).lower()
        if status_val not in _VALID_STATUSES:
            field_errors["status"] = "artisan_batches.errors.status_invalid"

        completed_at, valid_date = _parse_optional_date(payload.completed_at)
        if not valid_date:
            field_errors["completed_at"] = "artisan_batches.errors.date_invalid"

        requested_code = _clean_optional_line(payload.batch_code, max_length=32)
        normalized_code: str | None = None
        if requested_code is not None:
            normalized_code = requested_code.upper()
            if not _BATCH_CODE_PATTERN.match(normalized_code):
                field_errors["batch_code"] = "artisan_batches.errors.batch_code_invalid"

        if field_errors:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        self._batches.lock_batch_codes()
        if normalized_code is not None and self._batches.batch_code_exists(normalized_code):
            raise ArtisanBatchError(
                status_code=409,
                code="BATCH_CODE_CONFLICT",
                message_key="artisan_batches.errors.batch_code_taken",
                field_errors={"batch_code": "artisan_batches.errors.batch_code_taken"},
            )

        product_ids = self._validate_owned_products(
            raw_product_ids=payload.product_ids,
            workshop=workshop,
        )
        hero_media_id = self._validate_owned_media(
            raw_media_id=payload.hero_media_id,
            owner_user_id=workshop.owner_user_id,
            field_name="hero_media_id",
        )

        assert quantity is not None
        assert completed_quantity is not None

        max_attempts = 1 if normalized_code is not None else 3
        batch: ProductionBatch | None = None
        for attempt in range(max_attempts):
            batch_code = normalized_code or self._batches.next_batch_code()
            candidate = ProductionBatch(
                batch_code=batch_code,
                workshop_id=workshop.id,
                batch_type=BatchType.EXHIBITION.value,
                title_vi=title_vi,
                title_en=title_en,
                quantity=quantity,
                completed_quantity=completed_quantity,
                status=status_val,
                completed_at=completed_at,
                hero_media_id=hero_media_id,
            )
            try:
                self._batches.create_batch(candidate)
                if product_ids:
                    self._batches.replace_batch_products(
                        batch_id=candidate.id, product_ids=product_ids
                    )
                self._audit.record(
                    action=AuditAction.BATCH_CREATED,
                    actor_user_id=actor.id,
                    actor_email=actor.email,
                    target_type="production_batch",
                    target_id=str(candidate.id),
                    ip_address=ip_address,
                    user_agent=user_agent,
                    details={
                        "batch_code": candidate.batch_code,
                        "workshop_id": str(workshop.id),
                        "product_count": len(product_ids),
                    },
                )
                self._batches.commit()
                batch = candidate
                break
            except IntegrityError as exc:
                self._batches.rollback()
                is_code_conflict = self._batches.batch_code_exists(batch_code)
                if is_code_conflict and normalized_code is None and attempt + 1 < max_attempts:
                    continue
                if is_code_conflict:
                    raise ArtisanBatchError(
                        status_code=409,
                        code="BATCH_CODE_CONFLICT",
                        message_key="artisan_batches.errors.batch_code_taken",
                        field_errors={"batch_code": "artisan_batches.errors.batch_code_taken"},
                    ) from exc
                raise

        assert batch is not None
        refreshed = self._batches.get_by_id(batch.id)
        assert refreshed is not None
        return self._serialize_batches([refreshed], lang=lang)[0]

    def update_batch_by_id(
        self,
        batch_id: uuid.UUID,
        actor: AuthenticatedUser,
        payload: ArtisanBatchUpdateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanBatchItem:
        """Update an owned ProductionBatch (enforcing workshop, product, and media ownership)."""
        batch, workshop = self._require_batch_access(batch_id, actor)
        provided = payload.model_fields_set
        field_errors: dict[str, str] = {}

        next_title_vi = batch.title_vi
        if "title_vi" in provided:
            cleaned_vi = _clean_line(payload.title_vi, max_length=200)
            if len(cleaned_vi) < 2:
                field_errors["title_vi"] = "artisan_batches.errors.title_vi_invalid"
            else:
                next_title_vi = cleaned_vi

        next_title_en = (
            _clean_optional_line(payload.title_en, max_length=200)
            if "title_en" in provided
            else batch.title_en
        )

        next_quantity = batch.quantity
        if "quantity" in provided:
            parsed_qty = _parse_int(payload.quantity, allow_zero=False)
            if parsed_qty is None:
                field_errors["quantity"] = "artisan_batches.errors.quantity_invalid"
            else:
                next_quantity = parsed_qty

        next_completed = batch.completed_quantity
        if "completed_quantity" in provided:
            parsed_comp = _parse_int(payload.completed_quantity, allow_zero=True)
            if parsed_comp is None:
                field_errors["completed_quantity"] = (
                    "artisan_batches.errors.completed_quantity_invalid"
                )
            else:
                next_completed = parsed_comp

        if (
            "quantity" not in field_errors
            and "completed_quantity" not in field_errors
            and next_completed > next_quantity
        ):
            field_errors["completed_quantity"] = "artisan_batches.errors.completed_exceeds_quantity"

        next_status = batch.status
        if "status" in provided:
            cleaned_status = _clean_line(payload.status, max_length=24).lower()
            if cleaned_status not in _VALID_STATUSES:
                field_errors["status"] = "artisan_batches.errors.status_invalid"
            else:
                next_status = cleaned_status

        next_completed_at = batch.completed_at
        if "completed_at" in provided:
            parsed_date, valid_date = _parse_optional_date(payload.completed_at)
            if not valid_date:
                field_errors["completed_at"] = "artisan_batches.errors.date_invalid"
            else:
                next_completed_at = parsed_date

        if field_errors:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        if (
            batch.batch_type == BatchType.RFQ_ORDER
            and (next_quantity, next_completed, next_status, next_completed_at)
            != (batch.quantity, batch.completed_quantity, batch.status, batch.completed_at)
            and self._batches.has_allocation(batch.id)
        ):
            raise ArtisanBatchError(
                status_code=409, code="RFQ_BATCH_LINKED", message_key="production.linked"
            )

        next_product_ids: list[uuid.UUID] | None = None
        if "product_ids" in provided and payload.product_ids is not None:
            next_product_ids = self._validate_owned_products(
                raw_product_ids=payload.product_ids,
                workshop=workshop,
            )

        next_hero_media_id = batch.hero_media_id
        if "hero_media_id" in provided:
            next_hero_media_id = self._validate_owned_media(
                raw_media_id=payload.hero_media_id,
                owner_user_id=workshop.owner_user_id,
                field_name="hero_media_id",
            )

        batch.title_vi = next_title_vi
        batch.title_en = next_title_en
        batch.quantity = next_quantity
        batch.completed_quantity = next_completed
        batch.status = next_status
        batch.completed_at = next_completed_at
        batch.hero_media_id = next_hero_media_id

        if next_product_ids is not None:
            self._batches.replace_batch_products(batch_id=batch.id, product_ids=next_product_ids)

        self._audit.record(
            action=AuditAction.BATCH_UPDATED,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="production_batch",
            target_id=str(batch.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"batch_code": batch.batch_code, "status": batch.status},
        )
        self._batches.commit()

        refreshed = self._batches.get_by_id(batch.id)
        assert refreshed is not None
        return self._serialize_batches([refreshed], lang=lang)[0]

    def delete_batch_by_id(
        self,
        batch_id: uuid.UUID,
        actor: AuthenticatedUser,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> str:
        """Delete an owned ProductionBatch and cascade its product links & milestones."""
        batch, _workshop = self._require_batch_access(batch_id, actor)
        batch_code = batch.batch_code
        if batch.batch_type == BatchType.RFQ_ORDER and self._batches.has_allocation(batch.id):
            raise ArtisanBatchError(
                status_code=409, code="RFQ_BATCH_LINKED", message_key="production.linked"
            )
        self._batches.delete_batch(batch)
        self._audit.record(
            action=AuditAction.BATCH_DELETED,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="production_batch",
            target_id=str(batch_id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"batch_code": batch_code},
        )
        self._batches.commit()
        return batch_code

    def _hydrate_single_milestone(
        self,
        milestone: BatchMilestone,
        *,
        lang: str,
    ) -> ArtisanBatchMilestoneItem:
        resolved_lang = normalize_lang(lang)
        assets_by_id: dict[uuid.UUID, MediaAsset] = {}
        if milestone.media_asset_id is not None:
            for asset in self._media.get_assets_by_ids([milestone.media_asset_id]):
                assets_by_id[asset.id] = asset
        return self._serialize_milestone(milestone, assets_by_id=assets_by_id, lang=resolved_lang)

    def create_milestone(
        self,
        batch_id: uuid.UUID,
        actor: AuthenticatedUser,
        payload: ArtisanMilestoneCreateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanBatchMilestoneItem:
        """Add a chronological milestone entry to an owned production batch."""
        batch, workshop = self._require_batch_access(batch_id, actor)
        field_errors: dict[str, str] = {}

        ms_date, valid_date = _parse_optional_date(payload.milestone_date)
        if not valid_date or ms_date is None:
            field_errors["milestone_date"] = "artisan_batches.errors.date_invalid"

        title_vi = _clean_line(payload.title_vi, max_length=180)
        if len(title_vi) < 2:
            field_errors["title_vi"] = "artisan_batches.errors.title_vi_invalid"
        title_en = _clean_optional_line(payload.title_en, max_length=180)

        description_vi = _clean_multiline(payload.description_vi, max_length=5000) or ""
        if len(description_vi) < 2:
            field_errors["description_vi"] = "artisan_batches.errors.description_vi_invalid"
        description_en = _clean_multiline(payload.description_en, max_length=5000)

        sort_order: int | None
        if payload.sort_order is None or str(payload.sort_order).strip() == "":
            sort_order = self._batches.next_milestone_sort_order(batch.id)
        else:
            sort_order = _parse_int(payload.sort_order, allow_zero=True)
            if sort_order is None:
                field_errors["sort_order"] = "artisan_batches.errors.sort_order_invalid"

        if field_errors:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        media_asset_id = self._validate_owned_media(
            raw_media_id=payload.media_asset_id,
            owner_user_id=workshop.owner_user_id,
            field_name="media_asset_id",
        )

        assert ms_date is not None
        assert sort_order is not None

        milestone = BatchMilestone(
            batch_id=batch.id,
            milestone_date=ms_date,
            title_vi=title_vi,
            title_en=title_en,
            description_vi=description_vi,
            description_en=description_en,
            media_asset_id=media_asset_id,
            sort_order=sort_order,
        )
        self._batches.create_milestone(milestone)
        self._audit.record(
            action=AuditAction.BATCH_MILESTONE_CREATED,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="batch_milestone",
            target_id=str(milestone.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"batch_id": str(batch.id), "batch_code": batch.batch_code},
        )
        self._batches.commit()
        return self._hydrate_single_milestone(milestone, lang=lang)

    def update_milestone(
        self,
        batch_id: uuid.UUID,
        milestone_id: uuid.UUID,
        actor: AuthenticatedUser,
        payload: ArtisanMilestoneUpdateInput,
        *,
        lang: str = DEFAULT_LANG,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanBatchMilestoneItem:
        """Update an existing milestone entry or its sort order inside an owned batch."""
        batch, workshop = self._require_batch_access(batch_id, actor)
        milestone = self._batches.get_milestone_by_id(milestone_id)
        if milestone is None or milestone.batch_id != batch.id:
            raise ArtisanBatchError(
                status_code=404,
                code="MILESTONE_NOT_FOUND",
                message_key="artisan_batches.errors.milestone_not_found",
            )

        provided = payload.model_fields_set
        field_errors: dict[str, str] = {}

        next_date = milestone.milestone_date
        if "milestone_date" in provided:
            parsed_date, valid_date = _parse_optional_date(payload.milestone_date)
            if not valid_date or parsed_date is None:
                field_errors["milestone_date"] = "artisan_batches.errors.date_invalid"
            else:
                next_date = parsed_date

        next_title_vi = milestone.title_vi
        if "title_vi" in provided:
            cleaned_vi = _clean_line(payload.title_vi, max_length=180)
            if len(cleaned_vi) < 2:
                field_errors["title_vi"] = "artisan_batches.errors.title_vi_invalid"
            else:
                next_title_vi = cleaned_vi

        next_title_en = (
            _clean_optional_line(payload.title_en, max_length=180)
            if "title_en" in provided
            else milestone.title_en
        )

        next_desc_vi = milestone.description_vi
        if "description_vi" in provided:
            cleaned_desc = _clean_multiline(payload.description_vi, max_length=5000) or ""
            if len(cleaned_desc) < 2:
                field_errors["description_vi"] = "artisan_batches.errors.description_vi_invalid"
            else:
                next_desc_vi = cleaned_desc

        next_desc_en = (
            _clean_multiline(payload.description_en, max_length=5000)
            if "description_en" in provided
            else milestone.description_en
        )

        next_sort_order = milestone.sort_order
        if "sort_order" in provided:
            parsed_sort = _parse_int(payload.sort_order, allow_zero=True)
            if parsed_sort is None:
                field_errors["sort_order"] = "artisan_batches.errors.sort_order_invalid"
            else:
                next_sort_order = parsed_sort

        if field_errors:
            raise ArtisanBatchError(
                status_code=422,
                code="VALIDATION_FAILED",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        next_media_id = milestone.media_asset_id
        if "media_asset_id" in provided:
            next_media_id = self._validate_owned_media(
                raw_media_id=payload.media_asset_id,
                owner_user_id=workshop.owner_user_id,
                field_name="media_asset_id",
            )

        milestone.milestone_date = next_date
        milestone.title_vi = next_title_vi
        milestone.title_en = next_title_en
        milestone.description_vi = next_desc_vi
        milestone.description_en = next_desc_en
        milestone.sort_order = next_sort_order
        milestone.media_asset_id = next_media_id

        self._audit.record(
            action=AuditAction.BATCH_MILESTONE_UPDATED,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="batch_milestone",
            target_id=str(milestone.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"batch_id": str(batch.id), "sort_order": milestone.sort_order},
        )
        self._batches.commit()
        return self._hydrate_single_milestone(milestone, lang=lang)

    def delete_milestone(
        self,
        batch_id: uuid.UUID,
        milestone_id: uuid.UUID,
        actor: AuthenticatedUser,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Delete a milestone entry inside an owned production batch."""
        batch, _workshop = self._require_batch_access(batch_id, actor)
        milestone = self._batches.get_milestone_by_id(milestone_id)
        if milestone is None or milestone.batch_id != batch.id:
            raise ArtisanBatchError(
                status_code=404,
                code="MILESTONE_NOT_FOUND",
                message_key="artisan_batches.errors.milestone_not_found",
            )
        self._batches.delete_milestone(milestone)
        self._audit.record(
            action=AuditAction.BATCH_MILESTONE_DELETED,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="batch_milestone",
            target_id=str(milestone_id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"batch_id": str(batch.id)},
        )
        self._batches.commit()
