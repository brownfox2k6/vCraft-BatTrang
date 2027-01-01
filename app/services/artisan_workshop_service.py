"""Domain service for Artisan Workspace workshop profile inspection and self-service updates."""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.core.coordinates import parse_coordinate
from app.models.media import MediaAsset, MediaCategory
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
from app.repositories.media_repository import MediaRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.guards import require_owner_or_admin
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.vietqr_service import (
    is_supported_bank_bin,
    is_valid_bank_account_number,
    normalize_bank_account_holder,
)

_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s().]{8,32}$")
_MAX_MEDIA_PER_GROUP = 10


def _media_url(relative_path: str) -> str:
    return f"/media/{relative_path.lstrip('/')}"


class ArtisanMediaItem(BaseModel):
    """Serialized workshop gallery or certificate asset ordered for the Artisan editor."""

    id: uuid.UUID
    category: str
    width: int
    height: int
    thumb_url: str
    medium_url: str
    large_url: str


class ArtisanWorkshopProfile(BaseModel):
    """Full bilingual workshop profile returned to its verified Artisan owner."""

    id: uuid.UUID
    owner_user_id: uuid.UUID
    slug: str
    name_vi: str
    name_en: str | None
    tagline_vi: str | None
    tagline_en: str | None
    artisan_name: str
    phone: str
    address_vi: str
    address_en: str | None
    history_vi: str
    history_en: str | None
    opening_hours: str
    is_open_now: bool
    has_experience: bool
    experience_desc_vi: str | None
    experience_desc_en: str | None
    latitude: float | None
    longitude: float | None
    cover_media_id: uuid.UUID | None
    is_verified: bool
    is_active: bool
    bank_bin: str | None = None
    bank_account_number: str | None = None
    bank_account_holder: str | None = None
    supports_vietqr: bool = False
    gallery_media: list[ArtisanMediaItem]
    certificate_media: list[ArtisanMediaItem]
    updated_at: datetime


class ArtisanWorkshopUpdateInput(BaseModel):
    """Partial or full workshop update payload accepted on PATCH /api/artisan/workshop."""

    model_config = ConfigDict(extra="ignore")

    name_vi: str | None = None
    name_en: str | None = None
    tagline_vi: str | None = None
    tagline_en: str | None = None
    artisan_name: str | None = None
    phone: str | None = None
    address_vi: str | None = None
    address_en: str | None = None
    history_vi: str | None = None
    history_en: str | None = None
    opening_hours: str | None = None
    is_open_now: bool | None = None
    has_experience: bool | None = None
    experience_desc_vi: str | None = None
    experience_desc_en: str | None = None
    latitude: float | str | None = None
    longitude: float | str | None = None
    cover_media_id: str | None = None
    gallery_media_ids: list[str] | None = None
    certificate_media_ids: list[str] | None = None
    bank_bin: str | None = None
    bank_account_number: str | None = None
    bank_account_holder: str | None = None


class ArtisanWorkshopError(Exception):
    """Typed Artisan workshop profile error carrying HTTP status, code, and i18n keys."""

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


def _clean_single_line(value: str | None, *, max_length: int) -> str:
    if value is None:
        return ""
    return " ".join(value.split())[:max_length]


def _clean_optional_line(value: str | None, *, max_length: int) -> str | None:
    cleaned = _clean_single_line(value, max_length=max_length)
    return cleaned or None


def _clean_multiline(value: str | None, *, max_length: int = 5000) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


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


def _validate_required_line(
    raw: str | None,
    *,
    current: str,
    present: bool,
    min_length: int,
    max_length: int,
    field_name: str,
    error_key: str,
    field_errors: dict[str, str],
) -> str:
    if not present:
        return current
    cleaned = _clean_single_line(raw, max_length=max_length + 40)
    if len(cleaned) < min_length or len(cleaned) > max_length:
        field_errors[field_name] = error_key
        return current
    return cleaned


