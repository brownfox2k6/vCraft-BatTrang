"""Audit logging service for authentication and sensitive administrative events."""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel

from app.models.audit import AuditLog
from app.repositories.audit_repository import AuditRepository


class AuditAction(StrEnum):
    """Canonical audit event action names."""

    AUTH_REGISTER = "auth.register"
    AUTH_LOGIN_SUCCESS = "auth.login_success"
    AUTH_LOGIN_FAILED = "auth.login_failed"
    AUTH_LOGOUT = "auth.logout"
    PASSWORD_CHANGED = "auth.password_changed"
    WORKSHOP_APPLICATION_SUBMITTED = "workshop_application.submitted"
    WORKSHOP_APPLICATION_RESUBMITTED = "workshop_application.resubmitted"
    WORKSHOP_APPLICATION_APPROVED = "workshop_application.approved"
    WORKSHOP_APPLICATION_REJECTED = "workshop_application.rejected"
    WORKSHOP_PROVISIONED = "workshop.provisioned"
    WORKSHOP_LOCKED = "workshop.locked"
    WORKSHOP_UNLOCKED = "workshop.unlocked"
    WORKSHOP_PROFILE_UPDATED = "workshop.profile_updated"
    VISIT_BOOKED = "visit.booked"
    VISIT_STATUS_CHANGED = "visit.status_changed"
    NEWS_CREATED = "news.created"
    RFQ_CANCELLED = "rfq.cancelled"
    RFQ_ACCEPTED = "rfq.accepted"
    RFQ_PRODUCTION_STARTED = "rfq.production_started"
    RFQ_DELIVERED = "rfq.delivered"
    RFQ_ALLOCATION_ADJUSTED = "rfq.allocation_adjusted"
    RFQ_WORKSHOPS_INVITED = "rfq.workshops_invited"
    RFQ_BID_SUBMITTED = "rfq.bid_submitted"
    RFQ_BID_UPDATED = "rfq.bid_updated"
    RFQ_BID_WITHDRAWN = "rfq.bid_withdrawn"
    NEWS_UPDATED = "news.updated"
    NEWS_DELETED = "news.deleted"
    PRODUCT_CREATED = "product.created"
    PRODUCT_UPDATED = "product.updated"
    PRODUCT_DELETED = "product.deleted"
    BATCH_CREATED = "batch.created"
    BATCH_UPDATED = "batch.updated"
    BATCH_DELETED = "batch.deleted"
    BATCH_MILESTONE_CREATED = "batch_milestone.created"
    BATCH_MILESTONE_UPDATED = "batch_milestone.updated"
    BATCH_MILESTONE_DELETED = "batch_milestone.deleted"
    ORDER_CREATED = "order.created"
    ORDER_PAYMENT_CONFIRMED = "order.payment_confirmed"
    ORDER_STATUS_CHANGED = "order.status_changed"
    ORDER_BATCH_LINKED = "order.batch_linked"
    ORDER_CANCELLED = "order.cancelled"


class AuditLogEntry(BaseModel):
    """Serialized audit log record returned by admin inspection APIs."""

    id: uuid.UUID
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: str | None
    ip_address: str | None
    user_agent: str | None
    details: dict[str, Any]
    created_at: datetime
    created_at_display: str = ""


def _default_utc_clock() -> datetime:
    return datetime.now(UTC)


def _to_entry(row: AuditLog) -> AuditLogEntry:
    return AuditLogEntry(
        id=row.id,
        actor_user_id=row.actor_user_id,
        actor_email=row.actor_email,
        action=row.action,
        target_type=row.target_type,
        target_id=row.target_id,
        ip_address=row.ip_address,
        user_agent=row.user_agent,
        details=dict(row.details) if row.details else {},
        created_at=row.created_at,
    )


class AuditService:
    """Service recording and listing security/admin audit events."""

    def __init__(
        self,
        repository: AuditRepository,
        clock: Callable[[], datetime] = _default_utc_clock,
    ) -> None:
        self._repository = repository
        self._clock = clock

    def record(
        self,
        *,
        action: str,
        actor_user_id: uuid.UUID | None = None,
        actor_email: str | None = None,
        target_type: str | None = None,
        target_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
        details: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> AuditLogEntry:
        """Persist an audit event; set commit=True when called outside an existing transaction."""
        row = self._repository.create_log(
            action=action,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            target_type=target_type,
            target_id=target_id,
            ip_address=ip_address,
            user_agent=user_agent,
            details=details,
            created_at=self._clock(),
        )
        if commit:
            self._repository.commit()
        return _to_entry(row)

    def list_recent(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        action: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        actor_email: str | None = None,
        target_type: str | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
    ) -> tuple[list[AuditLogEntry], int]:
        """Return recent audit entries bounded to a safe page size."""
        clamped_limit = max(1, min(limit, 200))
        clamped_offset = max(0, offset)
        rows, total = self._repository.list_recent(
            limit=clamped_limit,
            offset=clamped_offset,
            action=action,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            target_type=target_type,
            from_date=from_date,
            to_date=to_date,
        )
        return [_to_entry(row) for row in rows], total
