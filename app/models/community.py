"""Community news posts managed by the Management Board."""

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class CommunityPostCategory(StrEnum):
    """Supported community news categories."""

    MATERIAL_PRICE = "material_price"
    POWER_SCHEDULE = "power_schedule"
    POLICY = "policy"
    EVENT = "event"


class CommunityPostVisibility(StrEnum):
    """Audience selected for a community news post."""

    PUBLIC = "public"
    INTERNAL = "internal"


class CommunityPost(Base):
    """Bilingual community post with an independently stable share URL."""

    __tablename__ = "community_posts"
    __table_args__ = (
        CheckConstraint(
            "category IN ('material_price', 'power_schedule', 'policy', 'event')",
            name="ck_community_posts_category",
        ),
        CheckConstraint(
            "visibility IN ('public', 'internal')",
            name="ck_community_posts_visibility",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    visibility: Mapped[str] = mapped_column(
        String(16),
        index=True,
        nullable=False,
        default=CommunityPostVisibility.PUBLIC.value,
        server_default=CommunityPostVisibility.PUBLIC.value,
    )
    is_pinned: Mapped[bool] = mapped_column(
        Boolean, index=True, nullable=False, default=False, server_default=text("false")
    )
    title_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    title_en: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary_vi: Mapped[str | None] = mapped_column(String(400), nullable=True)
    summary_en: Mapped[str | None] = mapped_column(String(400), nullable=True)
    content_vi: Mapped[str] = mapped_column(Text, nullable=False)
    content_en: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_media_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("media_assets.id", ondelete="SET NULL"), nullable=True
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True, nullable=False, server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
