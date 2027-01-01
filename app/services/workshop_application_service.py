"""Domain service for public artisan household workshop applications (Pending)."""

import re
import secrets
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel, Field, ValidationError

from app.core.coordinates import parse_coordinate
from app.core.security import (
    Argon2PasswordHasher,
    generate_session_token,
    hash_session_token,
    validate_password_strength,
)
from app.core.slugs import generate_unique_slug
from app.models.auth import UserRole
from app.models.media import MediaCategory
from app.models.workshop import WorkshopApplication, WorkshopApplicationStatus
from app.repositories.auth_repository import AuthRepository, DuplicateEmailRepositoryError
from app.repositories.media_repository import MediaRepository
from app.repositories.workshop_application_repository import WorkshopApplicationRepository
from app.services.audit_service import AuditAction, AuditService
from app.services.media_service import MediaAssetItem, media_asset_to_item

_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s().]{8,32}$")
_MAX_MEDIA_PER_GROUP = 10


class ApplicationFields(BaseModel):
    """Workshop information editable both at submission and after rejection."""

    artisan_name: str = ""
    phone: str = ""
    name_vi: str = ""
    name_en: str | None = None
    tagline_vi: str | None = None
    tagline_en: str | None = None
    address_vi: str = ""
    address_en: str | None = None
    history_vi: str = ""
    history_en: str | None = None
    opening_hours: str = ""
    is_open_now: bool = True
    has_experience: bool = False
    experience_desc_vi: str | None = None
    experience_desc_en: str | None = None
    latitude: float | str | None = None
    longitude: float | str | None = None
    workshop_media_ids: list[str] = Field(default_factory=list)
    certificate_media_ids: list[str] = Field(default_factory=list)


class WorkshopApplicationInput(ApplicationFields):
    email: str = ""
    password: str = ""


class LookupInput(BaseModel):
    email: str
    password: str
    application_code: str


class RejectedApplication(BaseModel):
    application: ApplicationFields
    rejection_reason: str
    token: str
    workshop_media: list[MediaAssetItem]
    certificate_media: list[MediaAssetItem]


class WorkshopApplicationResult(BaseModel):
    """Payload returned after creating an inactive Artisan user + Pending application."""

    id: uuid.UUID
    application_code: str
    proposed_slug: str
    status: WorkshopApplicationStatus
    message: str


class WorkshopApplicationError(Exception):
    """Typed validation or conflict error carrying an API code and translation keys."""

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


