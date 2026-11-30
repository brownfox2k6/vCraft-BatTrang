"""Create categories, products, and product_media tables with default Bát Tràng categories.

Revision ID: 0008_create_products
Revises: 0007_add_workshop_lock_fields
Create Date: 2026-12-01 01:10:00
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_create_products"
down_revision: str | Sequence[str] | None = "0007_add_workshop_lock_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEED_CATEGORIES: tuple[tuple[uuid.UUID, str, str, str, int], ...] = (
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.am-chen"),
        "am-chen",
        "Ấm chén",
        "Tea Sets",
        1,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.binh-hoa"),
        "binh-hoa",
        "Bình hoa",
        "Vases",
        2,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.do-tho"),
        "do-tho",
        "Đồ thờ",
        "Altar Ceramics",
        3,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.coc-qua-tang"),
        "coc-qua-tang",
        "Cốc quà tặng",
        "Gift Mugs",
        4,
    ),
    (
        uuid.uuid5(uuid.NAMESPACE_DNS, "vcraft.battrang.category.bat-dia"),
        "bat-dia",
        "Bát đĩa",
        "Tableware",
        5,
    ),
)


def upgrade() -> None:
    """Create categories, products, and product_media tables and seed core categories."""
    categories_table = op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name_vi", sa.String(length=120), nullable=False),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_index("ix_categories_slug", "categories", ["slug"], unique=True)

    op.bulk_insert(
        categories_table,
        [
            {
                "id": cat_id,
                "slug": slug,
                "name_vi": name_vi,
                "name_en": name_en,
                "sort_order": sort_order,
            }
            for cat_id, slug, name_vi, name_en, sort_order in _SEED_CATEGORIES
        ],
    )

    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "workshop_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("workshops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=180), nullable=False),
        sa.Column("name_vi", sa.String(length=200), nullable=False),
        sa.Column("name_en", sa.String(length=200), nullable=True),
        sa.Column("description_vi", sa.Text(), nullable=False),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("glaze_type", sa.String(length=40), nullable=False),
        sa.Column("price_vnd", sa.BigInteger(), nullable=False),
        sa.Column("dimensions", sa.String(length=120), nullable=True),
        sa.Column(
            "cover_media_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("is_published", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.text("false")),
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
            "glaze_type IN ('men_lam', 'men_ran', 'men_ngoc', 'gom_moc', 'men_nau', 'men_khac')",
            name="ck_products_glaze_type",
        ),
        sa.CheckConstraint("price_vnd > 0", name="ck_products_price_vnd_positive"),
    )
    op.create_index("ix_products_workshop_id", "products", ["workshop_id"], unique=False)
    op.create_index("ix_products_category_id", "products", ["category_id"], unique=False)
    op.create_index("ix_products_slug", "products", ["slug"], unique=True)
    op.create_index("ix_products_glaze_type", "products", ["glaze_type"], unique=False)
    op.create_index("ix_products_is_published", "products", ["is_published"], unique=False)
    op.create_index("ix_products_is_featured", "products", ["is_featured"], unique=False)

    op.create_table(
        "product_media",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "product_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("products.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "media_asset_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("media_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_product_media_product_id", "product_media", ["product_id"], unique=False)


def downgrade() -> None:
    """Drop product_media, products, and categories tables cleanly."""
    op.drop_index("ix_product_media_product_id", table_name="product_media")
    op.drop_table("product_media")

    op.drop_index("ix_products_is_featured", table_name="products")
    op.drop_index("ix_products_is_published", table_name="products")
    op.drop_index("ix_products_glaze_type", table_name="products")
    op.drop_index("ix_products_slug", table_name="products")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_index("ix_products_workshop_id", table_name="products")
    op.drop_table("products")

    op.drop_index("ix_categories_slug", table_name="categories")
    op.drop_table("categories")
