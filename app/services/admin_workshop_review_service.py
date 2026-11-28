"""Admin service for listing, approving, and rejecting household workshop applications."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel

from app.core.slugs import generate_unique_slug
from app.models.media import MediaAsset
from app.models.workshop import (
    WorkshopApplication,
    WorkshopApplicationStatus,
    WorkshopMediaKind,
)
from app.repositories.auth_repository import AuthRepository
from app.repositories.media_repository import MediaRepository
from app.repositories.workshop_application_repository import WorkshopApplicationRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.services.audit_service import AuditAction, AuditService
from app.services.media_service import MediaAssetItem, media_asset_to_item

_MIN_REJECTION_REASON_LENGTH = 5
_MAX_REJECTION_REASON_LENGTH = 2000


def _default_utc_clock() -> datetime:
    return datetime.now(UTC)


class WorkshopApplicationCounts(BaseModel):
    """Per-status counts shown as badges on the Admin review dashboard."""

    pending: int
    approved: int
    rejected: int
    all: int


class AdminWorkshopApplicationItem(BaseModel):
    """Serialized WorkshopApplication record enriched with 3-size WebP URLs and applicant info."""

    id: uuid.UUID
    application_code: str
    proposed_slug: str
    status: WorkshopApplicationStatus
    name_vi: str
    name_en: str | None
    tagline_vi: str | None
    tagline_en: str | None
    artisan_name: str
    email: str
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
    latitude: Decimal | None
    longitude: Decimal | None
    workshop_media: list[MediaAssetItem]
    certificate_media: list[MediaAssetItem]
    rejection_reason: str | None
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    created_at: datetime
    approved_workshop_id: uuid.UUID | None = None
    approved_workshop_slug: str | None = None


class ApprovedWorkshopSummary(BaseModel):
    """Summary of the newly created Workshop returned on approval."""

    id: uuid.UUID
    slug: str
    name_vi: str
    is_verified: bool
    is_active: bool
    cover_media_id: uuid.UUID | None


class ReviewApplicationResult(BaseModel):
    """Result returned by approve or reject admin endpoints."""

    application: AdminWorkshopApplicationItem
    counts: WorkshopApplicationCounts
    workshop: ApprovedWorkshopSummary | None = None


class RejectApplicationInput(BaseModel):
    """JSON body accepted by POST /api/admin/workshop-applications/{id}/reject."""

    reason: str = ""


class AdminReviewError(Exception):
    """Typed review workflow error carrying HTTP status, machine code, and translation key."""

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


def _parse_media_uuids(raw_ids: list[str]) -> list[uuid.UUID]:
    parsed: list[uuid.UUID] = []
    for raw in raw_ids:
        try:
            parsed.append(uuid.UUID(str(raw)))
        except (ValueError, AttributeError):
            continue
    return parsed


def _parse_status_filter(status_raw: str | None) -> WorkshopApplicationStatus | None:
    if status_raw is None:
        return WorkshopApplicationStatus.PENDING
    cleaned = status_raw.strip().lower()
    if cleaned == "all":
        return None
    if not cleaned:
        raise AdminReviewError(
            status_code=422,
            code="VALIDATION_ERROR",
            message_key="admin_review.errors.invalid_status",
        )
    try:
        return WorkshopApplicationStatus(cleaned)
    except ValueError as exc:
        raise AdminReviewError(
            status_code=422,
            code="VALIDATION_ERROR",
            message_key="admin_review.errors.invalid_status",
        ) from exc


class AdminWorkshopReviewService:
    """Service coordinating Admin listing, approval, and rejection of workshop applications."""

    def __init__(
        self,
        *,
        application_repository: WorkshopApplicationRepository,
        workshop_repository: WorkshopRepository,
        auth_repository: AuthRepository,
        media_repository: MediaRepository,
        audit_service: AuditService,
        clock: Callable[[], datetime] = _default_utc_clock,
    ) -> None:
        self._applications = application_repository
        self._workshops = workshop_repository
        self._auth = auth_repository
        self._media = media_repository
        self._audit = audit_service
        self._clock = clock

    def get_counts(self) -> WorkshopApplicationCounts:
        """Return current counts across pending, approved, rejected, and all applications."""
        raw = self._applications.count_by_status()
        return WorkshopApplicationCounts(
            pending=raw["pending"],
            approved=raw["approved"],
            rejected=raw["rejected"],
            all=raw["all"],
        )

    def _serialize_applications(
        self,
        rows: list[WorkshopApplication],
    ) -> list[AdminWorkshopApplicationItem]:
        if not rows:
            return []

        media_ids: list[uuid.UUID] = []
        seen_media: set[uuid.UUID] = set()
        for row in rows:
            for uid in [
                *_parse_media_uuids(row.workshop_media_ids),
                *_parse_media_uuids(row.certificate_media_ids),
            ]:
                if uid not in seen_media:
                    seen_media.add(uid)
                    media_ids.append(uid)

        assets_by_id: dict[uuid.UUID, MediaAsset] = {
            asset.id: asset for asset in self._media.get_assets_by_ids(media_ids)
        }
        workshops_by_app_id = self._workshops.get_by_application_ids([row.id for row in rows])

        items: list[AdminWorkshopApplicationItem] = []
        for row in rows:
            workshop_media = [
                media_asset_to_item(assets_by_id[uid])
                for uid in _parse_media_uuids(row.workshop_media_ids)
                if uid in assets_by_id
            ]
            certificate_media = [
                media_asset_to_item(assets_by_id[uid])
                for uid in _parse_media_uuids(row.certificate_media_ids)
                if uid in assets_by_id
            ]
            applicant_email = row.user.email if row.user is not None else ""
            linked_workshop = workshops_by_app_id.get(row.id)
            items.append(
                AdminWorkshopApplicationItem(
                    id=row.id,
                    application_code=row.application_code,
                    proposed_slug=row.proposed_slug,
                    status=WorkshopApplicationStatus(row.status),
                    name_vi=row.name_vi,
                    name_en=row.name_en,
                    tagline_vi=row.tagline_vi,
                    tagline_en=row.tagline_en,
                    artisan_name=row.artisan_name,
                    email=applicant_email,
                    phone=row.phone,
                    address_vi=row.address_vi,
                    address_en=row.address_en,
                    history_vi=row.history_vi,
                    history_en=row.history_en,
                    opening_hours=row.opening_hours,
                    is_open_now=row.is_open_now,
                    has_experience=row.has_experience,
                    experience_desc_vi=row.experience_desc_vi,
                    experience_desc_en=row.experience_desc_en,
                    latitude=row.latitude,
                    longitude=row.longitude,
                    workshop_media=workshop_media,
                    certificate_media=certificate_media,
                    rejection_reason=row.rejection_reason,
                    reviewed_by=row.reviewed_by,
                    reviewed_at=row.reviewed_at,
                    created_at=row.created_at,
                    approved_workshop_id=linked_workshop.id if linked_workshop else None,
                    approved_workshop_slug=linked_workshop.slug if linked_workshop else None,
                )
            )
        return items

    def list_applications(
        self,
        *,
        status_filter: str | None = "pending",
    ) -> tuple[list[AdminWorkshopApplicationItem], WorkshopApplicationCounts]:
        """List workshop applications filtered by status alongside dashboard counts."""
        parsed_status = _parse_status_filter(status_filter)
        rows = self._applications.list_by_status(parsed_status)
        counts = self.get_counts()
        return self._serialize_applications(rows), counts

    def approve_application(
        self,
        *,
        application_id: uuid.UUID,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ReviewApplicationResult:
        """Approve a Pending application atomically under a FOR UPDATE row lock."""
        application = self._applications.get_by_id_for_update(application_id)
        if application is None:
            raise AdminReviewError(
                status_code=404,
                code="APPLICATION_NOT_FOUND",
                message_key="admin_review.errors.not_found",
            )
        if application.status != WorkshopApplicationStatus.PENDING.value:
            raise AdminReviewError(
                status_code=409,
                code="APPLICATION_ALREADY_REVIEWED",
                message_key="admin_review.errors.already_reviewed",
            )

        applicant = self._auth.get_user_by_id(application.user_id, for_update=True)
        if applicant is None:
            raise AdminReviewError(
                status_code=404,
                code="APPLICATION_NOT_FOUND",
                message_key="admin_review.errors.not_found",
            )

        reviewed_at = self._clock()
        application.status = WorkshopApplicationStatus.APPROVED.value
        application.rejection_reason = None
        application.reviewed_by = admin_user_id
        application.reviewed_at = reviewed_at
        applicant.is_active = True

        workshop_media_uuids = _parse_media_uuids(application.workshop_media_ids)
        certificate_media_uuids = _parse_media_uuids(application.certificate_media_ids)
        cover_media_id = workshop_media_uuids[0] if workshop_media_uuids else None

        slug = generate_unique_slug(
            application.proposed_slug or application.name_vi,
            self._workshops.slug_exists,
        )
        workshop = self._workshops.create_workshop(
            owner_user_id=applicant.id,
            application_id=application.id,
            slug=slug,
            name_vi=application.name_vi,
            name_en=application.name_en,
            tagline_vi=application.tagline_vi,
            tagline_en=application.tagline_en,
            artisan_name=application.artisan_name,
            phone=application.phone,
            address_vi=application.address_vi,
            address_en=application.address_en,
            history_vi=application.history_vi,
            history_en=application.history_en,
            opening_hours=application.opening_hours,
            is_open_now=application.is_open_now,
            has_experience=application.has_experience,
            experience_desc_vi=application.experience_desc_vi,
            experience_desc_en=application.experience_desc_en,
            latitude=application.latitude,
            longitude=application.longitude,
            cover_media_id=cover_media_id,
            is_verified=True,
            is_active=True,
        )
        self._workshops.add_media_items(
            workshop_id=workshop.id,
            media_asset_ids=workshop_media_uuids,
            kind=WorkshopMediaKind.GALLERY,
            start_order=0,
        )
        self._workshops.add_media_items(
            workshop_id=workshop.id,
            media_asset_ids=certificate_media_uuids,
            kind=WorkshopMediaKind.CERTIFICATE,
            start_order=0,
        )

        self._audit.record(
            action=AuditAction.WORKSHOP_APPLICATION_APPROVED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="workshop_application",
            target_id=str(application.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "application_code": application.application_code,
                "workshop_id": str(workshop.id),
                "workshop_slug": workshop.slug,
                "owner_user_id": str(applicant.id),
            },
            commit=False,
        )
        self._applications.commit()

        serialized = self._serialize_applications([application])[0]
        return ReviewApplicationResult(
            application=serialized,
            counts=self.get_counts(),
            workshop=ApprovedWorkshopSummary(
                id=workshop.id,
                slug=workshop.slug,
                name_vi=workshop.name_vi,
                is_verified=workshop.is_verified,
                is_active=workshop.is_active,
                cover_media_id=workshop.cover_media_id,
            ),
        )

    def reject_application(
        self,
        *,
        application_id: uuid.UUID,
        reason: str,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> ReviewApplicationResult:
        """Reject a Pending application with a mandatory reason while keeping the user inactive."""
        cleaned_reason = " ".join((reason or "").split())
        if (
            len(cleaned_reason) < _MIN_REJECTION_REASON_LENGTH
            or len(cleaned_reason) > _MAX_REJECTION_REASON_LENGTH
        ):
            raise AdminReviewError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors={"reason": "admin_review.errors.reason_invalid"},
            )

        application = self._applications.get_by_id_for_update(application_id)
        if application is None:
            raise AdminReviewError(
                status_code=404,
                code="APPLICATION_NOT_FOUND",
                message_key="admin_review.errors.not_found",
            )
        if application.status != WorkshopApplicationStatus.PENDING.value:
            raise AdminReviewError(
                status_code=409,
                code="APPLICATION_ALREADY_REVIEWED",
                message_key="admin_review.errors.already_reviewed",
            )

        applicant = self._auth.get_user_by_id(application.user_id, for_update=True)
        reviewed_at = self._clock()
        application.status = WorkshopApplicationStatus.REJECTED.value
        application.rejection_reason = cleaned_reason
        application.reviewed_by = admin_user_id
        application.reviewed_at = reviewed_at
        if applicant is not None:
            applicant.is_active = False

        self._audit.record(
            action=AuditAction.WORKSHOP_APPLICATION_REJECTED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="workshop_application",
            target_id=str(application.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={
                "application_code": application.application_code,
                "owner_user_id": str(application.user_id),
                "rejection_reason": cleaned_reason,
            },
            commit=False,
        )
        self._applications.commit()

        serialized = self._serialize_applications([application])[0]
        return ReviewApplicationResult(
            application=serialized,
            counts=self.get_counts(),
            workshop=None,
        )
