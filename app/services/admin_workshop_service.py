"""Admin service for listing, direct provisioning, and locking/unlocking workshops."""

import re
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from email_validator import EmailNotValidError, validate_email
from pydantic import BaseModel

from app.core.security import (
    Argon2PasswordHasher,
    generate_initial_password,
    validate_password_strength,
)
from app.core.slugs import generate_unique_slug
from app.models.auth import User, UserRole
from app.models.workshop import Workshop
from app.repositories.auth_repository import AuthRepository, DuplicateEmailRepositoryError
from app.repositories.workshop_repository import WorkshopRepository
from app.services.audit_service import AuditAction, AuditService

_PHONE_ALLOWED_RE = re.compile(r"^[0-9+\-\s().]{8,32}$")


def _default_utc_clock() -> datetime:
    return datetime.now(UTC)


class WorkshopCounts(BaseModel):
    """Per-status counts shown on the Admin workshop management dashboard."""

    active: int
    locked: int
    all: int


class AdminWorkshopItem(BaseModel):
    """Serialized Workshop record paired with its Artisan owner account info."""

    id: uuid.UUID
    owner_user_id: uuid.UUID
    owner_email: str
    application_id: uuid.UUID | None
    slug: str
    name_vi: str
    name_en: str | None
    artisan_name: str
    phone: str
    address_vi: str
    address_en: str | None
    history_vi: str
    history_en: str | None
    opening_hours: str
    is_open_now: bool
    has_experience: bool
    is_verified: bool
    is_active: bool
    locked_reason: str | None
    locked_at: datetime | None
    created_at: datetime


class ProvisionWorkshopInput(BaseModel):
    """JSON body accepted by POST /api/admin/workshops for direct provisioning."""

    artisan_name: str = ""
    email: str = ""
    phone: str = ""
    name_vi: str = ""
    name_en: str | None = None
    address_vi: str = ""
    address_en: str | None = None
    history_vi: str = ""
    history_en: str | None = None
    opening_hours: str = "08:00 - 17:30"
    is_open_now: bool = True
    has_experience: bool = False
    initial_password: str | None = None


class ProvisionedAccountInfo(BaseModel):
    """One-time handover credentials returned to the Management Board on provisioning."""

    user_id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    initial_password: str
    password_auto_generated: bool


class ProvisionWorkshopResult(BaseModel):
    """Result payload returned after creating an Artisan account + Verified Workshop."""

    workshop: AdminWorkshopItem
    account: ProvisionedAccountInfo
    counts: WorkshopCounts


class LockWorkshopInput(BaseModel):
    """Optional JSON body accepted by POST /api/admin/workshops/{workshop_id}/lock."""

    reason: str | None = None


class WorkshopStatusUpdateResult(BaseModel):
    """Result payload returned after locking or unlocking a Workshop account."""

    workshop: AdminWorkshopItem
    counts: WorkshopCounts
    revoked_sessions: int = 0


class AdminWorkshopError(Exception):
    """Typed Admin workshop workflow error carrying HTTP status, code, and translation keys."""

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


def _normalize_email(raw_email: str) -> str | None:
    cleaned = raw_email.strip()
    if not cleaned:
        return None
    try:
        info = validate_email(cleaned, check_deliverability=False)
    except EmailNotValidError:
        return None
    return info.normalized.lower()


def _parse_status_filter(status_raw: str | None) -> bool | None:
    if status_raw is None:
        return None
    cleaned = status_raw.strip().lower()
    if not cleaned or cleaned == "all":
        return None
    if cleaned == "active":
        return True
    if cleaned == "locked":
        return False
    raise AdminWorkshopError(
        status_code=422,
        code="VALIDATION_ERROR",
        message_key="admin_workshops.errors.invalid_status",
    )


def _to_item(workshop: Workshop, owner: User) -> AdminWorkshopItem:
    return AdminWorkshopItem(
        id=workshop.id,
        owner_user_id=workshop.owner_user_id,
        owner_email=owner.email,
        application_id=workshop.application_id,
        slug=workshop.slug,
        name_vi=workshop.name_vi,
        name_en=workshop.name_en,
        artisan_name=workshop.artisan_name,
        phone=workshop.phone,
        address_vi=workshop.address_vi,
        address_en=workshop.address_en,
        history_vi=workshop.history_vi,
        history_en=workshop.history_en,
        opening_hours=workshop.opening_hours,
        is_open_now=workshop.is_open_now,
        has_experience=workshop.has_experience,
        is_verified=workshop.is_verified,
        is_active=workshop.is_active,
        locked_reason=workshop.locked_reason,
        locked_at=workshop.locked_at,
        created_at=workshop.created_at,
    )


