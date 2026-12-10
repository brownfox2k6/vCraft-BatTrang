"""Repository for persisting and querying security/administrative audit logs."""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.i18n.formatting import VIETNAM_TZ
from app.models.audit import AuditLog


class AuditRepository:
    """Database persistence layer for audit_logs records."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def create_log(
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
        created_at: datetime | None = None,
    ) -> AuditLog:
        """Stage a new AuditLog row in the current DB session."""
        entry = AuditLog(
            actor_user_id=actor_user_id,
            actor_email=actor_email[:255] if actor_email else None,
            action=action[:64],
            target_type=target_type[:64] if target_type else None,
            target_id=target_id[:128] if target_id else None,
            ip_address=ip_address[:45] if ip_address else None,
            user_agent=user_agent[:512] if user_agent else None,
            details=details or {},
        )
        if created_at is not None:
            entry.created_at = created_at
        self._session.add(entry)
        self._session.flush()
        return entry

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
    ) -> tuple[list[AuditLog], int]:
        """Return recent audit logs ordered newest-first with optional filters."""
        stmt = select(AuditLog)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if actor_user_id is not None:
            stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
        if actor_email:
            stmt = stmt.where(func.lower(AuditLog.actor_email) == actor_email.strip().lower())
        if target_type:
            stmt = stmt.where(AuditLog.target_type == target_type.strip())
        if from_date:
            stmt = stmt.where(
                AuditLog.created_at >= datetime.combine(from_date, time.min, VIETNAM_TZ)
            )
        if to_date:
            stmt = stmt.where(
                AuditLog.created_at <= datetime.combine(to_date, time.max, VIETNAM_TZ)
            )
        total = self._session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        page = (
            stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self._session.scalars(page)), total

    def commit(self) -> None:
        """Commit the current database transaction."""
        self._session.commit()
