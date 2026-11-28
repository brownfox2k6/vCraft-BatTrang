"""Add locked_reason and locked_at columns to workshops table.

Revision ID: 0007_add_workshop_lock_fields
Revises: 0006_create_workshops
Create Date: 2026-11-29 05:12:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_add_workshop_lock_fields"
down_revision: str | Sequence[str] | None = "0006_create_workshops"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add lock metadata columns to workshops."""
    op.add_column("workshops", sa.Column("locked_reason", sa.String(length=255), nullable=True))
    op.add_column("workshops", sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    """Remove lock metadata columns from workshops."""
    op.drop_column("workshops", "locked_at")
    op.drop_column("workshops", "locked_reason")