class AdminWorkshopService:
    """Service coordinating Admin household workshop search, provisioning, and lock control."""

    def __init__(
        self,
        *,
        workshop_repository: WorkshopRepository,
        auth_repository: AuthRepository,
        password_hasher: Argon2PasswordHasher,
        audit_service: AuditService,
        clock: Callable[[], datetime] = _default_utc_clock,
    ) -> None:
        self._workshops = workshop_repository
        self._auth = auth_repository
        self._password_hasher = password_hasher
        self._audit = audit_service
        self._clock = clock

    def get_counts(self) -> WorkshopCounts:
        """Return total active, locked, and overall workshop counts."""
        raw = self._workshops.count_by_status()
        return WorkshopCounts(
            active=raw["active"],
            locked=raw["locked"],
            all=raw["all"],
        )

    def list_workshops(
        self,
        *,
        q: str | None = None,
        status_filter: str | None = "all",
    ) -> tuple[list[AdminWorkshopItem], WorkshopCounts]:
        """List workshops filtered by search query and active/locked status alongside counts."""
        is_active_filter = _parse_status_filter(status_filter)
        cleaned_query = " ".join((q or "").split()) or None
        rows = self._workshops.list_workshops_with_owners(
            q=cleaned_query,
            is_active=is_active_filter,
        )
        return [_to_item(workshop, owner) for workshop, owner in rows], self.get_counts()

    def provision_workshop(
        self,
        *,
        payload: ProvisionWorkshopInput,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ProvisionWorkshopResult:
        """Create an active Artisan user and Verified Workshop in a single transaction."""
        field_errors: dict[str, str] = {}

        artisan_name = _clean_single_line(payload.artisan_name, max_length=120)
        if len(artisan_name) < 2:
            field_errors["artisan_name"] = "workshop_apply.errors.artisan_name_invalid"

        normalized_email = _normalize_email(payload.email)
        if normalized_email is None:
            field_errors["email"] = "auth.errors.email_invalid"

        phone = _clean_single_line(payload.phone, max_length=32)
        if not _PHONE_ALLOWED_RE.match(phone):
            field_errors["phone"] = "workshop_apply.errors.phone_invalid"

        name_vi = _clean_single_line(payload.name_vi, max_length=160)
        if len(name_vi) < 2:
            field_errors["name_vi"] = "workshop_apply.errors.name_vi_invalid"

        name_en = _clean_optional_line(payload.name_en, max_length=160)

        address_vi = _clean_single_line(payload.address_vi, max_length=255)
        if len(address_vi) < 5:
            field_errors["address_vi"] = "workshop_apply.errors.address_vi_invalid"

        address_en = _clean_optional_line(payload.address_en, max_length=255)

        history_vi = _clean_multiline(payload.history_vi, max_length=5000) or ""
        if len(history_vi) < 10:
            field_errors["history_vi"] = "workshop_apply.errors.history_vi_invalid"

        history_en = _clean_multiline(payload.history_en, max_length=5000)

        opening_hours = _clean_single_line(payload.opening_hours, max_length=80)
        if len(opening_hours) < 3:
            field_errors["opening_hours"] = "workshop_apply.errors.opening_hours_invalid"

        raw_password = payload.initial_password or ""
        if raw_password.strip():
            plain_password = raw_password
            password_auto_generated = False
            pw_error = validate_password_strength(plain_password)
            if pw_error is not None:
                field_errors["initial_password"] = pw_error
        else:
            plain_password = generate_initial_password(14)
            password_auto_generated = True

        if field_errors:
            raise AdminWorkshopError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        assert normalized_email is not None
        if self._auth.get_user_by_email(normalized_email) is not None:
            raise AdminWorkshopError(
                status_code=409,
                code="EMAIL_ALREADY_EXISTS",
                message_key="auth.errors.email_exists",
                field_errors={"email": "auth.errors.email_exists"},
            )

        password_hash = self._password_hasher.hash(plain_password)
        slug = generate_unique_slug(name_vi, self._workshops.slug_exists)

        try:
            owner = self._auth.create_user(
                email=normalized_email,
                full_name=artisan_name,
                password_hash=password_hash,
                role=UserRole.ARTISAN,
                is_active=True,
            )
            owner.must_change_password = True
            workshop = self._workshops.create_workshop(
                owner_user_id=owner.id,
                application_id=None,
                slug=slug,
                name_vi=name_vi,
                name_en=name_en,
                tagline_vi=None,
                tagline_en=None,
                artisan_name=artisan_name,
                phone=phone,
                address_vi=address_vi,
                address_en=address_en,
                history_vi=history_vi,
                history_en=history_en,
                opening_hours=opening_hours,
                is_open_now=payload.is_open_now,
                has_experience=payload.has_experience,
                experience_desc_vi=None,
                experience_desc_en=None,
                latitude=None,
                longitude=None,
                cover_media_id=None,
                is_verified=True,
                is_active=True,
            )
            # Never log plaintext initial_password in audit_logs.
            self._audit.record(
                action=AuditAction.WORKSHOP_PROVISIONED.value,
                actor_user_id=admin_user_id,
                actor_email=admin_email,
                target_type="workshop",
                target_id=str(workshop.id),
                ip_address=ip_address,
                user_agent=user_agent,
                details={
                    "workshop_slug": workshop.slug,
                    "owner_user_id": str(owner.id),
                    "owner_email": owner.email,
                    "password_auto_generated": password_auto_generated,
                },
                commit=False,
            )
            self._workshops.commit()
        except DuplicateEmailRepositoryError as exc:
            raise AdminWorkshopError(
                status_code=409,
                code="EMAIL_ALREADY_EXISTS",
                message_key="auth.errors.email_exists",
                field_errors={"email": "auth.errors.email_exists"},
            ) from exc

        return ProvisionWorkshopResult(
            workshop=_to_item(workshop, owner),
            account=ProvisionedAccountInfo(
                user_id=owner.id,
                email=owner.email,
                full_name=owner.full_name,
                role=UserRole.ARTISAN,
                initial_password=plain_password,
                password_auto_generated=password_auto_generated,
            ),
            counts=self.get_counts(),
        )

    def _get_workshop_and_owner_for_update(
        self,
        workshop_id: uuid.UUID,
    ) -> tuple[Workshop, User]:
        workshop = self._workshops.get_by_id_for_update(workshop_id)
        if workshop is None:
            raise AdminWorkshopError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="admin_workshops.errors.not_found",
            )
        owner = self._auth.get_user_by_id(workshop.owner_user_id, for_update=True)
        if owner is None:
            raise AdminWorkshopError(
                status_code=404,
                code="WORKSHOP_NOT_FOUND",
                message_key="admin_workshops.errors.not_found",
            )
        return workshop, owner

    def lock_workshop(
        self,
        *,
        workshop_id: uuid.UUID,
        reason: str | None,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> WorkshopStatusUpdateResult:
        """Lock a workshop and its Artisan owner, revoking all active sessions immediately."""
        cleaned_reason: str | None = None
        if reason is not None:
            normalized = " ".join(reason.split())
            if len(normalized) > 255:
                raise AdminWorkshopError(
                    status_code=422,
                    code="VALIDATION_ERROR",
                    message_key="auth.errors.validation_failed",
                    field_errors={"reason": "admin_workshops.errors.reason_too_long"},
                )
            cleaned_reason = normalized or None

        workshop, owner = self._get_workshop_and_owner_for_update(workshop_id)

        now = self._clock()
        workshop.is_active = False
        workshop.locked_reason = cleaned_reason
        workshop.locked_at = now
        owner.is_active = False
        revoked_sessions = self._auth.delete_sessions_for_user(owner.id)

        self._audit.record(
            action=AuditAction.WORKSHOP_LOCKED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="workshop",
            target_id=str(workshop.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "workshop_slug": workshop.slug,
                "owner_user_id": str(owner.id),
                "owner_email": owner.email,
                "locked_reason": cleaned_reason,
                "revoked_sessions": revoked_sessions,
            },
            commit=False,
        )
        self._workshops.commit()

        return WorkshopStatusUpdateResult(
            workshop=_to_item(workshop, owner),
            counts=self.get_counts(),
            revoked_sessions=revoked_sessions,
        )

    def unlock_workshop(
        self,
        *,
        workshop_id: uuid.UUID,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> WorkshopStatusUpdateResult:
        """Unlock a workshop and re-enable its Artisan owner account."""
        workshop, owner = self._get_workshop_and_owner_for_update(workshop_id)

        previous_reason = workshop.locked_reason
        workshop.is_active = True
        workshop.locked_reason = None
        workshop.locked_at = None
        owner.is_active = True

        self._audit.record(
            action=AuditAction.WORKSHOP_UNLOCKED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="workshop",
            target_id=str(workshop.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "workshop_slug": workshop.slug,
                "owner_user_id": str(owner.id),
                "owner_email": owner.email,
                "previous_locked_reason": previous_reason,
            },
            commit=False,
        )
        self._workshops.commit()

        return WorkshopStatusUpdateResult(
            workshop=_to_item(workshop, owner),
            counts=self.get_counts(),
            revoked_sessions=0,
        )
