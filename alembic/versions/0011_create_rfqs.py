"""create_rfqs

Revision ID: 0011_create_rfqs
Revises: 0010_create_production_batches
Create Date: 2026-12-07 15:06:38.015317
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_create_rfqs"
down_revision: str | Sequence[str] | None = "0010_create_production_batches"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SEQUENCE rfq_code_sequence")
    op.create_table(
        "rfqs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rfq_code", sa.String(length=24), nullable=False),
        sa.Column("buyer_user_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("source_product_id", sa.Uuid(), nullable=True),
        sa.Column("title_vi", sa.String(length=200), nullable=False),
        sa.Column("title_en", sa.String(length=200), nullable=True),
        sa.Column("description_vi", sa.Text(), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("glaze_requirement", sa.String(length=120), nullable=True),
        sa.Column(
            "custom_logo_required", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("deadline", sa.Date(), nullable=False),
        sa.Column("attachment_path", sa.String(length=512), nullable=True),
        sa.Column("attachment_filename", sa.String(length=255), nullable=True),
        sa.Column("attachment_mime", sa.String(length=100), nullable=True),
        sa.Column("attachment_size_bytes", sa.Integer(), nullable=True),
        sa.Column("draft_workshop_ids", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="draft", nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('draft','sent','bidding','accepted',"
            "'in_production','delivered','cancelled')",
            name="ck_rfqs_status",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_rfqs_quantity"),
        sa.ForeignKeyConstraint(["buyer_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["source_product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_rfqs_buyer_user_id"), "rfqs", ["buyer_user_id"], unique=False)
    op.create_index(op.f("ix_rfqs_rfq_code"), "rfqs", ["rfq_code"], unique=True)
    op.create_index(op.f("ix_rfqs_status"), "rfqs", ["status"], unique=False)
    op.create_table(
        "rfq_targets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("rfq_id", sa.Uuid(), nullable=False),
        sa.Column("workshop_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["rfq_id"], ["rfqs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workshop_id"], ["workshops.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rfq_id", "workshop_id", name="uq_rfq_targets_rfq_workshop"),
    )
    op.create_index(op.f("ix_rfq_targets_rfq_id"), "rfq_targets", ["rfq_id"], unique=False)
    op.create_index(
        op.f("ix_rfq_targets_workshop_id"), "rfq_targets", ["workshop_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_rfq_targets_workshop_id"), table_name="rfq_targets")
    op.drop_index(op.f("ix_rfq_targets_rfq_id"), table_name="rfq_targets")
    op.drop_table("rfq_targets")
    op.drop_index(op.f("ix_rfqs_status"), table_name="rfqs")
    op.drop_index(op.f("ix_rfqs_rfq_code"), table_name="rfqs")
    op.drop_index(op.f("ix_rfqs_buyer_user_id"), table_name="rfqs")
    op.drop_table("rfqs")
    op.execute("DROP SEQUENCE rfq_code_sequence")