class ArtisanWorkshopService:
    """Service managing verified Artisan workshop profile retrieval and updates."""

    def __init__(
        self,
        *,
        workshop_repository: WorkshopRepository,
        media_repository: MediaRepository,
        audit_service: AuditService,
        max_media_per_group: int = _MAX_MEDIA_PER_GROUP,
    ) -> None:
        self._workshops = workshop_repository
        self._media = media_repository
        self._audit = audit_service
        self._max_media_per_group = max(1, max_media_per_group)

    def _serialize_profile(
        self,
        workshop: Workshop,
        media_items: list[WorkshopMedia],
    ) -> ArtisanWorkshopProfile:
        ordered_items = sorted(media_items, key=lambda item: (item.sort_order, item.created_at))
        asset_ids = list(dict.fromkeys(item.media_asset_id for item in ordered_items))
        assets_by_id = {asset.id: asset for asset in self._media.get_assets_by_ids(asset_ids)}

        gallery_media: list[ArtisanMediaItem] = []
        certificate_media: list[ArtisanMediaItem] = []
        for item in ordered_items:
            asset = assets_by_id.get(item.media_asset_id)
            if asset is None:
                continue
            serialized = _to_media_item(asset)
            if item.kind == WorkshopMediaKind.GALLERY.value:
                gallery_media.append(serialized)
            elif item.kind == WorkshopMediaKind.CERTIFICATE.value:
                certificate_media.append(serialized)

        return ArtisanWorkshopProfile(
            id=workshop.id,
            owner_user_id=workshop.owner_user_id,
            slug=workshop.slug,
            name_vi=workshop.name_vi,
            name_en=workshop.name_en,
            tagline_vi=workshop.tagline_vi,
            tagline_en=workshop.tagline_en,
            artisan_name=workshop.artisan_name,
            phone=workshop.phone,
            address_vi=workshop.address_vi,
            address_en=workshop.address_en,
            history_vi=workshop.history_vi,
            history_en=workshop.history_en,
            opening_hours=workshop.opening_hours,
            is_open_now=workshop.is_open_now,
            has_experience=workshop.has_experience,
            experience_desc_vi=workshop.experience_desc_vi,
            experience_desc_en=workshop.experience_desc_en,
            latitude=float(workshop.latitude) if workshop.latitude is not None else None,
            longitude=float(workshop.longitude) if workshop.longitude is not None else None,
            cover_media_id=workshop.cover_media_id,
            is_verified=workshop.is_verified,
            is_active=workshop.is_active,
            bank_bin=workshop.bank_bin,
            bank_account_number=workshop.bank_account_number,
            bank_account_holder=workshop.bank_account_holder,
            supports_vietqr=workshop.supports_vietqr,
            gallery_media=gallery_media,
            certificate_media=certificate_media,
            updated_at=workshop.updated_at,
        )

    def get_profile_for_user(self, current_user: AuthenticatedUser) -> ArtisanWorkshopProfile:
        """Load the authenticated Artisan's workshop profile or raise 404/403."""
        workshop = self._workshops.get_by_owner_user_id(current_user.id)
        if workshop is None:
            raise ArtisanWorkshopError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        if not workshop.is_active:
            raise ArtisanWorkshopError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )
        media_items = self._workshops.list_media_items(workshop.id)
        return self._serialize_profile(workshop, media_items)

    def _validate_media_ownership_and_category(
        self,
        *,
        owner_user_id: uuid.UUID,
        gallery_uuids: list[uuid.UUID] | None,
        certificate_uuids: list[uuid.UUID] | None,
        cover_uuid: uuid.UUID | None,
        field_errors: dict[str, str],
    ) -> None:
        all_ids: list[uuid.UUID] = []
        if gallery_uuids:
            all_ids.extend(gallery_uuids)
        if certificate_uuids:
            all_ids.extend(certificate_uuids)
        if cover_uuid is not None:
            all_ids.append(cover_uuid)
        if not all_ids:
            return

        unique_ids = list(dict.fromkeys(all_ids))
        assets_by_id = {asset.id: asset for asset in self._media.get_assets_by_ids(unique_ids)}

        def _check_group(
            ids: list[uuid.UUID] | None,
            *,
            field_name: str,
            expected_category: MediaCategory,
            error_key: str,
        ) -> None:
            if not ids:
                return
            for uid in ids:
                asset = assets_by_id.get(uid)
                if asset is None:
                    field_errors[field_name] = error_key
                    return
                if asset.owner_user_id != owner_user_id:
                    raise ArtisanWorkshopError(
                        status_code=403,
                        code="FORBIDDEN",
                        message_key="artisan_profile.errors.media_forbidden",
                    )
                if asset.category != expected_category.value:
                    field_errors[field_name] = error_key
                    return

        _check_group(
            gallery_uuids,
            field_name="gallery_media_ids",
            expected_category=MediaCategory.WORKSHOP,
            error_key="artisan_profile.errors.media_invalid",
        )
        _check_group(
            certificate_uuids,
            field_name="certificate_media_ids",
            expected_category=MediaCategory.CERTIFICATE,
            error_key="artisan_profile.errors.media_invalid",
        )
        _check_group(
            [cover_uuid] if cover_uuid is not None else None,
            field_name="cover_media_id",
            expected_category=MediaCategory.WORKSHOP,
            error_key="artisan_profile.errors.cover_media_invalid",
        )

    def _apply_update(
        self,
        workshop: Workshop,
        payload: ArtisanWorkshopUpdateInput,
        *,
        actor: AuthenticatedUser,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanWorkshopProfile:
        if not workshop.is_active:
            raise ArtisanWorkshopError(
                status_code=403,
                code="WORKSHOP_LOCKED",
                message_key="artisan_profile.errors.workshop_locked",
            )

        fields = payload.model_fields_set
        field_errors: dict[str, str] = {}

        next_name_vi = _validate_required_line(
            payload.name_vi,
            current=workshop.name_vi,
            present="name_vi" in fields,
            min_length=2,
            max_length=160,
            field_name="name_vi",
            error_key="artisan_profile.errors.name_vi_invalid",
            field_errors=field_errors,
        )
        next_artisan_name = _validate_required_line(
            payload.artisan_name,
            current=workshop.artisan_name,
            present="artisan_name" in fields,
            min_length=2,
            max_length=120,
            field_name="artisan_name",
            error_key="artisan_profile.errors.artisan_name_invalid",
            field_errors=field_errors,
        )

        next_phone = workshop.phone
        if "phone" in fields:
            cleaned = _clean_single_line(payload.phone, max_length=40)
            digits_only = "".join(ch for ch in cleaned if ch.isdigit())
            if (
                not _PHONE_ALLOWED_RE.fullmatch(cleaned)
                or len(digits_only) < 8
                or len(digits_only) > 15
            ):
                field_errors["phone"] = "artisan_profile.errors.phone_invalid"
            else:
                next_phone = cleaned

        next_address_vi = _validate_required_line(
            payload.address_vi,
            current=workshop.address_vi,
            present="address_vi" in fields,
            min_length=5,
            max_length=255,
            field_name="address_vi",
            error_key="artisan_profile.errors.address_vi_invalid",
            field_errors=field_errors,
        )

        next_history_vi = workshop.history_vi
        if "history_vi" in fields:
            cleaned = (payload.history_vi or "").strip()
            if len(cleaned) < 10 or len(cleaned) > 5000:
                field_errors["history_vi"] = "artisan_profile.errors.history_vi_invalid"
            else:
                next_history_vi = cleaned

        next_opening_hours = _validate_required_line(
            payload.opening_hours,
            current=workshop.opening_hours,
            present="opening_hours" in fields,
            min_length=3,
            max_length=80,
            field_name="opening_hours",
            error_key="artisan_profile.errors.opening_hours_invalid",
            field_errors=field_errors,
        )

        next_latitude = workshop.latitude
        if "latitude" in fields:
            try:
                next_latitude = parse_coordinate(payload.latitude, minimum=-90, maximum=90)
            except ValueError:
                field_errors["latitude"] = "artisan_profile.errors.latitude_invalid"

        next_longitude = workshop.longitude
        if "longitude" in fields:
            try:
                next_longitude = parse_coordinate(payload.longitude, minimum=-180, maximum=180)
            except ValueError:
                field_errors["longitude"] = "artisan_profile.errors.longitude_invalid"

        if (
            ("latitude" in fields or "longitude" in fields)
            and "latitude" not in field_errors
            and "longitude" not in field_errors
            and (next_latitude is None) != (next_longitude is None)
        ):
            field_errors["latitude"] = "artisan_profile.errors.coordinates_pair_required"
            field_errors["longitude"] = "artisan_profile.errors.coordinates_pair_required"

        gallery_uuids: list[uuid.UUID] | None = None
        if "gallery_media_ids" in fields:
            gallery_uuids = _parse_uuid_list(payload.gallery_media_ids)
            if gallery_uuids is None or len(gallery_uuids) > self._max_media_per_group:
                field_errors["gallery_media_ids"] = "artisan_profile.errors.media_invalid"
                gallery_uuids = None

        certificate_uuids: list[uuid.UUID] | None = None
        if "certificate_media_ids" in fields:
            certificate_uuids = _parse_uuid_list(payload.certificate_media_ids)
            if certificate_uuids is None or len(certificate_uuids) > self._max_media_per_group:
                field_errors["certificate_media_ids"] = "artisan_profile.errors.media_invalid"
                certificate_uuids = None

        parsed_cover_uuid: uuid.UUID | None = None
        cover_explicitly_set = "cover_media_id" in fields
        if cover_explicitly_set:
            try:
                parsed_cover_uuid = _parse_optional_uuid(payload.cover_media_id)
            except ValueError:
                field_errors["cover_media_id"] = "artisan_profile.errors.cover_media_invalid"

        self._validate_media_ownership_and_category(
            owner_user_id=workshop.owner_user_id,
            gallery_uuids=gallery_uuids,
            certificate_uuids=certificate_uuids,
            cover_uuid=parsed_cover_uuid,
            field_errors=field_errors,
        )

        existing_media = self._workshops.list_media_items(workshop.id)
        effective_gallery_ids = (
            gallery_uuids
            if gallery_uuids is not None
            else [
                item.media_asset_id
                for item in existing_media
                if item.kind == WorkshopMediaKind.GALLERY.value
            ]
        )

        if (
            cover_explicitly_set
            and parsed_cover_uuid is not None
            and "cover_media_id" not in field_errors
            and parsed_cover_uuid not in effective_gallery_ids
        ):
            field_errors["cover_media_id"] = "artisan_profile.errors.cover_media_invalid"

        next_bank_bin = workshop.bank_bin
        next_bank_account_number = workshop.bank_account_number
        next_bank_account_holder = workshop.bank_account_holder
        bank_fields_touched = bool(
            {"bank_bin", "bank_account_number", "bank_account_holder"} & fields
        )
        if bank_fields_touched:
            raw_bin = (
                _clean_single_line(payload.bank_bin, max_length=20)
                if "bank_bin" in fields
                else (workshop.bank_bin or "")
            )
            raw_acc = (
                "".join(ch for ch in (payload.bank_account_number or "").strip() if ch != " ")
                if "bank_account_number" in fields
                else (workshop.bank_account_number or "")
            )
            raw_holder = (
                normalize_bank_account_holder(payload.bank_account_holder or "")
                if "bank_account_holder" in fields
                else (workshop.bank_account_holder or "")
            )
            any_present = bool(raw_bin or raw_acc or raw_holder)
            if not any_present:
                next_bank_bin = None
                next_bank_account_number = None
                next_bank_account_holder = None
            else:
                if not raw_bin or not is_supported_bank_bin(raw_bin):
                    field_errors["bank_bin"] = "artisan_profile.errors.bank_bin_invalid"
                if not raw_acc or not is_valid_bank_account_number(raw_acc):
                    field_errors["bank_account_number"] = (
                        "artisan_profile.errors.bank_account_number_invalid"
                    )
                if len(raw_holder) < 2 or len(raw_holder) > 100:
                    field_errors["bank_account_holder"] = (
                        "artisan_profile.errors.bank_account_holder_invalid"
                    )
                if not any(
                    k in field_errors
                    for k in ("bank_bin", "bank_account_number", "bank_account_holder")
                ):
                    next_bank_bin = raw_bin
                    next_bank_account_number = raw_acc
                    next_bank_account_holder = raw_holder

        if field_errors:
            raise ArtisanWorkshopError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        workshop.name_vi = next_name_vi
        workshop.artisan_name = next_artisan_name
        workshop.phone = next_phone
        workshop.address_vi = next_address_vi
        workshop.history_vi = next_history_vi
        workshop.opening_hours = next_opening_hours
        workshop.latitude = next_latitude
        workshop.longitude = next_longitude
        if bank_fields_touched:
            workshop.bank_bin = next_bank_bin
            workshop.bank_account_number = next_bank_account_number
            workshop.bank_account_holder = next_bank_account_holder

        if "name_en" in fields:
            workshop.name_en = _clean_optional_line(payload.name_en, max_length=160)
        if "tagline_vi" in fields:
            workshop.tagline_vi = _clean_optional_line(payload.tagline_vi, max_length=240)
        if "tagline_en" in fields:
            workshop.tagline_en = _clean_optional_line(payload.tagline_en, max_length=240)
        if "address_en" in fields:
            workshop.address_en = _clean_optional_line(payload.address_en, max_length=255)
        if "history_en" in fields:
            workshop.history_en = _clean_multiline(payload.history_en)
        if "is_open_now" in fields and isinstance(payload.is_open_now, bool):
            workshop.is_open_now = payload.is_open_now
        if "has_experience" in fields and isinstance(payload.has_experience, bool):
            workshop.has_experience = payload.has_experience
        if "experience_desc_vi" in fields:
            workshop.experience_desc_vi = _clean_multiline(payload.experience_desc_vi)
        if "experience_desc_en" in fields:
            workshop.experience_desc_en = _clean_multiline(payload.experience_desc_en)

        if gallery_uuids is not None:
            self._workshops.replace_media_items(
                workshop_id=workshop.id,
                media_asset_ids=gallery_uuids,
                kind=WorkshopMediaKind.GALLERY,
            )
        if certificate_uuids is not None:
            self._workshops.replace_media_items(
                workshop_id=workshop.id,
                media_asset_ids=certificate_uuids,
                kind=WorkshopMediaKind.CERTIFICATE,
            )

        if cover_explicitly_set:
            if parsed_cover_uuid is not None:
                workshop.cover_media_id = parsed_cover_uuid
            else:
                workshop.cover_media_id = (
                    effective_gallery_ids[0] if effective_gallery_ids else None
                )
        elif workshop.cover_media_id not in effective_gallery_ids:
            workshop.cover_media_id = effective_gallery_ids[0] if effective_gallery_ids else None

        self._audit.record(
            action=AuditAction.WORKSHOP_PROFILE_UPDATED.value,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="workshop",
            target_id=str(workshop.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "slug": workshop.slug,
                "updated_fields": sorted(fields),
                "supports_vietqr": workshop.supports_vietqr,
            },
            commit=False,
        )
        self._workshops.commit()

        refreshed_media = self._workshops.list_media_items(workshop.id)
        return self._serialize_profile(workshop, refreshed_media)

    def update_profile_for_user(
        self,
        current_user: AuthenticatedUser,
        payload: ArtisanWorkshopUpdateInput,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanWorkshopProfile:
        """Update the authenticated Artisan's own workshop profile atomically."""
        workshop = self._workshops.get_by_owner_user_id_for_update(current_user.id)
        if workshop is None:
            raise ArtisanWorkshopError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        return self._apply_update(
            workshop,
            payload,
            actor=current_user,
            ip_address=ip_address,
            user_agent=user_agent,
        )

    def update_profile_by_id(
        self,
        workshop_id: uuid.UUID,
        current_user: AuthenticatedUser,
        payload: ArtisanWorkshopUpdateInput,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ArtisanWorkshopProfile:
        """Update a specific workshop after verifying ownership via require_owner_or_admin."""
        workshop = self._workshops.get_by_id_for_update(workshop_id)
        if workshop is None:
            raise ArtisanWorkshopError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="artisan_profile.errors.workshop_not_found",
            )
        require_owner_or_admin(workshop.owner_user_id, current_user, api=True)
        return self._apply_update(
            workshop,
            payload,
            actor=current_user,
            ip_address=ip_address,
            user_agent=user_agent,
        )
