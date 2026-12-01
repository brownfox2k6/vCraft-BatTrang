"""Lightweight read-only repository for instant header search autocomplete."""

from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.models.media import MediaAsset
from app.models.product import Product, ProductMedia
from app.models.workshop import Workshop, WorkshopMedia, WorkshopMediaKind
from app.repositories.workshop_repository import WorkshopRepository


def _escape_like_term(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class ProductSuggestionRow:
    """Minimal projection of a publicly visible product for header autocomplete."""

    slug: str
    name_vi: str
    name_en: str | None
    price_vnd: int
    workshop_name_vi: str
    workshop_name_en: str | None
    thumb_path: str | None


@dataclass(frozen=True)
class WorkshopSuggestionRow:
    """Minimal projection of a verified active workshop for header autocomplete."""

    slug: str
    name_vi: str
    name_en: str | None
    artisan_name: str
    is_verified: bool
    thumb_path: str | None


class SearchRepository:
    """Column-projected ILIKE queries for public products and verified workshops."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def suggest_products(self, query: str, *, limit: int = 5) -> list[ProductSuggestionRow]:
        """Return up to `limit` published products of verified active workshops matching `query`."""
        pattern = f"%{_escape_like_term(query)}%"
        fallback_media = aliased(MediaAsset)
        fallback_thumb = (
            select(fallback_media.thumb_path)
            .join(ProductMedia, ProductMedia.media_asset_id == fallback_media.id)
            .where(ProductMedia.product_id == Product.id)
            .order_by(ProductMedia.sort_order.asc(), ProductMedia.created_at.asc())
            .limit(1)
            .scalar_subquery()
        )
        stmt = (
            select(
                Product.slug,
                Product.name_vi,
                Product.name_en,
                Product.price_vnd,
                Workshop.name_vi,
                Workshop.name_en,
                func.coalesce(MediaAsset.thumb_path, fallback_thumb),
            )
            .join(Workshop, Product.workshop_id == Workshop.id)
            .outerjoin(MediaAsset, Product.cover_media_id == MediaAsset.id)
            .where(
                Product.is_published.is_(True),
                *WorkshopRepository.public_filter(),
                or_(
                    Product.name_vi.ilike(pattern, escape="\\"),
                    Product.name_en.ilike(pattern, escape="\\"),
                    Product.description_vi.ilike(pattern, escape="\\"),
                    Product.description_en.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Product.created_at.desc(), Product.id.desc())
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [
            ProductSuggestionRow(
                slug=row[0],
                name_vi=row[1],
                name_en=row[2],
                price_vnd=row[3],
                workshop_name_vi=row[4],
                workshop_name_en=row[5],
                thumb_path=row[6],
            )
            for row in rows
        ]

    def suggest_workshops(self, query: str, *, limit: int = 3) -> list[WorkshopSuggestionRow]:
        """Return up to `limit` verified active workshops matching `query`."""
        pattern = f"%{_escape_like_term(query)}%"
        fallback_media = aliased(MediaAsset)
        fallback_thumb = (
            select(fallback_media.thumb_path)
            .join(WorkshopMedia, WorkshopMedia.media_asset_id == fallback_media.id)
            .where(
                WorkshopMedia.workshop_id == Workshop.id,
                WorkshopMedia.kind == WorkshopMediaKind.GALLERY.value,
            )
            .order_by(WorkshopMedia.sort_order.asc(), WorkshopMedia.created_at.asc())
            .limit(1)
            .scalar_subquery()
        )
        stmt = (
            select(
                Workshop.slug,
                Workshop.name_vi,
                Workshop.name_en,
                Workshop.artisan_name,
                Workshop.is_verified,
                func.coalesce(MediaAsset.thumb_path, fallback_thumb),
            )
            .outerjoin(MediaAsset, Workshop.cover_media_id == MediaAsset.id)
            .where(
                *WorkshopRepository.public_filter(),
                or_(
                    Workshop.name_vi.ilike(pattern, escape="\\"),
                    Workshop.name_en.ilike(pattern, escape="\\"),
                    Workshop.artisan_name.ilike(pattern, escape="\\"),
                ),
            )
            .order_by(Workshop.created_at.desc(), Workshop.id.desc())
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [
            WorkshopSuggestionRow(
                slug=row[0],
                name_vi=row[1],
                name_en=row[2],
                artisan_name=row[3],
                is_verified=bool(row[4]),
                thumb_path=row[5],
            )
            for row in rows
        ]
