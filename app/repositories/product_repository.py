"""Repository for ceramic product categories, artisan products, and product media."""

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.product import Category, Product, ProductMedia


class ProductRepository:
    """Vendor-neutral SQLAlchemy 2.x ORM repository for categories and products."""

    def __init__(self, session: Session) -> None:
        self._session = session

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
