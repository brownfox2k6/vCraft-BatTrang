"""Create community news posts managed by Admin."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_create_community_posts"
down_revision: str | Sequence[str] | None = "0008_create_products"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the community_posts table and its filter/order indexes."""
    op.create_table(
        "community_posts",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("visibility", sa.String(length=16), nullable=False, server_default="public"),
        sa.Column("is_pinned", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("title_vi", sa.String(length=200), nullable=False),
        sa.Column("title_en", sa.String(length=200), nullable=True),
        sa.Column("summary_vi", sa.String(length=400), nullable=True),
        sa.Column("summary_en", sa.String(length=400), nullable=True),
        sa.Column("content_vi", sa.Text(), nullable=False),
        sa.Column("content_en", sa.Text(), nullable=True),
        sa.Column(
            "cover_media_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "author_user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "category IN ('material_price', 'power_schedule', 'policy', 'event')",
            name="ck_community_posts_category",
        ),
        sa.CheckConstraint(
            "visibility IN ('public', 'internal')", name="ck_community_posts_visibility"
        ),
    )
    op.create_index("ix_community_posts_slug", "community_posts", ["slug"], unique=True)
    op.create_index("ix_community_posts_category", "community_posts", ["category"])
    op.create_index("ix_community_posts_visibility", "community_posts", ["visibility"])
    op.create_index("ix_community_posts_is_pinned", "community_posts", ["is_pinned"])
    op.create_index("ix_community_posts_published_at", "community_posts", ["published_at"])


def downgrade() -> None:
    """Drop community posts and their indexes."""
    op.drop_index("ix_community_posts_published_at", table_name="community_posts")
    op.drop_index("ix_community_posts_is_pinned", table_name="community_posts")
    op.drop_index("ix_community_posts_visibility", table_name="community_posts")
    op.drop_index("ix_community_posts_category", table_name="community_posts")
    op.drop_index("ix_community_posts_slug", table_name="community_posts")
    op.drop_table("community_posts")
