"""Add private workshop VietQR bank columns and product stock/sale fields."""

import sqlalchemy as sa
from alembic import op

revision = "0017_add_workshop_bank_and_product_stock"
down_revision = "0016_create_workshop_visit_bookings"
branch_labels = None
depends_on = None

_BANK_CHECK_SQL = (
    "(bank_bin IS NULL AND bank_account_number IS NULL AND bank_account_holder IS NULL) "
    "OR (bank_bin IS NOT NULL AND length(trim(bank_bin)) > 0 "
    "AND bank_account_number IS NOT NULL AND length(trim(bank_account_number)) > 0 "
    "AND bank_account_holder IS NOT NULL AND length(trim(bank_account_holder)) > 0)"
)


def upgrade() -> None:
    op.add_column("workshops", sa.Column("bank_bin", sa.String(length=6), nullable=True))
    op.add_column(
        "workshops", sa.Column("bank_account_number", sa.String(length=19), nullable=True)
    )
    op.add_column(
        "workshops", sa.Column("bank_account_holder", sa.String(length=100), nullable=True)
    )
    op.create_check_constraint("ck_workshops_bank_complete", "workshops", _BANK_CHECK_SQL)

    op.add_column(
        "products",
        sa.Column("sale_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "products",
        sa.Column("stock_quantity", sa.Integer(), nullable=False, server_default=sa.text("20")),
    )
    op.create_check_constraint(
        "ck_products_stock_nonnegative",
        "products",
        "stock_quantity >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_products_stock_nonnegative", "products", type_="check")
    op.drop_column("products", "stock_quantity")
    op.drop_column("products", "sale_enabled")

    op.drop_constraint("ck_workshops_bank_complete", "workshops", type_="check")
    op.drop_column("workshops", "bank_account_holder")
    op.drop_column("workshops", "bank_account_number")
    op.drop_column("workshops", "bank_bin")
