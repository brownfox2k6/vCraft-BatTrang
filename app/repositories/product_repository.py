"""Repository for ceramic product categories, artisan products, and product media."""

import uuid
from collections.abc import Sequence
from enum import StrEnum

from sqlalchemy import ColumnElement, case, delete, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.product import Category, GlazeType, Product, ProductMedia
from app.models.workshop import Workshop
from app.repositories.text_search import build_like_pattern, folded_ilike
from app.repositories.workshop_repository import WorkshopRepository


class ProductSort(StrEnum):
    """Supported sort orders for the public ceramic product catalog."""

    NEWEST = "newest"
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"


class ProductRepository:
    """Vendor-neutral SQLAlchemy 2.x ORM repository for categories and products."""

    def __init__(self, session: Session) -> None:
        self._session = session

    @staticmethod
    def public_filter() -> tuple[ColumnElement[bool], ...]:
        """Shared predicates allowing only published products of verified active workshops."""
        return (Product.is_published.is_(True), *WorkshopRepository.public_filter())

    def list_public_products(
        self,
        *,
        workshop_slug: str | None = None,
        category_slug: str | None = None,
        glaze: GlazeType | None = None,
        q: str | None = None,
        sort: ProductSort = ProductSort.NEWEST,
        page: int = 1,
        page_size: int = 12,
    ) -> tuple[list[tuple[Product, Workshop, Category]], int]:
        """Return paginated publicly visible products joined with workshop & category."""
        conditions: list[ColumnElement[bool]] = [*self.public_filter()]

        cleaned_workshop = (workshop_slug or "").strip()
        if cleaned_workshop:
            conditions.append(Workshop.slug == cleaned_workshop)

        cleaned_category = (category_slug or "").strip()
        if cleaned_category:
            conditions.append(Category.slug == cleaned_category)

        if glaze is not None:
            conditions.append(Product.glaze_type == glaze.value)

        cleaned_q = (q or "").strip()
        if cleaned_q:
            pattern = build_like_pattern(cleaned_q)
            conditions.append(
                or_(
                    folded_ilike(Product.name_vi, pattern),
                    folded_ilike(Product.name_en, pattern),
                    folded_ilike(Product.description_vi, pattern),
                    folded_ilike(Product.description_en, pattern),
                    folded_ilike(Workshop.name_vi, pattern),
                    folded_ilike(Workshop.name_en, pattern),
                )
            )

        base_from = Product.__table__.join(
            Workshop.__table__, Product.workshop_id == Workshop.id
        ).join(Category.__table__, Product.category_id == Category.id)
        count_stmt = select(func.count(Product.id)).select_from(base_from).where(*conditions)
        total = int(self._session.scalar(count_stmt) or 0)

        stmt = (
            select(Product, Workshop, Category)
            .select_from(base_from)
            .options(selectinload(Product.media_items))
            .where(*conditions)
        )
        if sort == ProductSort.PRICE_ASC:
            stmt = stmt.order_by(
                Product.price_vnd.asc(), Product.created_at.desc(), Product.id.desc()
            )
        elif sort == ProductSort.PRICE_DESC:
            stmt = stmt.order_by(
                Product.price_vnd.desc(), Product.created_at.desc(), Product.id.desc()
            )
        else:
            stmt = stmt.order_by(Product.created_at.desc(), Product.id.desc())

        offset = (max(1, page) - 1) * page_size
        rows = self._session.execute(stmt.offset(offset).limit(page_size)).all()
        return [(row[0], row[1], row[2]) for row in rows], total

    def list_featured_public_products(
        self,
        *,
        limit: int = 8,
    ) -> list[tuple[Product, Workshop, Category]]:
        """Return published products of verified active workshops (featured first)."""
        safe_limit = max(1, min(limit, 16))
        stmt = (
            select(Product, Workshop, Category)
            .join(Workshop, Product.workshop_id == Workshop.id)
            .join(Category, Product.category_id == Category.id)
            .options(selectinload(Product.media_items))
            .where(*self.public_filter())
            .order_by(Product.is_featured.desc(), Product.created_at.desc(), Product.id.desc())
            .limit(safe_limit)
        )
        rows = self._session.execute(stmt).all()
        return [(row[0], row[1], row[2]) for row in rows]

    def get_public_by_slug(self, slug: str) -> tuple[Product, Workshop, Category] | None:
        """Fetch a published product of a verified active workshop by slug."""
        stmt = (
            select(Product, Workshop, Category)
            .join(Workshop, Product.workshop_id == Workshop.id)
            .join(Category, Product.category_id == Category.id)
            .options(selectinload(Product.media_items))
            .where(Product.slug == slug, *self.public_filter())
        )
        row = self._session.execute(stmt).one_or_none()
        if row is None:
            return None
        return (row[0], row[1], row[2])

    def list_related_public_products(
        self,
        *,
        product_id: uuid.UUID,
        workshop_id: uuid.UUID,
        category_id: uuid.UUID,
        limit: int = 4,
    ) -> list[tuple[Product, Workshop, Category]]:
        """List up to `limit` related public products (same workshop prioritized, then category)."""
        same_workshop_rank = case((Product.workshop_id == workshop_id, 0), else_=1)
        stmt = (
            select(Product, Workshop, Category)
            .join(Workshop, Product.workshop_id == Workshop.id)
            .join(Category, Product.category_id == Category.id)
            .options(selectinload(Product.media_items))
            .where(
                *self.public_filter(),
                Product.id != product_id,
                or_(Product.workshop_id == workshop_id, Product.category_id == category_id),
            )
            .order_by(same_workshop_rank.asc(), Product.created_at.desc(), Product.id.desc())
            .limit(limit)
        )
        rows = self._session.execute(stmt).all()
        return [(row[0], row[1], row[2]) for row in rows]

    def list_categories(self) -> list[Category]:
        """Return all product categories ordered by display sort_order then slug."""
        return list(
            self._session.scalars(
                select(Category).order_by(Category.sort_order.asc(), Category.slug.asc())
            ).all()
        )

    def get_category_by_id(self, category_id: uuid.UUID) -> Category | None:
        """Fetch a single category by primary key."""
        return self._session.get(Category, category_id)

    def slug_exists(self, slug: str, *, exclude_product_id: uuid.UUID | None = None) -> bool:
        """Return True if another product already uses the given slug."""
        stmt = select(Product.id).where(Product.slug == slug)
        if exclude_product_id is not None:
            stmt = stmt.where(Product.id != exclude_product_id)
        return self._session.scalar(stmt) is not None

    def list_by_workshop_id(self, workshop_id: uuid.UUID) -> list[Product]:
        """List all products owned by a workshop ordered newest-first with ordered media."""
        return list(
            self._session.scalars(
                select(Product)
                .options(selectinload(Product.media_items))
                .where(Product.workshop_id == workshop_id)
                .order_by(Product.created_at.desc(), Product.id.desc())
            ).all()
        )

    def list_by_ids_with_workshop_and_category(
        self,
        product_ids: Sequence[uuid.UUID],
    ) -> list[tuple[Product, Workshop, Category]]:
        """Fetch products joined with their workshop and category for cart/RFQ resolution."""
        if not product_ids:
            return []
        stmt = (
            select(Product, Workshop, Category)
            .join(Workshop, Product.workshop_id == Workshop.id)
            .join(Category, Product.category_id == Category.id)
            .options(selectinload(Product.media_items))
            .where(Product.id.in_(product_ids))
        )
        rows = self._session.execute(stmt).all()
        return [(row[0], row[1], row[2]) for row in rows]

    def get_by_id(self, product_id: uuid.UUID) -> Product | None:
        """Fetch a product by ID with its ordered media attachments."""
        return self._session.scalar(
            select(Product)
            .options(selectinload(Product.media_items))
            .where(Product.id == product_id)
        )

    def get_by_id_for_update(self, product_id: uuid.UUID) -> Product | None:
        """Fetch and row-lock a product by ID for atomic updates or deletion."""
        return self._session.scalar(
            select(Product).where(Product.id == product_id).with_for_update()
        )

    def create_product(self, product: Product) -> Product:
        """Add and flush a new Product row."""
        self._session.add(product)
        self._session.flush()
        return product

    def delete_product(self, product: Product) -> None:
        """Delete a Product row (cascades to product_media)."""
        self._session.delete(product)
        self._session.flush()

    def list_media_items(self, product_id: uuid.UUID) -> list[ProductMedia]:
        """Return ordered ProductMedia attachments for a product directly from the DB."""
        return list(
            self._session.scalars(
                select(ProductMedia)
                .where(ProductMedia.product_id == product_id)
                .order_by(ProductMedia.sort_order.asc(), ProductMedia.created_at.asc())
            ).all()
        )

    def replace_media_items(
        self,
        *,
        product_id: uuid.UUID,
        media_asset_ids: Sequence[uuid.UUID],
    ) -> list[ProductMedia]:
        """Replace all ProductMedia rows for a product in exact display order."""
        self._session.execute(delete(ProductMedia).where(ProductMedia.product_id == product_id))
        self._session.flush()
        items: list[ProductMedia] = []
        for idx, asset_id in enumerate(media_asset_ids):
            row = ProductMedia(
                product_id=product_id,
                media_asset_id=asset_id,
                sort_order=idx,
            )
            self._session.add(row)
            items.append(row)
        self._session.flush()
        return items

    def commit(self) -> None:
        """Commit the current database transaction."""
        self._session.commit()
