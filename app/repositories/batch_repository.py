"""Repository for ceramic production batches, batch-product links, and milestones."""

import re
import uuid
from collections.abc import Sequence

from sqlalchemy import case, delete, select, text
from sqlalchemy.orm import Session, selectinload

from app.models.batch import BatchMilestone, BatchProduct, BatchStatus, BatchType, ProductionBatch
from app.models.media import MediaAsset
from app.models.product import Category, Product
from app.models.rfq import RfqAllocation
from app.models.workshop import Workshop

_BATCH_CODE_NUM_RE = re.compile(r"^BT-(\d+)$", re.IGNORECASE)


class BatchRepository:
    """Vendor-neutral SQLAlchemy 2.x ORM repository for production batches and milestones."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_by_workshop_id(self, workshop_id: uuid.UUID) -> list[ProductionBatch]:
        """List all production batches owned by a workshop ordered newest-first."""
        return list(
            self._session.scalars(
                select(ProductionBatch)
                .options(
                    selectinload(ProductionBatch.batch_products),
                    selectinload(ProductionBatch.milestones),
                )
                .where(ProductionBatch.workshop_id == workshop_id)
                .order_by(ProductionBatch.created_at.desc(), ProductionBatch.id.desc())
            ).all()
        )

    def get_by_id(self, batch_id: uuid.UUID) -> ProductionBatch | None:
        """Fetch a production batch by ID with linked products and ordered milestones."""
        return self._session.scalar(
            select(ProductionBatch)
            .options(
                selectinload(ProductionBatch.batch_products),
                selectinload(ProductionBatch.milestones),
            )
            .where(ProductionBatch.id == batch_id)
        )

    def get_by_batch_code(self, batch_code: str) -> ProductionBatch | None:
        """Fetch a production batch by its unique human-readable batch_code."""
        return self._session.scalar(
            select(ProductionBatch).where(ProductionBatch.batch_code == batch_code)
        )

    def get_public_by_batch_code(
        self,
        batch_code: str,
    ) -> tuple[ProductionBatch, Workshop] | None:
        """Keep printed codes traceable after a verified workshop is locked."""
        row = self._session.execute(
            select(ProductionBatch, Workshop)
            .join(Workshop, ProductionBatch.workshop_id == Workshop.id)
            .options(selectinload(ProductionBatch.milestones))
            .where(
                ProductionBatch.batch_code == batch_code,
                Workshop.is_verified.is_(True),
            )
        ).first()
        if row is None:
            return None
        batch, workshop = row
        return batch, workshop

    def latest_completed(self) -> list[tuple[ProductionBatch, Workshop, MediaAsset | None]]:
        rows = self._session.execute(
            select(ProductionBatch, Workshop, MediaAsset)
            .select_from(ProductionBatch)
            .join(Workshop, ProductionBatch.workshop_id == Workshop.id)
            .outerjoin(MediaAsset, ProductionBatch.hero_media_id == MediaAsset.id)
            .where(
                ProductionBatch.status == BatchStatus.COMPLETED,
                Workshop.is_verified.is_(True),
                Workshop.is_active.is_(True),
            )
            .order_by(
                ProductionBatch.completed_at.desc().nulls_last(),
                ProductionBatch.created_at.desc(),
                ProductionBatch.id.desc(),
            )
            .limit(4)
        )
        return [(batch, workshop, asset) for batch, workshop, asset in rows]

    def list_published_products_for_batch(
        self,
        batch_id: uuid.UUID,
    ) -> list[tuple[Product, Category]]:
        """Return published products linked to a batch along with their category and media."""
        rows = self._session.execute(
            select(Product, Category)
            .join(BatchProduct, BatchProduct.product_id == Product.id)
            .join(Category, Product.category_id == Category.id)
            .options(selectinload(Product.media_items))
            .where(
                BatchProduct.batch_id == batch_id,
                Product.is_published.is_(True),
            )
            .order_by(Product.created_at.desc(), Product.id.desc())
        ).all()
        return [(product, category) for product, category in rows]

    def list_by_product_id(self, product_id: uuid.UUID) -> list[ProductionBatch]:
        """List batches linked to a product, prioritizing newest exhibition batches first."""
        exhibition_priority = case(
            (ProductionBatch.batch_type == BatchType.EXHIBITION.value, 0),
            else_=1,
        )
        return list(
            self._session.scalars(
                select(ProductionBatch)
                .join(BatchProduct, BatchProduct.batch_id == ProductionBatch.id)
                .where(BatchProduct.product_id == product_id)
                .order_by(
                    exhibition_priority.asc(),
                    ProductionBatch.created_at.desc(),
                    ProductionBatch.id.desc(),
                )
            ).all()
        )

    def get_by_id_for_update(self, batch_id: uuid.UUID) -> ProductionBatch | None:
        """Fetch and row-lock a production batch by ID for atomic updates or deletion."""
        return self._session.scalar(
            select(ProductionBatch).where(ProductionBatch.id == batch_id).with_for_update()
        )

    def get_workshop_by_id(self, workshop_id: uuid.UUID) -> Workshop | None:
        """Fetch the workshop owning a production batch."""
        return self._session.get(Workshop, workshop_id)

    def batch_code_exists(
        self,
        batch_code: str,
        *,
        exclude_batch_id: uuid.UUID | None = None,
    ) -> bool:
        """Return True if another production batch already uses `batch_code`."""
        stmt = select(ProductionBatch.id).where(ProductionBatch.batch_code == batch_code)
        if exclude_batch_id is not None:
            stmt = stmt.where(ProductionBatch.id != exclude_batch_id)
        return self._session.scalar(stmt) is not None

    def lock_batch_codes(self) -> None:
        """Serialize assignment of automatic and explicitly requested batch codes."""
        self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('production_batches.batch_code'))")
        )

    def has_allocation(self, batch_id: uuid.UUID) -> bool:
        return (
            self._session.scalar(
                select(RfqAllocation.id).where(RfqAllocation.production_batch_id == batch_id)
            )
            is not None
        )

    def next_batch_code(self) -> str:
        """Generate the next sequential unique BT-xxx batch code (e.g. BT-001, BT-026)."""
        codes = self._session.scalars(select(ProductionBatch.batch_code)).all()
        max_num = 0
        for code in codes:
            match = _BATCH_CODE_NUM_RE.match(code.strip())
            if match:
                num = int(match.group(1))
                if num > max_num:
                    max_num = num
        candidate_num = max_num + 1
        while True:
            candidate = f"BT-{candidate_num:03d}"
            if not self.batch_code_exists(candidate):
                return candidate
            candidate_num += 1

    def get_products_by_ids(self, product_ids: Sequence[uuid.UUID]) -> list[Product]:
        """Fetch products by ID list in a single query."""
        if not product_ids:
            return []
        return list(self._session.scalars(select(Product).where(Product.id.in_(product_ids))).all())

    def create_batch(self, batch: ProductionBatch) -> ProductionBatch:
        """Add and flush a new ProductionBatch row."""
        self._session.add(batch)
        self._session.flush()
        return batch

    def delete_batch(self, batch: ProductionBatch) -> None:
        """Delete a ProductionBatch row (cascades to batch_products and batch_milestones)."""
        self._session.delete(batch)
        self._session.flush()

    def replace_batch_products(
        self,
        *,
        batch_id: uuid.UUID,
        product_ids: Sequence[uuid.UUID],
    ) -> list[BatchProduct]:
        """Replace all BatchProduct associations for a batch."""
        self._session.execute(delete(BatchProduct).where(BatchProduct.batch_id == batch_id))
        self._session.flush()
        rows: list[BatchProduct] = []
        for product_id in product_ids:
            row = BatchProduct(batch_id=batch_id, product_id=product_id)
            self._session.add(row)
            rows.append(row)
        if rows:
            self._session.flush()
        return rows

    def list_milestones(self, batch_id: uuid.UUID) -> list[BatchMilestone]:
        """Return milestones for a batch ordered by sort_order, milestone_date, created_at."""
        return list(
            self._session.scalars(
                select(BatchMilestone)
                .where(BatchMilestone.batch_id == batch_id)
                .order_by(
                    BatchMilestone.sort_order.asc(),
                    BatchMilestone.milestone_date.asc(),
                    BatchMilestone.created_at.asc(),
                )
            ).all()
        )

    def get_milestone_by_id(self, milestone_id: uuid.UUID) -> BatchMilestone | None:
        """Fetch a single BatchMilestone by primary key."""
        return self._session.get(BatchMilestone, milestone_id)

    def next_milestone_sort_order(self, batch_id: uuid.UUID) -> int:
        """Return the next sort_order integer for appending a new milestone."""
        existing = self.list_milestones(batch_id)
        if not existing:
            return 0
        return max(item.sort_order for item in existing) + 1

    def create_milestone(self, milestone: BatchMilestone) -> BatchMilestone:
        """Add and flush a new BatchMilestone row."""
        self._session.add(milestone)
        self._session.flush()
        return milestone

    def delete_milestone(self, milestone: BatchMilestone) -> None:
        """Delete a BatchMilestone row."""
        self._session.delete(milestone)
        self._session.flush()

    def commit(self) -> None:
        """Commit the current database transaction."""
        self._session.commit()

    def rollback(self) -> None:
        """Roll back the current database transaction."""
        self._session.rollback()
