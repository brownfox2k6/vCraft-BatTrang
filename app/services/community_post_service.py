"""Admin workflows for community news creation, filtering, and moderation."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from app.core.slugs import generate_unique_slug
from app.models.community import CommunityPost, CommunityPostCategory, CommunityPostVisibility
from app.models.media import MediaCategory
from app.repositories.community_post_repository import CommunityPostRepository
from app.repositories.media_repository import MediaRepository
from app.services.audit_service import AuditAction, AuditService


class CommunityPostItem(BaseModel):
    """JSON-safe Admin representation of a community post."""

    id: uuid.UUID
    slug: str
    category: CommunityPostCategory
    visibility: CommunityPostVisibility
    is_pinned: bool
    title_vi: str
    title_en: str | None
    summary_vi: str | None
    summary_en: str | None
    content_vi: str
    content_en: str | None
    cover_media_id: uuid.UUID | None
    cover_image_url: str | None
    author_user_id: uuid.UUID | None
    published_at: datetime
    published_at_display: str | None = None
    created_at: datetime
    updated_at: datetime


class CreateCommunityPostInput(BaseModel):
    """JSON fields accepted when an Admin creates a community post."""

    title_vi: str | None = None
    title_en: str | None = None
    summary_vi: str | None = None
    summary_en: str | None = None
    content_vi: str | None = None
    content_en: str | None = None
    category: str | None = None
    visibility: str | None = None
    is_pinned: bool = False
    cover_media_id: uuid.UUID | None = None


class PatchCommunityPostInput(BaseModel):
    """Optional JSON fields accepted when an Admin updates a community post."""

    title_vi: str | None = None
    title_en: str | None = None
    summary_vi: str | None = None
    summary_en: str | None = None
    content_vi: str | None = None
    content_en: str | None = None
    category: str | None = None
    visibility: str | None = None
    is_pinned: bool | None = None
    cover_media_id: uuid.UUID | None = None


class CommunityPostError(Exception):
    """A localized community-post API error with field-level validation details."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message_key: str,
        field_errors: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message_key = message_key
        self.field_errors = field_errors or {}


