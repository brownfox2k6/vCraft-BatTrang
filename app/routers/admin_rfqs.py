"""Management Board RFQ coordination endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.responses import ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.models.batch import ProductionBatch
from app.models.community import CommunityPost
from app.models.media import MediaAsset
from app.models.product import Product
from app.models.rfq import RfqActivityLog, RfqAllocation, RfqBid
from app.models.workshop import Workshop, WorkshopApplication
from app.routers.api.rfqs import private_response
from app.routers.dependencies import get_audit_service, get_db, get_request_lang, get_templates
from app.routers.guards import require_roles_api, require_roles_web
from app.routers.web.portals import build_admin_sidebar
from app.services.audit_service import AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_comparison import DeliveryWindow
from app.services.rfq_coordination import (
    Adjustment,
    InvitationResult,
    Invitations,
    adjust_allocations,
    invite_workshops,
    remaining_workshops,
)
from app.services.rfq_service import RfqView, get_rfq

router = APIRouter(tags=["admin-rfqs"], dependencies=[Depends(private_response)])
Database = Annotated[Session, Depends(get_db)]


@router.post("/api/admin/rfqs/{rfq_code}/invitations")
def invite(
    rfq_code: str,
    payload: Invitations,
    db: Database,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> ApiResponse[InvitationResult]:
    return ApiResponse(data=invite_workshops(db, rfq_code, payload, admin, audit))


@router.patch("/api/admin/rfqs/{rfq_code}/allocations")
def adjust(
    rfq_code: str,
    payload: Adjustment,
    db: Database,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    audit: Annotated[AuditService, Depends(get_audit_service)],
) -> ApiResponse[RfqView]:
    return ApiResponse(data=adjust_allocations(db, rfq_code, payload, admin, audit))


@router.get("/quan-tri/dieu-phoi/{rfq_code}", response_class=HTMLResponse)
def coordination_page(
    rfq_code: str,
    request: Request,
    db: Database,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
) -> HTMLResponse:
    rfq = get_rfq(db, rfq_code)
    rows = db.execute(
        select(Workshop, RfqBid, RfqAllocation, ProductionBatch.batch_code, MediaAsset.thumb_path)
        .select_from(RfqBid)
        .join(Workshop, Workshop.id == RfqBid.workshop_id)
        .outerjoin(RfqAllocation, RfqAllocation.bid_id == RfqBid.id)
        .outerjoin(ProductionBatch, ProductionBatch.id == RfqAllocation.production_batch_id)
        .outerjoin(MediaAsset, MediaAsset.id == Workshop.cover_media_id)
        .where(RfqBid.rfq_id == rfq.id, RfqBid.status.in_(("active", "accepted")))
        .order_by(Workshop.name_vi, Workshop.id)
    ).all()
    assigned = [row for row in rows if row[2] is not None]
    window = DeliveryWindow.for_order(rfq.deadline, rfq.status, request.app.state.clock())
    days_late = {bid.id: window.days_late(bid.lead_time_days) for _, bid, *_ in rows}
    total_allocated: int = sum(a.allocated_quantity for _, _, a, _, _ in assigned)
    locked = rfq.status in ("in_production", "delivered") or any(row[3] for row in assigned)
    events = db.scalars(
        select(RfqActivityLog)
        .where(RfqActivityLog.rfq_id == rfq.id)
        .order_by(RfqActivityLog.created_at.desc(), RfqActivityLog.id.desc())
        .limit(3)
    ).all()
    batch_codes = {shop.id: batch for shop, _, _, batch, _ in assigned if batch}
    trace = next(
        (batch_codes[e.workshop_id] for e in events if e.workshop_id in batch_codes),
        next(iter(batch_codes.values()), None),
    )
    cover = (
        db.scalar(
            select(MediaAsset.medium_path)
            .join(Product, Product.cover_media_id == MediaAsset.id)
            .where(Product.id == rfq.source_product_id)
        )
        if rfq.source_product_id
        else None
    )
    latest = db.execute(
        select(CommunityPost, MediaAsset.thumb_path)
        .outerjoin(MediaAsset, MediaAsset.id == CommunityPost.cover_media_id)
        .order_by(CommunityPost.published_at.desc(), CommunityPost.id.desc())
        .limit(1)
    ).first()
    lang = get_request_lang(request)
    return templates.TemplateResponse(
        request=request,
        name="admin/rfq_coordination.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("coordination.page_title", lang, code=rfq_code),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href="/quan-tri/dieu-phoi", db=db),
            "rfq": rfq,
            "rows": rows,
            "days_late": days_late,
            "has_late_offers": any(days_late.values()),
            "assigned": assigned,
            "candidates": remaining_workshops(db, rfq),
            "locked": locked,
            "editable": bool(rows) and rfq.status in ("bidding", "accepted") and not locked,
            "allocated": total_allocated,
            "events": events,
            "trace": trace,
            "cover": cover,
            "latest": latest,
            "participants": len(rows) if rfq.status == "bidding" else len(assigned),
            "pending": db.scalar(
                select(func.count())
                .select_from(WorkshopApplication)
                .where(WorkshopApplication.status == "pending")
            ),
        },
    )
