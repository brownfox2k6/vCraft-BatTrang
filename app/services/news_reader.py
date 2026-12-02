"""Audience checks shared by workspace articles and their news cover files."""

from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.i18n.fallback import localized_field
from app.i18n.formatting import format_datetime
from app.models.auth import UserRole
from app.models.community import CommunityPost
from app.models.media import MediaAsset, MediaCategory
from app.models.workshop import Workshop
from app.services.auth_service import AuthenticatedUser


def eligible_artisan(db: Session, user: AuthenticatedUser | None) -> bool:
    if user is None or user.role != UserRole.ARTISAN:
        return False
    return (
        db.scalar(
            select(Workshop.id).where(
                Workshop.owner_user_id == user.id, Workshop.is_active, Workshop.is_verified
            )
        )
        is not None
    )


def can_read_news_cover(db: Session, path: str, user: AuthenticatedUser | None) -> bool:
    asset_id = db.scalar(
        select(MediaAsset.id).where(
            MediaAsset.category == MediaCategory.NEWS,
            or_(
                MediaAsset.thumb_path == path,
                MediaAsset.medium_path == path,
                MediaAsset.large_path == path,
            ),
        )
    )
    if asset_id is None:
        return False
    if user and user.role == UserRole.ADMIN:
        return True
    scopes = set(
        db.scalars(
            select(CommunityPost.visibility)
            .where(CommunityPost.cover_media_id == asset_id)
            .distinct()
        )
    )
    return "public" in scopes or ("internal" in scopes and eligible_artisan(db, user))


class NewsCard(BaseModel):
    slug: str
    title: str
    summary: str
    category: str
    visibility: str
    is_pinned: bool
    date: str
    cover: str | None


class NewsPage(BaseModel):
    items: list[NewsCard]
    page: int
    page_size: int
    total: int


def read_page(
    db: Session,
    lang: str,
    *,
    workspace: bool,
    category: str,
    page: int = 1,
    page_size: int | None = None,
) -> NewsPage:
    filters = [] if workspace else [CommunityPost.visibility == "public"]
    if category:
        filters.append(CommunityPost.category == category)
    total = db.scalar(select(func.count()).select_from(CommunityPost).where(*filters)) or 0
    if page_size:
        page = min(page, max(1, (total + page_size - 1) // page_size))
    query = (
        select(CommunityPost, MediaAsset.medium_path)
        .outerjoin(MediaAsset, CommunityPost.cover_media_id == MediaAsset.id)
        .where(*filters)
        .order_by(
            CommunityPost.is_pinned.desc(),
            CommunityPost.published_at.desc(),
            CommunityPost.id.desc(),
        )
    )
    if page_size:
        query = query.offset((page - 1) * page_size).limit(page_size)
    items = [
        NewsCard(
            slug=post.slug,
            title=localized_field(post, "title", lang),
            summary=localized_field(post, "summary", lang),
            category=post.category,
            visibility=post.visibility,
            is_pinned=post.is_pinned,
            date=format_datetime(post.published_at, lang),
            cover=f"/media/{path}" if path else None,
        )
        for post, path in db.execute(query)
    ]
    return NewsPage(items=items, page=page, page_size=page_size or total, total=total)


def read_article(
    db: Session, slug: str, *, workspace: bool
) -> tuple[CommunityPost, MediaAsset | None] | None:
    query = (
        select(CommunityPost, MediaAsset)
        .outerjoin(MediaAsset, CommunityPost.cover_media_id == MediaAsset.id)
        .where(CommunityPost.slug == slug)
    )
    if not workspace:
        query = query.where(CommunityPost.visibility == "public")
    row = db.execute(query).one_or_none()
    return (row[0], row[1]) if row else None
