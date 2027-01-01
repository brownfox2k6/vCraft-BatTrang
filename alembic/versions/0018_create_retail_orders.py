"""Create retail_orders and retail_order_items tables for COD & VietQR retail checkout."""

import sqlalchemy as sa
from alembic import op

revision = "0018_create_retail_orders"
down_revision = "0017_add_workshop_bank_and_product_stock"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retail_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_code", sa.String(length=24), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column(
            "buyer_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "workshop_id",
            sa.Uuid(),
            sa.ForeignKey("workshops.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("recipient_name", sa.String(length=120), nullable=False),
        sa.Column("recipient_phone", sa.String(length=32), nullable=False),
        sa.Column("shipping_address", sa.String(length=300), nullable=False),
        sa.Column("buyer_note", sa.Text(), nullable=True),
        sa.Column("payment_method", sa.String(length=24), nullable=False),
        sa.Column(
            "payment_status",
            sa.String(length=24),
            nullable=False,
            server_default="unpaid",
        ),
        sa.Column("payment_reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("subtotal_vnd", sa.BigInteger(), nullable=False),
        sa.Column("shipping_fee_vnd", sa.BigInteger(), nullable=False),
        sa.Column("total_vnd", sa.BigInteger(), nullable=False),
        sa.Column("cancel_reason", sa.String(length=300), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "payment_method IN ('cod', 'bank_transfer')",
            name="ck_retail_orders_payment_method",
        ),
        sa.CheckConstraint(
            "payment_status IN ('unpaid', 'paid')",
            name="ck_retail_orders_payment_status",
        ),
        sa.CheckConstraint(
            "status IN ("
            "'pending', 'confirmed', 'processing', 'shipping', 'delivered', 'cancelled'"
            ")",
            name="ck_retail_orders_status",
        ),
        sa.CheckConstraint("subtotal_vnd >= 0", name="ck_retail_orders_subtotal_nonnegative"),
        sa.CheckConstraint("shipping_fee_vnd >= 0", name="ck_retail_orders_shipping_nonnegative"),
        sa.CheckConstraint("total_vnd > 0", name="ck_retail_orders_total_positive"),
        sa.CheckConstraint(
            "buyer_note IS NULL OR length(buyer_note) <= 500",
            name="ck_retail_orders_buyer_note_len",
        ),
        sa.UniqueConstraint("payment_reference", name="uq_retail_orders_payment_reference"),
        sa.UniqueConstraint(
            "buyer_user_id",
            "idempotency_key",
            "workshop_id",
            name="uq_retail_orders_buyer_idem_workshop",
        ),
    )
    op.create_index("ix_retail_orders_order_code", "retail_orders", ["order_code"], unique=True)
    op.create_index("ix_retail_orders_buyer_user_id", "retail_orders", ["buyer_user_id"])
    op.create_index("ix_retail_orders_workshop_id", "retail_orders", ["workshop_id"])
    op.create_index("ix_retail_orders_status", "retail_orders", ["status"])

    op.create_table(
        "retail_order_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "order_id",
            sa.Uuid(),
            sa.ForeignKey("retail_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Uuid(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "batch_id",
            sa.Uuid(),
            sa.ForeignKey("production_batches.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("product_name_snapshot_vi", sa.String(length=200), nullable=False),
        sa.Column("product_name_snapshot_en", sa.String(length=200), nullable=True),
        sa.Column("unit_price_vnd", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_vnd", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("unit_price_vnd > 0", name="ck_retail_order_items_unit_price_positive"),
        sa.CheckConstraint("quantity > 0", name="ck_retail_order_items_quantity_positive"),
        sa.CheckConstraint("line_total_vnd > 0", name="ck_retail_order_items_line_total_positive"),
    )
    op.create_index("ix_retail_order_items_order_id", "retail_order_items", ["order_id"])
    op.create_index("ix_retail_order_items_product_id", "retail_order_items", ["product_id"])
    op.create_index("ix_retail_order_items_batch_id", "retail_order_items", ["batch_id"])


def downgrade() -> None:
    op.drop_table("retail_order_items")
    op.drop_table("retail_orders")
