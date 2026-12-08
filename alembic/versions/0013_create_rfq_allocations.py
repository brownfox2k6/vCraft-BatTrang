"""Store workshop allocations and the terms accepted by the buyer."""

import sqlalchemy as sa
from alembic import op

revision = "0013_create_rfq_allocations"
down_revision = "0012_create_rfq_bids"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rfq_allocations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rfq_id", sa.Uuid(), sa.ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "bid_id", sa.Uuid(), sa.ForeignKey("rfq_bids.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column(
            "workshop_id",
            sa.Uuid(),
            sa.ForeignKey("workshops.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("allocated_quantity", sa.Integer(), nullable=False),
        sa.Column("locked_unit_price_vnd", sa.BigInteger(), nullable=False),
        sa.Column("promised_lead_time_days", sa.Integer(), nullable=False),
        sa.Column("completed_quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stage", sa.String(24), nullable=False, server_default="pending"),
        sa.Column(
            "production_batch_id",
            sa.Uuid(),
            sa.ForeignKey("production_batches.id", ondelete="SET NULL"),
            unique=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_allocations_rfq_workshop"),
        sa.CheckConstraint("allocated_quantity > 0", name="ck_rfq_allocations_quantity"),
        sa.CheckConstraint("locked_unit_price_vnd > 0", name="ck_rfq_allocations_price"),
        sa.CheckConstraint("promised_lead_time_days > 0", name="ck_rfq_allocations_days"),
        sa.CheckConstraint(
            "completed_quantity BETWEEN 0 AND allocated_quantity",
            name="ck_rfq_allocations_completed",
        ),
        sa.CheckConstraint(
            "stage IN ('pending','shaping','glazing','firing','completed','delivered')",
            name="ck_rfq_allocations_stage",
        ),
    )
    op.create_index("ix_rfq_allocations_rfq_id", "rfq_allocations", ["rfq_id"])
    op.create_index("ix_rfq_allocations_workshop_id", "rfq_allocations", ["workshop_id"])


def downgrade() -> None:
    op.drop_table("rfq_allocations")