def _to_item(post: CommunityPost, media: MediaRepository) -> CommunityPostItem:
    cover = media.get_assets_by_ids([post.cover_media_id]) if post.cover_media_id else []
    cover_url = f"/media/{cover[0].medium_path}" if cover else None
    return CommunityPostItem(
        id=post.id,
        slug=post.slug,
        category=CommunityPostCategory(post.category),
        visibility=CommunityPostVisibility(post.visibility),
        is_pinned=post.is_pinned,
        title_vi=post.title_vi,
        title_en=post.title_en,
        summary_vi=post.summary_vi,
        summary_en=post.summary_en,
        content_vi=post.content_vi,
        content_en=post.content_en,
        cover_media_id=post.cover_media_id,
        cover_image_url=cover_url,
        author_user_id=post.author_user_id,
        published_at=post.published_at,
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


class CommunityPostService:
    """Coordinate Admin post workflows and transactional audit logging."""

    def __init__(
        self,
        posts: CommunityPostRepository,
        media: MediaRepository,
        audit: AuditService,
    ) -> None:
        self._posts = posts
        self._media = media
        self._audit = audit

    def list_posts(
        self,
        *,
        category: str | None = None,
        visibility: str | None = None,
        q: str | None = None,
    ) -> list[CommunityPostItem]:
        return [
            _to_item(post, self._media)
            for post in self._posts.list_posts(category=category, visibility=visibility, q=q)
        ]

    def create_post(
        self,
        *,
        payload: CreateCommunityPostInput,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CommunityPostItem:
        """Validate, publish, and audit a new community post."""
        values = payload.model_dump()
        title_vi = _clean_single_line(values["title_vi"])
        content_vi = _clean_multiline(values["content_vi"])
        title_en = _clean_optional_line(values["title_en"])
        summary_vi = _clean_optional_line(values["summary_vi"])
        summary_en = _clean_optional_line(values["summary_en"])
        content_en = _clean_multiline(values["content_en"])
        category = values["category"]
        visibility = values["visibility"]
        field_errors: dict[str, str] = {}

        if not title_vi:
            field_errors["title_vi"] = "admin_news.errors.title_required"
        elif len(title_vi) > 200:
            field_errors["title_vi"] = "admin_news.errors.title_too_long"
        if not content_vi:
            field_errors["content_vi"] = "admin_news.errors.content_required"
        if title_en is not None and len(title_en) > 200:
            field_errors["title_en"] = "admin_news.errors.title_too_long"
        if summary_vi is not None and len(summary_vi) > 400:
            field_errors["summary_vi"] = "admin_news.errors.summary_too_long"
        if summary_en is not None and len(summary_en) > 400:
            field_errors["summary_en"] = "admin_news.errors.summary_too_long"
        if category not in {item.value for item in CommunityPostCategory}:
            field_errors["category"] = "admin_news.errors.category_invalid"
        if visibility not in {item.value for item in CommunityPostVisibility}:
            field_errors["visibility"] = "admin_news.errors.visibility_invalid"
        if field_errors:
            raise CommunityPostError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        cover_media_id = values["cover_media_id"]
        if cover_media_id is not None:
            assets = self._media.get_assets_by_ids([cover_media_id])
            if not assets or assets[0].category != MediaCategory.NEWS.value:
                raise CommunityPostError(
                    status_code=422,
                    code="VALIDATION_ERROR",
                    message_key="auth.errors.validation_failed",
                    field_errors={"cover_media_id": "admin_news.errors.cover_invalid"},
                )

        assert title_vi is not None and content_vi is not None
        assert category is not None and visibility is not None
        slug = generate_unique_slug(
            title_vi,
            self._posts.slug_exists,
            fallback="tin-cong-dong",
            max_length=160,
        )
        post = self._posts.create(
            slug=slug,
            category=category,
            visibility=visibility,
            is_pinned=values["is_pinned"],
            title_vi=title_vi,
            title_en=title_en,
            summary_vi=summary_vi,
            summary_en=summary_en,
            content_vi=content_vi,
            content_en=content_en,
            cover_media_id=cover_media_id,
            author_user_id=admin_user_id,
        )
        self._audit.record(
            action=AuditAction.NEWS_CREATED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="community_post",
            target_id=str(post.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": post.slug, "category": post.category, "visibility": post.visibility},
        )
        self._posts.commit()
        return _to_item(post, self._media)

    def update_post(
        self,
        *,
        post_id: uuid.UUID,
        payload: PatchCommunityPostInput,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CommunityPostItem:
        """Apply a partial post update without changing its stable slug or publish time."""
        post = self._posts.get_by_id(post_id)
        if post is None:
            raise CommunityPostError(
                status_code=404,
                code="NEWS_NOT_FOUND",
                message_key="admin_news.errors.not_found",
            )

        values = payload.model_dump(exclude_unset=True)
        field_errors: dict[str, str] = {}
        for field in ("title_vi", "title_en", "summary_vi", "summary_en"):
            if field not in values:
                continue
            if values[field] is None:
                if field == "title_vi":
                    field_errors[field] = "admin_news.errors.title_required"
                continue
            cleaned = _clean_single_line(values[field])
            maximum = 200 if field.startswith("title") else 400
            values[field] = cleaned
            if not cleaned and field == "title_vi":
                field_errors[field] = "admin_news.errors.title_required"
            elif cleaned and len(cleaned) > maximum:
                field_errors[field] = (
                    "admin_news.errors.title_too_long"
                    if field.startswith("title")
                    else "admin_news.errors.summary_too_long"
                )
        if "content_vi" in values:
            values["content_vi"] = _clean_multiline(values["content_vi"])
            if not values["content_vi"]:
                field_errors["content_vi"] = "admin_news.errors.content_required"
        if "content_en" in values and values["content_en"] is not None:
            values["content_en"] = _clean_multiline(values["content_en"])
        if "category" in values and values["category"] not in {
            item.value for item in CommunityPostCategory
        }:
            field_errors["category"] = "admin_news.errors.category_invalid"
        if "visibility" in values and values["visibility"] not in {
            item.value for item in CommunityPostVisibility
        }:
            field_errors["visibility"] = "admin_news.errors.visibility_invalid"
        if "is_pinned" in values and values["is_pinned"] is None:
            field_errors["is_pinned"] = "admin_news.errors.pin_invalid"

        cover_media_id = values.get("cover_media_id")
        if cover_media_id is not None:
            assets = self._media.get_assets_by_ids([cover_media_id])
            if not assets or assets[0].category != MediaCategory.NEWS.value:
                field_errors["cover_media_id"] = "admin_news.errors.cover_invalid"
        if field_errors:
            raise CommunityPostError(
                status_code=422,
                code="VALIDATION_ERROR",
                message_key="auth.errors.validation_failed",
                field_errors=field_errors,
            )

        for field, value in values.items():
            setattr(post, field, value)
        self._audit.record(
            action=AuditAction.NEWS_UPDATED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="community_post",
            target_id=str(post.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details={"slug": post.slug, "updated_fields": sorted(values)},
        )
        self._posts.commit()
        return _to_item(post, self._media)

    def delete_post(
        self,
        *,
        post_id: uuid.UUID,
        admin_user_id: uuid.UUID,
        admin_email: str,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Delete a post and persist its audit record in the same transaction."""
        post = self._posts.get_by_id(post_id)
        if post is None:
            raise CommunityPostError(
                status_code=404,
                code="NEWS_NOT_FOUND",
                message_key="admin_news.errors.not_found",
            )
        details = {"slug": post.slug, "category": post.category, "visibility": post.visibility}
        self._posts.delete(post)
        self._audit.record(
            action=AuditAction.NEWS_DELETED.value,
            actor_user_id=admin_user_id,
            actor_email=admin_email,
            target_type="community_post",
            target_id=str(post.id),
            ip_address=ip_address,
            user_agent=user_agent,
            details=details,
        )
        self._posts.commit()


def _clean_single_line(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(value.split())


def _clean_optional_line(value: Any) -> str | None:
    cleaned = _clean_single_line(value)
    return cleaned or None if cleaned is not None else None


def _clean_multiline(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned or None
