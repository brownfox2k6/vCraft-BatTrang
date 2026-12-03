"""Create production_batches, batch_products, and batch_milestones tables.

Revision ID: 0010_create_production_batches
Revises: 0009_create_community_posts
Create Date: 2026-12-03 20:58:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_create_production_batches"
down_revision: str | Sequence[str] | None = "0009_create_community_posts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create production batch tracking tables, constraints, and indexes."""
    op.create_table(
        "production_batches",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("batch_code", sa.String(length=32), nullable=False),
        sa.Column(
            "workshop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workshops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "batch_type",
            sa.String(length=24),
            nullable=False,
            server_default="exhibition",
        ),
        sa.Column("title_vi", sa.String(length=200), nullable=False),
        sa.Column("title_en", sa.String(length=200), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column(
            "completed_quantity",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="preparing",
        ),
        sa.Column("completed_at", sa.Date(), nullable=True),
        sa.Column(
            "hero_media_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "batch_type IN ('exhibition', 'rfq_order')",
            name="ck_production_batches_batch_type",
        ),
        sa.CheckConstraint(
            "status IN ('preparing', 'shaping', 'glazing', 'firing', 'completed')",
            name="ck_production_batches_status",
        ),
        sa.CheckConstraint("quantity > 0", name="ck_production_batches_quantity_positive"),
        sa.CheckConstraint(
            "completed_quantity >= 0",
            name="ck_production_batches_completed_non_negative",
        ),
        sa.CheckConstraint(
            "completed_quantity <= quantity",
            name="ck_production_batches_completed_lte_quantity",
        ),
    )
    op.create_index(
        "ix_production_batches_batch_code", "production_batches", ["batch_code"], unique=True
    )
    op.create_index("ix_production_batches_workshop_id", "production_batches", ["workshop_id"])
    op.create_index("ix_production_batches_batch_type", "production_batches", ["batch_type"])
    op.create_index("ix_production_batches_status", "production_batches", ["status"])

    op.create_table(
        "batch_products",
        sa.Column(
            "batch_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("production_batches.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
    )
    op.create_index("ix_batch_products_product_id", "batch_products", ["product_id"])

    op.create_table(
        "batch_milestones",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "batch_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("production_batches.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("milestone_date", sa.Date(), nullable=False),
        sa.Column("title_vi", sa.String(length=180), nullable=False),
        sa.Column("title_en", sa.String(length=180), nullable=True),
        sa.Column("description_vi", sa.Text(), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column(
            "media_asset_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_batch_milestones_batch_id", "batch_milestones", ["batch_id"])


def downgrade() -> None:
    """Drop batch milestones, batch products, and production batches tables."""
    op.drop_index("ix_batch_milestones_batch_id", table_name="batch_milestones")
    op.drop_table("batch_milestones")

    op.drop_index("ix_batch_products_product_id", table_name="batch_products")
    op.drop_table("batch_products")

    op.drop_index("ix_production_batches_status", table_name="production_batches")
    op.drop_index("ix_production_batches_batch_type", table_name="production_batches")
    op.drop_index("ix_production_batches_workshop_id", table_name="production_batches")
    op.drop_index("ix_production_batches_batch_code", table_name="production_batches")
    op.drop_table("production_batches")