def _clean_optional(value: str | None, *, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if not cleaned:
        return None
    return cleaned[:max_length]


def _clean_multiline(value: str | None, *, max_length: int = 5000) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    return cleaned[:max_length]


def _normalize_email(raw_email: str) -> str | None:
    cleaned = raw_email.strip()
    if not cleaned:
        return None
    try:
        info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError:
        return None
    return info.normalized.lower()


def _parse_uuid_list(raw_ids: list[str]) -> list[uuid.UUID] | None:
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


class WorkshopApplicationService:
    """Service orchestrating public workshop application validation and atomic submission."""

    def __init__(
        self,
        *,
        application_repository: WorkshopApplicationRepository,
        auth_repository: AuthRepository,
        media_repository: MediaRepository,
        password_hasher: Argon2PasswordHasher,
        audit_service: AuditService,
    ) -> None:
        self._applications = application_repository
        self._auth = auth_repository
        self._media = media_repository
        self._password_hasher = password_hasher
        self._audit = audit_service

    def _next_application_code(self) -> str:
        seq = self._applications.count_applications() + 1
        while True:
            candidate = f"APP-{seq:03d}"
            if not self._applications.application_code_exists(candidate):
                return candidate
            seq += 1

    def lookup(self, proof: LookupInput, now: datetime) -> RejectedApplication:
        email = _normalize_email(proof.email)
        application = self._applications.lock_by_code(proof.application_code.strip().upper())
        if application is None or application.user.email != email:
            self._password_hasher.verify_dummy(proof.password)
            raise self._denied()
        if not self._password_hasher.verify(application.user.password_hash, proof.password):
            raise self._denied()
        self._require_rejected(application)
        token = generate_session_token()
        application.resubmit_token_hash = hash_session_token(token)
        application.resubmit_expires_at = now + timedelta(minutes=15)
        fields = ApplicationFields.model_validate(application, from_attributes=True)
        ids = [uuid.UUID(item) for item in fields.workshop_media_ids + fields.certificate_media_ids]
        items = {
            str(asset.id): media_asset_to_item(asset)
            for asset in self._media.get_assets_by_ids(ids)
            if asset.owner_user_id == application.user_id
        }
        result = RejectedApplication(
            application=fields,
            rejection_reason=application.rejection_reason or "",
            token=token,
            workshop_media=[items[k] for k in fields.workshop_media_ids if k in items],
            certificate_media=[items[k] for k in fields.certificate_media_ids if k in items],
        )
        self._applications.commit()
        return result

    @staticmethod
    def _denied() -> WorkshopApplicationError:
        return WorkshopApplicationError(
            status_code=403,
            code="RESUBMIT_DENIED",
            message_key="workshop_apply.errors.resubmit_denied",
        )

    @staticmethod
    def _require_rejected(row: WorkshopApplication) -> None:
        if (
            row.status != WorkshopApplicationStatus.REJECTED
            or row.user.is_active
            or row.user.role != UserRole.ARTISAN
        ):
            raise WorkshopApplicationError(
                status_code=409,
                code="NOT_REJECTED",
                message_key="workshop_apply.errors.not_rejected",
            )

    def authorize_edit(self, code: str, authorization: str, now: datetime) -> WorkshopApplication:
        row = self._applications.lock_by_code(code)
        if row is None:
            raise self._denied()
        self._require_rejected(row)
        if (
            not authorization.startswith("Bearer ")
            or not row.resubmit_token_hash
            or not row.resubmit_expires_at
            or row.resubmit_expires_at <= now
            or not secrets.compare_digest(
                row.resubmit_token_hash, hash_session_token(authorization[7:])
            )
        ):
            raise self._denied()
        return row

    def _validate_fields(
        self,
        payload: ApplicationFields,
        field_errors: dict[str, str],
        owner_id: uuid.UUID | None = None,
    ) -> tuple[dict[str, Any], list[uuid.UUID]]:
        artisan_name = " ".join(payload.artisan_name.split())
        if len(artisan_name) < 2 or len(artisan_name) > 120:
            field_errors["artisan_name"] = "workshop_apply.errors.artisan_name_invalid"

        phone = " ".join(payload.phone.split())
        digits_only = "".join(ch for ch in phone if ch.isdigit())
        if not _PHONE_ALLOWED_RE.fullmatch(phone) or len(digits_only) < 8 or len(digits_only) > 15:
            field_errors["phone"] = "workshop_apply.errors.phone_invalid"

        name_vi = " ".join(payload.name_vi.split())
        if len(name_vi) < 2 or len(name_vi) > 160:
            field_errors["name_vi"] = "workshop_apply.errors.name_vi_invalid"

        address_vi = " ".join(payload.address_vi.split())
        if len(address_vi) < 5 or len(address_vi) > 255:
            field_errors["address_vi"] = "workshop_apply.errors.address_vi_invalid"

        history_vi = (payload.history_vi or "").strip()
        if len(history_vi) < 10 or len(history_vi) > 5000:
            field_errors["history_vi"] = "workshop_apply.errors.history_vi_invalid"

        opening_hours = " ".join(payload.opening_hours.split())
        if len(opening_hours) < 3 or len(opening_hours) > 80:
            field_errors["opening_hours"] = "workshop_apply.errors.opening_hours_invalid"

        latitude: Decimal | None = None
        longitude: Decimal | None = None
        try:
            latitude = parse_coordinate(payload.latitude, minimum=-90, maximum=90)
        except ValueError:
            field_errors["latitude"] = "workshop_apply.errors.latitude_invalid"
        try:
            longitude = parse_coordinate(payload.longitude, minimum=-180, maximum=180)
        except ValueError:
            field_errors["longitude"] = "workshop_apply.errors.longitude_invalid"

        if (
            "latitude" not in field_errors
            and "longitude" not in field_errors
            and (latitude is None) != (longitude is None)
        ):
            field_errors["latitude"] = "workshop_apply.errors.coordinates_pair_required"
            field_errors["longitude"] = "workshop_apply.errors.coordinates_pair_required"

        workshop_uuids = _parse_uuid_list(payload.workshop_media_ids)
        if not workshop_uuids or len(workshop_uuids) > _MAX_MEDIA_PER_GROUP:
            field_errors["workshop_media_ids"] = "workshop_apply.errors.workshop_media_required"

        certificate_uuids = _parse_uuid_list(payload.certificate_media_ids)
        if not certificate_uuids or len(certificate_uuids) > _MAX_MEDIA_PER_GROUP:
            field_errors["certificate_media_ids"] = (
                "workshop_apply.errors.certificate_media_required"
            )

        if field_errors:
            raise WorkshopApplicationError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        assert workshop_uuids is not None
        assert certificate_uuids is not None

        # Accept new uploads and this applicant's existing media in the correct category.
        all_media_ids = [*workshop_uuids, *certificate_uuids]
        assets_by_id = {a.id: a for a in self._media.get_assets_by_ids(all_media_ids)}

        for uid in workshop_uuids:
            asset = assets_by_id.get(uid)
            if (
                asset is None
                or asset.owner_user_id not in (None, owner_id)
                or asset.category != MediaCategory.WORKSHOP.value
            ):
                field_errors["workshop_media_ids"] = "workshop_apply.errors.media_invalid"
                break

        for uid in certificate_uuids:
            asset = assets_by_id.get(uid)
            if (
                asset is None
                or asset.owner_user_id not in (None, owner_id)
                or asset.category != MediaCategory.CERTIFICATE.value
            ):
                field_errors["certificate_media_ids"] = "workshop_apply.errors.media_invalid"
                break

        if field_errors:
            raise WorkshopApplicationError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        fields: dict[str, Any] = dict(
            name_vi=name_vi,
            name_en=_clean_optional(payload.name_en, max_length=160),
            tagline_vi=_clean_optional(payload.tagline_vi, max_length=240),
            tagline_en=_clean_optional(payload.tagline_en, max_length=240),
            artisan_name=artisan_name,
            phone=phone,
            address_vi=address_vi,
            address_en=_clean_optional(payload.address_en, max_length=255),
            history_vi=history_vi,
            history_en=_clean_multiline(payload.history_en),
            opening_hours=opening_hours,
            is_open_now=payload.is_open_now,
            has_experience=payload.has_experience,
            experience_desc_vi=_clean_multiline(payload.experience_desc_vi),
            experience_desc_en=_clean_multiline(payload.experience_desc_en),
            latitude=latitude,
            longitude=longitude,
            workshop_media_ids=[str(uid) for uid in workshop_uuids],
            certificate_media_ids=[str(uid) for uid in certificate_uuids],
        )

        return fields, [uid for uid in all_media_ids if assets_by_id[uid].owner_user_id is None]

    def _claim(self, all_media_ids: list[uuid.UUID], user_id: uuid.UUID) -> None:
        claimed_count = self._media.assign_owner(all_media_ids, user_id)
        if claimed_count != len(all_media_ids):
            self._applications.rollback()
            raise WorkshopApplicationError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors={
                    "workshop_media_ids": "workshop_apply.errors.media_invalid",
                    "certificate_media_ids": "workshop_apply.errors.media_invalid",
                },
            )

    def resubmit(
        self,
        code: str,
        authorization: str,
        now: datetime,
        changes: dict[str, Any],
        success_message: str,
    ) -> WorkshopApplicationResult:
        row = self.authorize_edit(code, authorization, now)
        original = ApplicationFields.model_validate(row, from_attributes=True)
        if changes.keys() - ApplicationFields.model_fields.keys():
            raise WorkshopApplicationError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
            )
        try:
            payload = ApplicationFields.model_validate({**original.model_dump(), **changes})
        except ValidationError as exc:
            raise WorkshopApplicationError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
            ) from exc
        fields, new_media = self._validate_fields(payload, {}, row.user_id)
        self._claim(new_media, row.user_id)
        for key, value in fields.items():
            setattr(row, key, value)
        row.user.full_name = row.artisan_name
        row.status = WorkshopApplicationStatus.PENDING.value
        row.rejection_reason = None
        row.reviewed_by = None
        row.reviewed_at = None
        row.resubmit_expires_at = None
        row.resubmit_token_hash = None
        self._audit.record(
            action=AuditAction.WORKSHOP_APPLICATION_RESUBMITTED,
            actor_user_id=row.user_id,
            target_type="workshop_application",
            target_id=row.application_code,
            details={"status": row.status},
        )
        self._applications.commit()
        return WorkshopApplicationResult(
            id=row.id,
            application_code=row.application_code,
            proposed_slug=row.proposed_slug,
            status=WorkshopApplicationStatus.PENDING,
            message=success_message,
        )

    def submit_application(
        self,
        payload: WorkshopApplicationInput,
        *,
        ip_address: str | None = None,
        user_agent: str | None = None,
        success_message: str = "",
    ) -> WorkshopApplicationResult:
        """Validate and create an inactive Artisan user + Pending application in one transaction."""
        field_errors: dict[str, str] = {}

        normalized_email = _normalize_email(payload.email)
        if normalized_email is None:
            field_errors["email"] = "auth.errors.email_invalid"

        password_error = validate_password_strength(payload.password)
        if password_error is not None:
            field_errors["password"] = password_error

        fields, new_media = self._validate_fields(payload, field_errors)
        assert normalized_email is not None

        if self._auth.get_user_by_email(normalized_email) is not None:
            raise WorkshopApplicationError(
                status_code=409,
                code="EMAIL_ALREADY_REGISTERED",
                message_key="auth.errors.email_exists",
                field_errors={"email": "auth.errors.email_exists"},
            )

        password_hash = self._password_hasher.hash(payload.password)
        try:
            user = self._auth.create_user(
                email=normalized_email,
                full_name=fields["artisan_name"],
                password_hash=password_hash,
                role=UserRole.ARTISAN,
                is_active=False,
            )
        except DuplicateEmailRepositoryError as exc:
            raise WorkshopApplicationError(
                status_code=409,
                code="EMAIL_ALREADY_REGISTERED",
                message_key="auth.errors.email_exists",
                field_errors={"email": "auth.errors.email_exists"},
            ) from exc

        proposed_slug = generate_unique_slug(fields["name_vi"], self._applications.slug_exists)
        application_code = self._next_application_code()

        application = self._applications.create_application(
            application_code=application_code,
            user_id=user.id,
            proposed_slug=proposed_slug,
            **fields,
        )

        self._claim(new_media, user.id)
        self._audit.record(
            action=AuditAction.WORKSHOP_APPLICATION_SUBMITTED.value,
            actor_user_id=user.id,
            actor_email=user.email,
            target_type="workshop_application",
            target_id=application.application_code,
            ip_address=ip_address,
            user_agent=user_agent,
            details={"proposed_slug": proposed_slug, "status": application.status},
            commit=False,
        )
        self._applications.commit()

        return WorkshopApplicationResult(
            id=application.id,
            application_code=application.application_code,
            proposed_slug=application.proposed_slug,
            status=WorkshopApplicationStatus(application.status),
            message=success_message,
        )
