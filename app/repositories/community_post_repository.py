"""Persistence operations for community posts managed by the Management Board."""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.community import CommunityPost
from app.repositories.text_search import build_like_pattern, folded_ilike


class CommunityPostRepository:
    """Database access for community news posts."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def slug_exists(self, slug: str) -> bool:
        return (
            self._session.scalar(select(CommunityPost.id).where(CommunityPost.slug == slug))
            is not None
        )

    def list_posts(
        self,
        *,
        category: str | None = None,
        visibility: str | None = None,
        q: str | None = None,
    ) -> list[CommunityPost]:
        stmt = select(CommunityPost)
        if category is not None:
            stmt = stmt.where(CommunityPost.category == category)
        if visibility is not None:
            stmt = stmt.where(CommunityPost.visibility == visibility)
        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = build_like_pattern(cleaned_q)
            stmt = stmt.where(
                or_(
                    folded_ilike(CommunityPost.title_vi, pattern),
                    folded_ilike(CommunityPost.title_en, pattern),
                    folded_ilike(CommunityPost.summary_vi, pattern),
                    folded_ilike(CommunityPost.summary_en, pattern),
                )
            )
        stmt = stmt.order_by(
            CommunityPost.is_pinned.desc(),
            CommunityPost.published_at.desc(),
            CommunityPost.id.desc(),
        )
        return list(self._session.scalars(stmt).all())

    def get_by_id(self, post_id: uuid.UUID) -> CommunityPost | None:
        return self._session.get(CommunityPost, post_id)

    def create(self, **values: object) -> CommunityPost:
        post = CommunityPost(**values)
        self._session.add(post)
        self._session.flush()
        return post

    def delete(self, post: CommunityPost) -> None:
        self._session.delete(post)
        self._session.flush()

    def commit(self) -> None:
        self._session.commit()
