"""ORM models for ceramic production batches, batch-product links, and milestone logs."""

import uuid
from datetime import date, datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class BatchType(StrEnum):
    """Distinguishes public exhibition kiln batches from RFQ wholesale order batches."""

    EXHIBITION = "exhibition"
    RFQ_ORDER = "rfq_order"


class BatchStatus(StrEnum):
    """Canonical ceramic kiln production stages for a batch."""

    PREPARING = "preparing"
    SHAPING = "shaping"
    GLAZING = "glazing"
    FIRING = "firing"
    COMPLETED = "completed"


class ProductionBatch(Base):
    """Ceramic production batch owned by a verified workshop, traceable by unique BT-xxx code."""

    __tablename__ = "production_batches"
    __table_args__ = (
        CheckConstraint(
            "batch_type IN ('exhibition', 'rfq_order')",
            name="ck_production_batches_batch_type",
        ),
        CheckConstraint(
            "status IN ('preparing', 'shaping', 'glazing', 'firing', 'completed')",
            name="ck_production_batches_status",
        ),
        CheckConstraint("quantity > 0", name="ck_production_batches_quantity_positive"),
        CheckConstraint(
            "completed_quantity >= 0",
            name="ck_production_batches_completed_non_negative",
        ),
        CheckConstraint(
            "completed_quantity <= quantity",
            name="ck_production_batches_completed_lte_quantity",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_code: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workshops.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    batch_type: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=BatchType.EXHIBITION.value,
        server_default=BatchType.EXHIBITION.value,
        index=True,
    )
    title_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    title_en: Mapped[str | None] = mapped_column(String(200), nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=BatchStatus.PREPARING.value,
        server_default=BatchStatus.PREPARING.value,
        index=True,
    )
    completed_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    hero_media_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    batch_products: Mapped[list["BatchProduct"]] = relationship(
        back_populates="batch",
        cascade="all, delete-orphan",
    )
    milestones: Mapped[list["BatchMilestone"]] = relationship(
        back_populates="batch",
        order_by=(
            "(BatchMilestone.sort_order.asc(), "
            "BatchMilestone.milestone_date.asc(), "
            "BatchMilestone.created_at.asc())"
        ),
        cascade="all, delete-orphan",
    )


class BatchProduct(Base):
    """Many-to-many link associating ceramic products of a workshop with a production batch."""

    __tablename__ = "batch_products"

    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_batches.id", ondelete="CASCADE"),
        primary_key=True,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="CASCADE"),
        primary_key=True,
        index=True,
    )

    batch: Mapped[ProductionBatch] = relationship(back_populates="batch_products")


class BatchMilestone(Base):
    """Chronological kiln & craftsmanship milestone entry belonging to a production batch."""

    __tablename__ = "batch_milestones"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_batches.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    milestone_date: Mapped[date] = mapped_column(Date, nullable=False)
    title_vi: Mapped[str] = mapped_column(String(180), nullable=False)
    title_en: Mapped[str | None] = mapped_column(String(180), nullable=True)
    description_vi: Mapped[str] = mapped_column(Text, nullable=False)
    description_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    media_asset_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("media_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    batch: Mapped[ProductionBatch] = relationship(back_populates="milestones")
