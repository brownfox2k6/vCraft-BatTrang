"""Create sealed workshop quotations."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_create_rfq_bids"
down_revision: str | Sequence[str] | None = "0011_create_rfqs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "rfq_bids",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rfq_id", sa.Uuid(), sa.ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "workshop_id",
            sa.Uuid(),
            sa.ForeignKey("workshops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("unit_price_vnd", sa.BigInteger(), nullable=False),
        sa.Column("max_quantity", sa.Integer(), nullable=False),
        sa.Column("lead_time_days", sa.Integer(), nullable=False),
        sa.Column("notes_vi", sa.Text()),
        sa.Column("notes_en", sa.Text()),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_bids_rfq_workshop"),
        sa.CheckConstraint("unit_price_vnd > 0", name="ck_rfq_bids_unit_price"),
        sa.CheckConstraint("max_quantity > 0", name="ck_rfq_bids_quantity"),
        sa.CheckConstraint("lead_time_days > 0", name="ck_rfq_bids_lead_time"),
        sa.CheckConstraint(
            "status IN ('active','withdrawn','accepted','rejected')", name="ck_rfq_bids_status"
        ),
    )
    op.create_index("ix_rfq_bids_rfq_id", "rfq_bids", ["rfq_id"])
    op.create_index("ix_rfq_bids_workshop_id", "rfq_bids", ["workshop_id"])


def downgrade() -> None:
    op.drop_table("rfq_bids")
