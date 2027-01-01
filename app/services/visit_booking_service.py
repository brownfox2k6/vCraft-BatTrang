"""Visit scheduling and workshop check-in tickets."""

import secrets
from datetime import date, datetime, timedelta
from io import BytesIO
from string import ascii_uppercase, digits
from typing import Literal
from uuid import UUID

import qrcode
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from qrcode.image.pil import PilImage
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.i18n.formatting import VIETNAM_TZ
from app.models.auth import User, UserRole
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.guards import ApiGuardError
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser


def visit_window(now: datetime) -> tuple[date, date]:
    today = now.astimezone(VIETNAM_TZ).date()
    return today, today + timedelta(days=90)


def visit_error(status: int, key: str) -> ApiGuardError:
    return ApiGuardError(
        status_code=status, code=f"VISIT_{key.upper()}", message_key=f"visits.errors.{key}"
    )


class VisitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    visitor_name: str = Field(min_length=1, max_length=120)
    visitor_phone: str = Field(pattern=r"^[0-9]{8,15}$")
    visitor_email: EmailStr | None = Field(default=None, max_length=255)
    visit_date: date
    time_slot: Literal["morning", "afternoon"]
    guest_count: int = Field(strict=True, ge=1, le=50)
    notes: str | None = Field(default=None, max_length=500)

    def check_date(self, now: datetime) -> None:
        start, end = visit_window(now)
        if not start <= self.visit_date <= end:
            raise visit_error(422, "date")


VisitStatus = Literal["pending", "confirmed", "completed", "cancelled"]
TRANSITIONS = {"pending": ("confirmed", "cancelled"), "confirmed": ("completed", "cancelled")}


class VisitDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: VisitStatus
    artisan_note: str | None = Field(default=None, max_length=500)

    def check_transition(self, current: str) -> None:
        if self.status not in TRANSITIONS.get(current, ()):
            raise visit_error(409, "state")


def ticket_contact(
    booking: VisitBooking, owner_id: UUID, viewer: AuthenticatedUser | None
) -> tuple[str, str | None]:
    phone, email = booking.visitor_phone, booking.visitor_email
    if viewer and (viewer.role == UserRole.ADMIN or viewer.id in (booking.buyer_user_id, owner_id)):
        return phone, email
    masked_email = f"{email[0]}***@{email.rsplit('@', 1)[1][0]}***" if email else None
    return f"{phone[:3]}***{phone[-3:]}", masked_email


def ticket_path(code: str) -> str:
    return f"/dat-lich/{code}"


def checkin_qr(public_base_url: str, code: str) -> bytes:
    image = qrcode.make(
        public_base_url.rstrip("/") + ticket_path(code),
        image_factory=PilImage,
        box_size=8,
        border=4,
    )
    buffer = BytesIO()
    image.save(buffer)
    return buffer.getvalue()


VisitFilter = Literal["pending", "confirmed", "completed", "cancelled", "all"]


class TicketLink(BaseModel):
    booking_code: str
    ticket_url: str
    status: VisitStatus


class ArtisanVisit(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    booking_code: str
    visitor_name: str
    visitor_phone: str
    visitor_email: str | None
    visit_date: date
    time_slot: str
    guest_count: int
    notes: str | None
    status: VisitStatus
    artisan_note: str | None


def create_visit(
    db: Session,
    audit: AuditService,
    slug: str,
    visitor: AuthenticatedUser | None,
    payload: VisitRequest,
    now: datetime,
) -> TicketLink:
    if visitor and visitor.role != UserRole.BUYER:
        raise ApiGuardError(status_code=403, code="FORBIDDEN", message_key="auth.errors.forbidden")
    payload.check_date(now)
    workshop_id = db.scalar(
        select(Workshop.id)
        .join(User, User.id == Workshop.owner_user_id)
        .where(
            Workshop.slug == slug,
            *WorkshopRepository.public_filter(),
            Workshop.has_experience.is_(True),
            User.is_active.is_(True),
        )
        .with_for_update(read=True)
    )
    if not workshop_id:
        raise visit_error(404, "unavailable")
    buyer_id = visitor.id if visitor else None
    year = now.astimezone(VIETNAM_TZ).year
    # Let the unique index arbitrate concurrent code collisions without rolling back the audit.
    for _ in range(5):
        suffix = "".join(secrets.choice(ascii_uppercase + digits) for _ in range(4))
        code = f"TV-{year}-{suffix}"
        booking_id = db.scalar(
            insert(VisitBooking)
            .values(
                **payload.model_dump(),
                workshop_id=workshop_id,
                booking_code=code,
                buyer_user_id=buyer_id,
            )
            .on_conflict_do_nothing(index_elements=[VisitBooking.booking_code])
            .returning(VisitBooking.id)
        )
        if booking_id:
            audit.record(
                action=AuditAction.VISIT_BOOKED,
                actor_user_id=buyer_id,
                target_type="visit_booking",
                target_id=str(booking_id),
                details={"workshop_id": str(workshop_id), "status": "pending"},
            )
            db.commit()
            return TicketLink(booking_code=code, ticket_url=ticket_path(code), status="pending")
    raise visit_error(503, "retry")


def artisan_visits(db: Session, owner_id: UUID, status: VisitFilter) -> list[ArtisanVisit]:
    query = select(VisitBooking).join(Workshop).where(Workshop.owner_user_id == owner_id)
    if status != "all":
        query = query.where(VisitBooking.status == status)
    rows = db.scalars(
        query.order_by(
            VisitBooking.visit_date, VisitBooking.time_slot.desc(), VisitBooking.created_at
        )
    )
    return [ArtisanVisit.model_validate(row) for row in rows]


def decide_visit(
    db: Session, audit: AuditService, owner_id: UUID, booking_id: UUID, decision: VisitDecision
) -> ArtisanVisit:
    row = db.scalar(
        select(VisitBooking)
        .join(Workshop)
        .where(VisitBooking.id == booking_id, Workshop.owner_user_id == owner_id)
        .with_for_update()
    )
    if row is None:
        raise visit_error(404, "missing")
    decision.check_transition(row.status)
    previous = row.status
    row.status = decision.status
    if "artisan_note" in decision.model_fields_set:
        row.artisan_note = decision.artisan_note or None
    audit.record(
        action=AuditAction.VISIT_STATUS_CHANGED,
        actor_user_id=owner_id,
        target_type="visit_booking",
        target_id=str(row.id),
        details={"previous_status": previous, "status": row.status},
    )
    result = ArtisanVisit.model_validate(row)
    db.commit()
    return result
