"""Buyer quotation request API."""

from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.responses import ApiResponse
from app.i18n.formatting import VIETNAM_TZ, format_currency
from app.models.auth import UserRole
from app.models.rfq import RfqStatus
from app.routers.dependencies import get_audit_service, get_db, get_request_lang, get_settings
from app.routers.guards import require_authenticated_api, require_owner_or_admin, require_roles_api
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_acceptance import AcceptPlan, accept_plan
from app.services.rfq_attachment import download_logo, save_logo
from app.services.rfq_comparison import Simulation, current_offers
from app.services.rfq_optimizer import OptimizationPlan
from app.services.rfq_service import (
    CreateRfq,
    DraftChanges,
    Recipients,
    RfqView,
    buyer_requests,
    create_draft,
    edit_draft,
    get_rfq,
    owned_rfq,
    rfq_error,
    send_draft,
    view,
)


def private_response(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/api/rfqs", tags=["rfqs"], dependencies=[Depends(private_response)])
Database = Annotated[Session, Depends(get_db)]
Buyer = Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.BUYER))]


def local_today(request: Request) -> date:
    today: date = request.app.state.clock().astimezone(VIETNAM_TZ).date()
    return today


@router.get("")
def list_rfqs(db: Database, buyer: Buyer) -> ApiResponse[list[RfqView]]:
    return ApiResponse(data=[view(row) for row in buyer_requests(db, buyer.id)])


@router.post("", status_code=201)
def create(
    payload: CreateRfq, request: Request, db: Database, buyer: Buyer
) -> ApiResponse[RfqView]:
    row = create_draft(db, buyer.id, payload, local_today(request))
    if payload.action == "send":
        send_draft(db, row, None, local_today(request))
    db.commit()
    return ApiResponse(data=view(row))


@router.post("/{code}/send")
def send(
    code: str, request: Request, db: Database, buyer: Buyer, payload: Recipients | None = None
) -> ApiResponse[RfqView]:
    row = owned_rfq(db, code, buyer.id, lock=True)
    send_draft(db, row, payload, local_today(request))
    db.commit()
    return ApiResponse(data=view(row))


@router.post("/{code}/cancel")
def cancel(
    code: str,
    db: Database,
    buyer: Buyer,
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> ApiResponse[RfqView]:
    row = owned_rfq(db, code, buyer.id, lock=True)
    if row.status not in (RfqStatus.DRAFT, RfqStatus.SENT, RfqStatus.BIDDING):
        raise rfq_error(409, "state")
    row.status = RfqStatus.CANCELLED
    row.version += 1
    audit.record(
        action=AuditAction.RFQ_CANCELLED,
        actor_user_id=buyer.id,
        actor_email=buyer.email,
        target_type="rfq",
        target_id=str(row.id),
        details={"rfq_code": code},
    )
    db.commit()
    return ApiResponse(data=view(row))


@router.post("/{code}/accept")
def accept(
    code: str,
    payload: AcceptPlan,
    db: Database,
    buyer: Buyer,
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> ApiResponse[RfqView]:
    return ApiResponse(data=accept_plan(db, buyer, code, payload, audit))


@router.get("/{code}/attachment")
def attachment(
    code: str,
    db: Database,
    user: Annotated[AuthenticatedUser, Depends(require_authenticated_api)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> StreamingResponse:
    row = get_rfq(db, code, lock=True)
    response = download_logo(db, row, user, Path(settings.rfq_attachment_root))
    # The stream owns an open file descriptor. Release the row lock before sending bytes.
    db.commit()
    return response


@router.post("/{code}/attachment")
def upload(
    code: str,
    file: UploadFile,
    db: Database,
    buyer: Buyer,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ApiResponse[RfqView]:
    row = owned_rfq(db, code, buyer.id, lock=True)
    save_logo(db, row, file, Path(settings.rfq_attachment_root))
    return ApiResponse(data=view(row))


@router.get("/{code}")
def detail(code: str, db: Database, buyer: Buyer) -> ApiResponse[RfqView]:
    return ApiResponse(data=view(owned_rfq(db, code, buyer.id)))


@router.post("/{code}/simulate-allocation")
def simulate_allocation(
    code: str,
    payload: Simulation,
    request: Request,
    db: Database,
    viewer: Annotated[
        AuthenticatedUser, Depends(require_roles_api(UserRole.BUYER, UserRole.ADMIN))
    ],
) -> ApiResponse[OptimizationPlan]:
    row = get_rfq(db, code)
    require_owner_or_admin(row.buyer_user_id, viewer)
    plan = payload.calculate(row.quantity, current_offers(db, row.id))
    return ApiResponse(
        data=plan,
        meta={"formatted_cost": format_currency(plan.total_cost_vnd, get_request_lang(request))},
    )


@router.patch("/{code}")
def update(
    code: str, payload: DraftChanges, request: Request, db: Database, buyer: Buyer
) -> ApiResponse[RfqView]:
    row = owned_rfq(db, code, buyer.id, lock=True)
    edit_draft(db, row, payload, local_today(request))
    db.commit()
    return ApiResponse(data=view(row))
