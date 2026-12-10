"""Track workshop production against accepted allocations and the shared order."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.i18n.catalog import translate
from app.models.batch import BatchMilestone, BatchStatus, BatchType, ProductionBatch
from app.models.media import MediaAsset, MediaCategory
from app.models.rfq import Rfq, RfqActivityLog, RfqAllocation, RfqStatus
from app.models.workshop import Workshop
from app.repositories.batch_repository import BatchRepository
from app.services.artisan_rfq_service import eligible_workshop
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_service import rfq_error

Stage = Literal["shaping", "glazing", "firing", "completed", "delivered"]


class Progress(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    completed_quantity: int = Field(strict=True, ge=0, le=2**31 - 1)
    stage: Stage
    milestone_title_vi: Annotated[str, Field(max_length=180)] | None = None
    milestone_title_en: Annotated[str, Field(max_length=180)] | None = None
    milestone_description_vi: Annotated[str, Field(max_length=5000)] | None = None
    milestone_description_en: Annotated[str, Field(max_length=5000)] | None = None
    milestone_media_id: UUID | None = None


class AllocationView(BaseModel):
    id: UUID
    rfq_code: str
    rfq_status: str
    allocated_quantity: int
    completed_quantity: int
    stage: str
    batch_code: str | None


def allocation_view(row: RfqAllocation, rfq: Rfq, code: str | None) -> AllocationView:
    return AllocationView(
        id=row.id,
        rfq_code=rfq.rfq_code,
        rfq_status=rfq.status,
        allocated_quantity=row.allocated_quantity,
        completed_quantity=row.completed_quantity,
        stage=row.stage,
        batch_code=code,
    )


def list_allocations(db: Session, workshop_id: UUID) -> list[AllocationView]:
    rows = db.execute(
        select(RfqAllocation, Rfq, ProductionBatch.batch_code)
        .join(Rfq, Rfq.id == RfqAllocation.rfq_id)
        .outerjoin(ProductionBatch, ProductionBatch.id == RfqAllocation.production_batch_id)
        .where(
            RfqAllocation.workshop_id == workshop_id,
            Rfq.status.in_((RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION, RfqStatus.DELIVERED)),
        )
        .order_by(Rfq.created_at.desc(), Rfq.rfq_code)
    )
    return [allocation_view(row, rfq, code) for row, rfq, code in rows]


def _start(repo: BatchRepository, allocation: RfqAllocation, today: date) -> ProductionBatch:
    if allocation.production_batch_id is not None:
        raise rfq_error(409, "state")
    repo.lock_batch_codes()
    code = repo.next_batch_code()
    batch = repo.create_batch(
        ProductionBatch(
            batch_code=code,
            workshop_id=allocation.workshop_id,
            batch_type=BatchType.RFQ_ORDER,
            title_vi=f"Lô sản xuất {code}",
            title_en=f"Production batch {code}",
            quantity=allocation.allocated_quantity,
            status=BatchStatus.SHAPING,
        )
    )
    allocation.production_batch_id = batch.id
    allocation.stage = "shaping"
    repo.create_milestone(
        BatchMilestone(
            batch_id=batch.id,
            milestone_date=today,
            title_vi="Khởi công lô gốm",
            title_en="Production started",
            description_vi="Xưởng bắt đầu tạo dáng.",
            description_en="The workshop started shaping the pieces.",
        )
    )
    return batch


def _progress(
    db: Session,
    repo: BatchRepository,
    allocation: RfqAllocation,
    payload: Progress,
    owner_id: UUID,
    today: date,
) -> ProductionBatch:
    if allocation.production_batch_id is None or allocation.stage == "delivered":
        raise rfq_error(409, "state")
    if payload.completed_quantity > allocation.allocated_quantity or (
        payload.stage == "delivered" and payload.completed_quantity != allocation.allocated_quantity
    ):
        raise rfq_error(422, "production_quantity")
    if payload.milestone_media_id:
        asset = db.get(MediaAsset, payload.milestone_media_id)
        if asset is None or asset.category != MediaCategory.MILESTONE:
            raise rfq_error(422, "milestone_photo")
        if asset.owner_user_id != owner_id:
            raise rfq_error(403, "forbidden")
    batch = repo.get_by_id_for_update(allocation.production_batch_id)
    if batch is None:
        raise rfq_error(409, "state")
    allocation.completed_quantity = batch.completed_quantity = payload.completed_quantity
    allocation.stage = payload.stage
    batch.status = BatchStatus.COMPLETED if payload.stage == "delivered" else payload.stage
    batch.completed_at = (
        (batch.completed_at or today) if batch.status == BatchStatus.COMPLETED else None
    )
    if any(
        (
            payload.milestone_title_vi,
            payload.milestone_title_en,
            payload.milestone_description_vi,
            payload.milestone_description_en,
            payload.milestone_media_id,
        )
    ):
        repo.create_milestone(
            BatchMilestone(
                batch_id=batch.id,
                milestone_date=today,
                title_vi=payload.milestone_title_vi
                or translate(f"production.{payload.stage}", "vi"),
                title_en=payload.milestone_title_en
                or (
                    None
                    if payload.milestone_title_vi
                    else translate(f"production.{payload.stage}", "en")
                ),
                description_vi=payload.milestone_description_vi or "",
                description_en=payload.milestone_description_en,
                media_asset_id=payload.milestone_media_id,
                sort_order=repo.next_milestone_sort_order(batch.id),
            )
        )
    return batch


def update_production(
    db: Session,
    actor: AuthenticatedUser,
    allocation_id: UUID,
    payload: Progress | None,
    today: date,
    audit: AuditService,
) -> AllocationView:
    # Serialize deliveries on the parent before reading progress from sibling allocations.
    rfq = db.scalar(
        select(Rfq)
        .join(RfqAllocation)
        .where(RfqAllocation.id == allocation_id)
        .with_for_update(of=Rfq)
    )
    if rfq is None:
        raise rfq_error(404, "missing")
    allocations = db.scalars(
        select(RfqAllocation)
        .where(RfqAllocation.rfq_id == rfq.id)
        .order_by(RfqAllocation.id)
        .with_for_update()
    ).all()
    row = next(a for a in allocations if a.id == allocation_id)
    if eligible_workshop(db, actor.id, lock=True) != row.workshop_id:
        raise rfq_error(403, "forbidden")
    if rfq.status not in (RfqStatus.ACCEPTED, RfqStatus.IN_PRODUCTION):
        raise rfq_error(409, "state")
    shop = db.get_one(Workshop, row.workshop_id)
    repo = BatchRepository(db)
    action: AuditAction | None = None
    if payload is None:
        batch = _start(repo, row, today)
        if rfq.status == RfqStatus.ACCEPTED:
            rfq.status = RfqStatus.IN_PRODUCTION
            rfq.version += 1
        action = AuditAction.RFQ_PRODUCTION_STARTED
        vi, en = f"khởi công lô {batch.batch_code}", f"started batch {batch.batch_code}"
    else:
        batch = _progress(db, repo, row, payload, actor.id, today)
        qty = f"{row.completed_quantity}/{row.allocated_quantity}"
        vi = f"{translate('production.' + row.stage, 'vi')} · {qty}"
        en = f"{translate('production.' + row.stage, 'en')} · {qty}"
        if all(
            a.stage == "delivered" and a.completed_quantity == a.allocated_quantity
            for a in allocations
        ):
            rfq.status = RfqStatus.DELIVERED
            rfq.version += 1
            action = AuditAction.RFQ_DELIVERED
    db.add(
        RfqActivityLog(
            rfq_id=rfq.id,
            workshop_id=shop.id,
            actor_user_id=actor.id,
            message_vi=f"{shop.name_vi} · {vi}",
            message_en=f"{shop.name_en or shop.name_vi} · {en}",
            media_asset_id=payload.milestone_media_id if payload else None,
        )
    )
    if action is not None:
        audit.record(
            action=action,
            actor_user_id=actor.id,
            actor_email=actor.email,
            target_type="rfq",
            target_id=str(rfq.id),
            details={
                "rfq_code": rfq.rfq_code,
                "allocation_id": str(row.id),
                "batch_code": batch.batch_code,
            },
        )
    result = allocation_view(row, rfq, batch.batch_code)
    db.commit()
    return result
