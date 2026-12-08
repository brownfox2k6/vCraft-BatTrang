"""Buyer quotation requests and draft validation."""

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.product import Category, Product
from app.models.rfq import Rfq, RfqStatus, RfqTarget
from app.models.workshop import Workshop
from app.repositories.product_repository import ProductRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.routers.guards import ApiGuardError

Title = Annotated[str, Field(min_length=1, max_length=200)]
Description = Annotated[str, Field(min_length=1)]
Quantity = Annotated[int, Field(gt=0, le=2147483647)]


class DraftChanges(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title_vi: Title | None = None
    title_en: Title | None = None
    description_vi: Description | None = None
    description_en: Description | None = None
    quantity: Quantity | None = None
    deadline: date | None = None
    glaze_requirement: Annotated[str, Field(max_length=120)] | None = None
    category_id: uuid.UUID | None = None
    source_product_id: uuid.UUID | None = None
    custom_logo_required: bool | None = None
    target_workshop_ids: list[uuid.UUID] | None = None


class DraftInput(DraftChanges):
    title_vi: Title
    description_vi: Description
    quantity: Quantity
    deadline: date
    custom_logo_required: bool = False


class RfqView(DraftInput):
    model_config = ConfigDict(from_attributes=True)
    rfq_code: str
    status: RfqStatus
    version: int
    attachment_filename: str | None


class CreateRfq(DraftInput):
    action: Literal["draft", "send"] = "draft"


class Recipients(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_workshop_ids: list[uuid.UUID] | None = None


def rfq_error(status: int, reason: str) -> ApiGuardError:
    return ApiGuardError(
        status_code=status, code=f"RFQ_{reason.upper()}", message_key=f"rfq.errors.{reason}"
    )


def get_rfq(db: Session, code: str, *, lock: bool = False) -> Rfq:
    query = select(Rfq).where(Rfq.rfq_code == code)
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise rfq_error(404, "missing")
    return row


def owned_rfq(db: Session, code: str, buyer: uuid.UUID, *, lock: bool = False) -> Rfq:
    row = get_rfq(db, code, lock=lock)
    if row.buyer_user_id != buyer:
        raise rfq_error(403, "forbidden")
    return row


def require_draft(row: Rfq) -> None:
    if row.status != RfqStatus.DRAFT:
        raise rfq_error(409, "state")


def view(row: Rfq) -> RfqView:
    item = RfqView.model_validate(row)
    item.target_workshop_ids = (
        [uuid.UUID(i) for i in row.draft_workshop_ids]
        if row.draft_workshop_ids is not None
        else None
    )
    if row.status != RfqStatus.DRAFT and row.targets:
        item.target_workshop_ids = [target.workshop_id for target in row.targets]
    return item


def buyer_requests(db: Session, buyer: uuid.UUID) -> list[Rfq]:
    return list(
        db.scalars(
            select(Rfq).where(Rfq.buyer_user_id == buyer).order_by(Rfq.created_at.desc(), Rfq.id)
        )
    )


def eligible_ids(db: Session, requested: list[uuid.UUID] | None) -> list[uuid.UUID]:
    query = select(Workshop.id).where(*WorkshopRepository.public_filter())
    if requested is not None:
        query = query.where(Workshop.id.in_(requested))
    ids = list(db.scalars(query.order_by(Workshop.id).with_for_update(read=True)))
    if requested is not None and (not ids or set(ids) != set(requested)):
        raise rfq_error(422, "targets")
    return ids


def write_draft(db: Session, row: Rfq, fields: DraftInput, today: date) -> None:
    if fields.deadline < today:
        raise rfq_error(422, "deadline")
    if fields.category_id and db.get(Category, fields.category_id) is None:
        raise rfq_error(422, "category")
    if fields.source_product_id and not db.scalar(
        select(Product.id)
        .join(Workshop)
        .where(Product.id == fields.source_product_id, *ProductRepository.public_filter())
    ):
        raise rfq_error(422, "product")
    if fields.target_workshop_ids is not None:
        eligible_ids(db, fields.target_workshop_ids)
    row.draft_workshop_ids = (
        [str(i) for i in dict.fromkeys(fields.target_workshop_ids)]
        if fields.target_workshop_ids is not None
        else None
    )
    for key, value in fields.model_dump(
        include=set(DraftInput.model_fields) - {"target_workshop_ids"}
    ).items():
        setattr(row, key, value)


def create_draft(db: Session, buyer: uuid.UUID, fields: DraftInput, today: date) -> Rfq:
    number = db.execute(text("SELECT nextval('rfq_code_sequence')")).scalar_one()
    row = Rfq(rfq_code=f"RFQ-{number:03d}", buyer_user_id=buyer, status=RfqStatus.DRAFT, version=1)
    write_draft(db, row, fields, today)
    db.add(row)
    return row


def edit_draft(db: Session, row: Rfq, changes: DraftChanges, today: date) -> None:
    require_draft(row)
    existing = view(row).model_dump(include=set(DraftInput.model_fields))
    try:
        fields = DraftInput.model_validate(existing | changes.model_dump(exclude_unset=True))
    except ValidationError as exc:
        raise rfq_error(422, "invalid") from exc
    write_draft(db, row, fields, today)
    row.version += 1


def send_draft(db: Session, row: Rfq, recipients: Recipients | None, today: date) -> None:
    require_draft(row)
    if row.deadline < today:
        raise rfq_error(422, "deadline")
    requested = view(row).target_workshop_ids
    if recipients and "target_workshop_ids" in recipients.model_fields_set:
        requested = recipients.target_workshop_ids
    ids = eligible_ids(db, requested)
    if not ids:
        raise rfq_error(422, "targets")
    db.flush()
    row.targets = [RfqTarget(workshop_id=i) for i in ids]
    row.draft_workshop_ids = None
    row.status = RfqStatus.SENT
    row.version += 1
