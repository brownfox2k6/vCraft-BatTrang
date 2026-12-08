"""Buyer requests for quotations and the workshops invited to quote."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class RfqStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    BIDDING = "bidding"
    ACCEPTED = "accepted"
    IN_PRODUCTION = "in_production"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class Rfq(Base):
    __tablename__ = "rfqs"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_rfqs_quantity"),
        CheckConstraint(
            "status IN ('draft','sent','bidding','accepted',"
            "'in_production','delivered','cancelled')",
            name="ck_rfqs_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rfq_code: Mapped[str] = mapped_column(String(24), unique=True, index=True)
    buyer_user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    source_product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL")
    )
    title_vi: Mapped[str] = mapped_column(String(200))
    title_en: Mapped[str | None] = mapped_column(String(200))
    description_vi: Mapped[str] = mapped_column(Text)
    description_en: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    glaze_requirement: Mapped[str | None] = mapped_column(String(120))
    custom_logo_required: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )
    deadline: Mapped[date] = mapped_column(Date)
    attachment_path: Mapped[str | None] = mapped_column(String(512))
    attachment_filename: Mapped[str | None] = mapped_column(String(255))
    attachment_mime: Mapped[str | None] = mapped_column(String(100))
    attachment_size_bytes: Mapped[int | None] = mapped_column(Integer)
    # A draft selection grants no workshop access. Only sending creates invitations.
    draft_workshop_ids: Mapped[list[str] | None] = mapped_column(JSON(none_as_null=True))
    targets: Mapped[list["RfqTarget"]] = relationship(lazy="selectin", passive_deletes=True)
    status: Mapped[str] = mapped_column(
        String(24), default=RfqStatus.DRAFT.value, server_default="draft", index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RfqTarget(Base):
    __tablename__ = "rfq_targets"
    __table_args__ = (
        UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_targets_rfq_workshop"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workshops.id", ondelete="CASCADE"), index=True
    )


class RfqBid(Base):
    """One sealed quotation per invited workshop and request."""

    __tablename__ = "rfq_bids"
    __table_args__ = (
        UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_bids_rfq_workshop"),
        CheckConstraint("unit_price_vnd > 0", name="ck_rfq_bids_unit_price"),
        CheckConstraint("max_quantity > 0", name="ck_rfq_bids_quantity"),
        CheckConstraint("lead_time_days > 0", name="ck_rfq_bids_lead_time"),
        CheckConstraint(
            "status IN ('active','withdrawn','accepted','rejected')", name="ck_rfq_bids_status"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workshops.id", ondelete="CASCADE"), index=True
    )
    unit_price_vnd: Mapped[int] = mapped_column(BigInteger)
    max_quantity: Mapped[int] = mapped_column(Integer)
    lead_time_days: Mapped[int] = mapped_column(Integer)
    notes_vi: Mapped[str | None] = mapped_column(Text)
    notes_en: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="active", server_default="active")
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class RfqActivityLog(Base):
    """Bilingual production event on an RFQ timeline."""

    __tablename__ = "rfq_activity_logs"
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    workshop_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("workshops.id", ondelete="SET NULL")
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    message_vi: Mapped[str] = mapped_column(String(255))
    message_en: Mapped[str] = mapped_column(String(255))
    media_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("media_assets.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class RfqAllocation(Base):
    """Workshop commitment at the price and lead time accepted by the buyer."""

    __tablename__ = "rfq_allocations"
    __table_args__ = (
        UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_allocations_rfq_workshop"),
        CheckConstraint("allocated_quantity > 0", name="ck_rfq_allocations_quantity"),
        CheckConstraint("locked_unit_price_vnd > 0", name="ck_rfq_allocations_price"),
        CheckConstraint("promised_lead_time_days > 0", name="ck_rfq_allocations_days"),
        CheckConstraint(
            "completed_quantity BETWEEN 0 AND allocated_quantity",
            name="ck_rfq_allocations_completed",
        ),
        CheckConstraint(
            "stage IN ('pending','shaping','glazing','firing','completed','delivered')",
            name="ck_rfq_allocations_stage",
        ),
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    rfq_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfqs.id", ondelete="CASCADE"), index=True)
    bid_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rfq_bids.id", ondelete="RESTRICT"))
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workshops.id", ondelete="RESTRICT"), index=True
    )
    allocated_quantity: Mapped[int] = mapped_column(Integer)
    locked_unit_price_vnd: Mapped[int] = mapped_column(BigInteger)
    promised_lead_time_days: Mapped[int] = mapped_column(Integer)
    completed_quantity: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    stage: Mapped[str] = mapped_column(String(24), default="pending", server_default="pending")
    production_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("production_batches.id", ondelete="SET NULL"), unique=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
