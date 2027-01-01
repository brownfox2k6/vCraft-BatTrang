"""Artisan RFQ inbox and sealed bid endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.responses import ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.api.rfqs import local_today, private_response
from app.routers.dependencies import get_audit_service, get_db, get_request_lang, get_templates
from app.routers.guards import WebForbiddenError, require_roles_api, require_roles_web
from app.routers.web.portals import build_artisan_sidebar
from app.services.artisan_rfq_service import (
    BidPatch,
    BidTerms,
    Invitation,
    change_bid,
    eligible_workshop,
    list_invitations,
)
from app.services.audit_service import AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.rfq_production import (
    AllocationView,
    Progress,
    list_allocations,
    update_production,
)
from app.services.rfq_service import rfq_error

router = APIRouter(tags=["artisan-rfqs"], dependencies=[Depends(private_response)])
Db = Annotated[Session, Depends(get_db)]
Artisan = Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))]
Audit = Annotated[AuditService, Depends(get_audit_service)]
PAGE = "/nghe-nhan/bao-gia"
BIDS = "/api/rfqs/{rfq_code}/bids"


@router.get("/api/artisan/rfqs")
def inbox(db: Db, artisan: Artisan) -> ApiResponse[list[Invitation]]:
    shop = eligible_workshop(db, artisan.id)
    if shop is None:
        raise rfq_error(403, "forbidden")
    return ApiResponse(data=list_invitations(db, shop))


@router.get(PAGE, response_class=HTMLResponse)
def workspace(
    request: Request,
    db: Db,
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
) -> HTMLResponse:
    shop = eligible_workshop(db, artisan.id)
    if shop is None:
        raise WebForbiddenError()
    lang = get_request_lang(request)
    return templates.TemplateResponse(
        request=request,
        name="artisan/rfq_bids.html",
        context={
            "page_title": translate("artisan_bids.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href=PAGE, db=db, owner_user_id=artisan.id
            ),
            "items": list_invitations(db, shop),
            "awards": {item.rfq_code: item for item in list_allocations(db, shop)},
        },
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/api/artisan/rfq-allocations")
def awards(db: Db, artisan: Artisan) -> ApiResponse[list[AllocationView]]:
    shop = eligible_workshop(db, artisan.id)
    if shop is None:
        raise rfq_error(403, "forbidden")
    return ApiResponse(data=list_allocations(db, shop))


@router.post("/api/artisan/rfq-allocations/{allocation_id}/start-production")
def start_production(
    allocation_id: UUID, request: Request, db: Db, artisan: Artisan, audit: Audit
) -> ApiResponse[AllocationView]:
    return ApiResponse(
        data=update_production(db, artisan, allocation_id, None, local_today(request), audit)
    )


@router.patch("/api/artisan/rfq-allocations/{allocation_id}/progress")
def progress(
    allocation_id: UUID, payload: Progress, request: Request, db: Db, artisan: Artisan, audit: Audit
) -> ApiResponse[AllocationView]:
    return ApiResponse(
        data=update_production(db, artisan, allocation_id, payload, local_today(request), audit)
    )


@router.post(BIDS)
def submit(
    rfq_code: str, payload: BidTerms, db: Db, artisan: Artisan, audit: Audit
) -> ApiResponse[Invitation]:
    return ApiResponse(data=change_bid(db, artisan, rfq_code, payload, audit))


@router.patch(BIDS)
def revise(
    rfq_code: str, payload: BidPatch, db: Db, artisan: Artisan, audit: Audit
) -> ApiResponse[Invitation]:
    return ApiResponse(data=change_bid(db, artisan, rfq_code, payload, audit))


@router.delete(BIDS)
def withdraw(rfq_code: str, db: Db, artisan: Artisan, audit: Audit) -> ApiResponse[Invitation]:
    return ApiResponse(data=change_bid(db, artisan, rfq_code, None, audit))
