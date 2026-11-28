"""Create workshops and workshop_media tables for approved artisan profiles.

Revision ID: 0006_create_workshops
Revises: 0005_workshop_applications
Create Date: 2026-11-28 21:58:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_create_workshops"
down_revision: str | Sequence[str] | None = "0005_workshop_applications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workshops and workshop_media tables with unique/check constraints and indexes."""
    op.create_table(
        "workshops",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("application_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("slug", sa.String(length=140), nullable=False),
        sa.Column("name_vi", sa.String(length=160), nullable=False),
        sa.Column("name_en", sa.String(length=160), nullable=True),
        sa.Column("tagline_vi", sa.String(length=240), nullable=True),
        sa.Column("tagline_en", sa.String(length=240), nullable=True),
        sa.Column("artisan_name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("address_vi", sa.String(length=255), nullable=False),
        sa.Column("address_en", sa.String(length=255), nullable=True),
        sa.Column("history_vi", sa.Text(), nullable=False),
        sa.Column("history_en", sa.Text(), nullable=True),
        sa.Column("opening_hours", sa.String(length=80), nullable=False),
        sa.Column("is_open_now", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("has_experience", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("experience_desc_vi", sa.Text(), nullable=True),
        sa.Column("experience_desc_en", sa.Text(), nullable=True),
        sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("cover_media_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)",
            name="ck_workshops_latitude",
        ),
        sa.CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_workshops_longitude",
        ),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["application_id"], ["workshop_applications.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["cover_media_id"], ["media_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_user_id", name="uq_workshops_owner_user_id"),
        sa.UniqueConstraint("application_id", name="uq_workshops_application_id"),
    )
    op.create_index("ix_workshops_slug", "workshops", ["slug"], unique=True)

    op.create_table(
        "workshop_media",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workshop_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("media_asset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('gallery', 'certificate')",
            name="ck_workshop_media_kind",
        ),
        sa.ForeignKeyConstraint(["workshop_id"], ["workshops.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["media_asset_id"], ["media_assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workshop_media_workshop_id", "workshop_media", ["workshop_id"], unique=False
    )


def downgrade() -> None:
    """Drop workshop_media and workshops tables and indexes."""
    op.drop_index("ix_workshop_media_workshop_id", table_name="workshop_media")
    op.drop_table("workshop_media")
    op.drop_index("ix_workshops_slug", table_name="workshops")
    op.drop_table("workshops")
