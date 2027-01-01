"""Create workshop visit bookings."""

import sqlalchemy as sa
from alembic import op

revision = "0016_create_workshop_visit_bookings"
down_revision = "0015_add_fold_vietnamese"
branch_labels = None
depends_on = None

TABLE = "workshop_visit_bookings"


def upgrade() -> None:
    # This and subsequent descriptive revision IDs exceed Alembic's default VARCHAR(32).
    op.alter_column("alembic_version", "version_num", type_=sa.String(64))
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("booking_code", sa.String(24), nullable=False),
        sa.Column(
            "workshop_id",
            sa.Uuid(),
            sa.ForeignKey("workshops.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("buyer_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("visitor_name", sa.String(120), nullable=False),
        sa.Column("visitor_phone", sa.String(32), nullable=False),
        sa.Column("visitor_email", sa.String(255)),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("time_slot", sa.String(24), nullable=False),
        sa.Column("guest_count", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending"),
        sa.Column("artisan_note", sa.Text()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("time_slot IN ('morning','afternoon')", name="ck_visits_slot"),
        sa.CheckConstraint("guest_count BETWEEN 1 AND 50", name="ck_visits_guests"),
        sa.CheckConstraint(
            "status IN ('pending','confirmed','completed','cancelled')", name="ck_visits_status"
        ),
        sa.CheckConstraint("length(notes) <= 500", name="ck_visits_notes"),
        sa.CheckConstraint("length(artisan_note) <= 500", name="ck_visits_artisan_note"),
    )
    for column in ("booking_code", "workshop_id", "visit_date", "status"):
        op.create_index(f"ix_{TABLE}_{column}", TABLE, [column], unique=column == "booking_code")


def downgrade() -> None:
    # Alembic still stores the long ID until after downgrade() returns.
    # Keep the wider metadata column so it can record this revision on re-upgrade.
    op.drop_table(TABLE)
