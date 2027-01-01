"""Require a password change for newly provisioned accounts."""

import sqlalchemy as sa
from alembic import op

revision = "0019_add_must_change_password"
down_revision = "0018_create_retail_orders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workshop_applications", sa.Column("resubmit_token_hash", sa.String(64)))
    op.add_column(
        "workshop_applications", sa.Column("resubmit_expires_at", sa.DateTime(timezone=True))
    )
    op.add_column(
        "users",
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )


def downgrade() -> None:
    op.drop_column("workshop_applications", "resubmit_expires_at")
    op.drop_column("workshop_applications", "resubmit_token_hash")
    op.drop_column("users", "must_change_password")
