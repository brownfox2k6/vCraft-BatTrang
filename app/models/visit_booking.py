"""Visitor appointments at workshops offering a pottery experience."""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class VisitBooking(Base):
    __tablename__ = "workshop_visit_bookings"
    __table_args__ = (
        CheckConstraint("time_slot IN ('morning','afternoon')", name="ck_visits_slot"),
        CheckConstraint("guest_count BETWEEN 1 AND 50", name="ck_visits_guests"),
        CheckConstraint(
            "status IN ('pending','confirmed','completed','cancelled')", name="ck_visits_status"
        ),
        CheckConstraint("length(notes) <= 500", name="ck_visits_notes"),
        CheckConstraint("length(artisan_note) <= 500", name="ck_visits_artisan_note"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    booking_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workshops.id", ondelete="CASCADE"), index=True
    )
    buyer_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    visitor_name: Mapped[str] = mapped_column(String(120))
    visitor_phone: Mapped[str] = mapped_column(String(32))
    visitor_email: Mapped[str | None] = mapped_column(String(255))
    visit_date: Mapped[date] = mapped_column(index=True)
    time_slot: Mapped[str] = mapped_column(String(24))
    guest_count: Mapped[int]
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String(24), default="pending", server_default="pending", index=True
    )
    artisan_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
