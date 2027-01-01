"""Workshop visit tickets and artisan scheduling."""

from typing import Annotated, get_args
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.responses import ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.models.visit_booking import VisitBooking
from app.models.workshop import Workshop
from app.routers.api.rfqs import private_response
from app.routers.dependencies import (
    get_audit_service,
    get_db,
    get_request_lang,
    get_settings,
    get_templates,
)
from app.routers.guards import require_roles_api, require_roles_web
from app.routers.web.portals import build_artisan_sidebar
from app.services.audit_service import AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.visit_booking_service import (
    ArtisanVisit,
    TicketLink,
    VisitDecision,
    VisitFilter,
    VisitRequest,
    artisan_visits,
    checkin_qr,
    create_visit,
    decide_visit,
    ticket_contact,
    visit_error,
)

router = APIRouter(tags=["visits"], dependencies=[Depends(private_response)])
Database = Annotated[Session, Depends(get_db)]
Audit = Annotated[AuditService, Depends(get_audit_service)]
Artisan = Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))]
Templates = Annotated[Jinja2Templates, Depends(get_templates)]
PRIVATE = {"Cache-Control": "private, no-store"}
SCHEDULE = "/nghe-nhan/lich-tham-quan"


@router.post("/api/workshops/{slug}/bookings", status_code=201)
def book(
    slug: str, payload: VisitRequest, request: Request, db: Database, audit: Audit
) -> ApiResponse[TicketLink]:
    return ApiResponse(
        data=create_visit(
            db, audit, slug, request.state.current_user, payload, request.app.state.clock()
        )
    )


@router.get("/api/bookings/{booking_code}/qr")
def qr(
    booking_code: str, db: Database, settings: Annotated[Settings, Depends(get_settings)]
) -> Response:
    code = db.scalar(
        select(VisitBooking.booking_code).where(VisitBooking.booking_code == booking_code)
    )
    if code is None:
        raise visit_error(404, "missing")
    return Response(
        checkin_qr(settings.public_base_url, code), media_type="image/png", headers=PRIVATE
    )


@router.get("/dat-lich/{booking_code}", response_class=HTMLResponse)
def ticket(booking_code: str, request: Request, db: Database, templates: Templates) -> Response:
    lang = get_request_lang(request)
    result = db.execute(
        select(VisitBooking, Workshop)
        .join(Workshop)
        .where(VisitBooking.booking_code == booking_code)
    ).one_or_none()
    if result is None:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            status_code=404,
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_message": translate("visits.errors.missing", lang),
            },
            headers=PRIVATE,
        )
    booking, workshop = result
    phone, email = ticket_contact(booking, workshop.owner_user_id, request.state.current_user)
    return templates.TemplateResponse(
        request=request,
        name="bookings/ticket.html",
        headers=PRIVATE,
        context={
            "page_title": translate("visits.ticket.page_title", lang),
            "active_nav": "workshops",
            "workshop": workshop,
            "booking": booking,
            "phone": phone,
            "email": email,
        },
    )


@router.get("/api/artisan/bookings")
def bookings(
    db: Database, artisan: Artisan, status: VisitFilter = "pending"
) -> ApiResponse[list[ArtisanVisit]]:
    return ApiResponse(data=artisan_visits(db, artisan.id, status))


@router.patch("/api/artisan/bookings/{booking_id}")
def decide(
    booking_id: UUID, payload: VisitDecision, db: Database, artisan: Artisan, audit: Audit
) -> ApiResponse[ArtisanVisit]:
    return ApiResponse(data=decide_visit(db, audit, artisan.id, booking_id, payload))


@router.get(SCHEDULE, response_class=HTMLResponse)
def schedule(
    request: Request,
    db: Database,
    templates: Templates,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    status: VisitFilter = "pending",
) -> Response:
    lang = get_request_lang(request)
    return templates.TemplateResponse(
        request=request,
        name="artisan/visit_bookings.html",
        headers=PRIVATE,
        context={
            "page_title": translate("visits.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href=SCHEDULE, db=db, owner_user_id=artisan.id
            ),
            "portal_user": artisan,
            "bookings": artisan_visits(db, artisan.id, status),
            "filters": get_args(VisitFilter),
            "selected": status,
        },
    )
