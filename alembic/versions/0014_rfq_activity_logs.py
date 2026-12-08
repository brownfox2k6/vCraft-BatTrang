"""Record bilingual RFQ production activity."""

import sqlalchemy as sa
from alembic import op

revision = "0014_rfq_activity_logs"
down_revision = "0013_create_rfq_allocations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rfq_activity_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "rfq_id", sa.Uuid(), sa.ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("workshop_id", sa.Uuid(), sa.ForeignKey("workshops.id", ondelete="SET NULL")),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("message_vi", sa.String(255), nullable=False),
        sa.Column("message_en", sa.String(255), nullable=False),
        sa.Column(
            "media_asset_id", sa.Uuid(), sa.ForeignKey("media_assets.id", ondelete="SET NULL")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_rfq_activity_logs_rfq_id", "rfq_activity_logs", ["rfq_id"])
    op.create_index("ix_rfq_activity_logs_created_at", "rfq_activity_logs", ["created_at"])


def downgrade() -> None:
    op.drop_table("rfq_activity_logs")
