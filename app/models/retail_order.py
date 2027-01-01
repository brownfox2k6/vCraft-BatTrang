"""ORM models for retail direct-purchase orders (COD & VietQR) and order line items."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class RetailPaymentMethod(StrEnum):
    """Supported payment methods for direct retail ceramic orders."""

    COD = "cod"
    BANK_TRANSFER = "bank_transfer"


class RetailPaymentStatus(StrEnum):
    """Payment settlement state tracked per retail order."""

    UNPAID = "unpaid"
    PAID = "paid"


class RetailOrderStatus(StrEnum):
    """Lifecycle states for a single-workshop retail ceramic order."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPING = "shipping"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class RetailOrder(Base):
    """Single-workshop retail order created directly by a Buyer via COD or VietQR."""

    __tablename__ = "retail_orders"
    __table_args__ = (
        CheckConstraint(
            "payment_method IN ('cod', 'bank_transfer')",
            name="ck_retail_orders_payment_method",
        ),
        CheckConstraint(
            "payment_status IN ('unpaid', 'paid')",
            name="ck_retail_orders_payment_status",
        ),
        CheckConstraint(
            "status IN ("
            "'pending', 'confirmed', 'processing', 'shipping', 'delivered', 'cancelled'"
            ")",
            name="ck_retail_orders_status",
        ),
        CheckConstraint("subtotal_vnd >= 0", name="ck_retail_orders_subtotal_nonnegative"),
        CheckConstraint("shipping_fee_vnd >= 0", name="ck_retail_orders_shipping_nonnegative"),
        CheckConstraint("total_vnd > 0", name="ck_retail_orders_total_positive"),
        CheckConstraint(
            "buyer_note IS NULL OR length(buyer_note) <= 500",
            name="ck_retail_orders_buyer_note_len",
        ),
        UniqueConstraint(
            "buyer_user_id",
            "idempotency_key",
            "workshop_id",
            name="uq_retail_orders_buyer_idem_workshop",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_code: Mapped[str] = mapped_column(String(24), unique=True, index=True, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    buyer_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    workshop_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("workshops.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    recipient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    recipient_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    shipping_address: Mapped[str] = mapped_column(String(300), nullable=False)
    buyer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_method: Mapped[str] = mapped_column(String(24), nullable=False)
    payment_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default=RetailPaymentStatus.UNPAID.value,
        server_default=RetailPaymentStatus.UNPAID.value,
    )
    payment_reference: Mapped[str | None] = mapped_column(String(120), unique=True, nullable=True)
    status: Mapped[str] = mapped_column(
        String(24),
        index=True,
        nullable=False,
        default=RetailOrderStatus.PENDING.value,
        server_default=RetailOrderStatus.PENDING.value,
    )
    subtotal_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    shipping_fee_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    total_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cancel_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    items: Mapped[list["RetailOrderItem"]] = relationship(
        "RetailOrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        order_by="RetailOrderItem.id",
    )


class RetailOrderItem(Base):
    """Snapshot line item inside a retail order with optional linked QR ProductionBatch."""

    __tablename__ = "retail_order_items"
    __table_args__ = (
        CheckConstraint("unit_price_vnd > 0", name="ck_retail_order_items_unit_price_positive"),
        CheckConstraint("quantity > 0", name="ck_retail_order_items_quantity_positive"),
        CheckConstraint("line_total_vnd > 0", name="ck_retail_order_items_line_total_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("retail_orders.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    batch_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("production_batches.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    product_name_snapshot_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    product_name_snapshot_en: Mapped[str | None] = mapped_column(String(200), nullable=True)
    unit_price_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    line_total_vnd: Mapped[int] = mapped_column(BigInteger, nullable=False)

    order: Mapped[RetailOrder] = relationship("RetailOrder", back_populates="items")
