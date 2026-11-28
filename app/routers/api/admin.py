"""Management Board (Admin) REST API endpoints (/api/admin/*)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from app.core.responses import ApiError, ApiResponse
from app.i18n.catalog import translate
from app.models.auth import UserRole
from app.routers.auth_cookies import get_client_ip
from app.routers.dependencies import (
    get_admin_workshop_review_service,
    get_audit_service,
    get_request_lang,
)
from app.routers.guards import require_roles_api
from app.services.admin_workshop_review_service import (
    AdminReviewError,
    AdminWorkshopApplicationItem,
    AdminWorkshopReviewService,
    RejectApplicationInput,
    ReviewApplicationResult,
)
from app.services.audit_service import AuditLogEntry, AuditService
from app.services.auth_service import AuthenticatedUser

router = APIRouter(prefix="/api/admin", tags=["admin"])


def _review_error_response(exc: AdminReviewError, lang: str) -> JSONResponse:
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    meta: dict[str, object] = {"field_errors": field_errors} if field_errors else {}
    body = ApiResponse[None](
        meta=meta,
        error=ApiError(code=exc.code, message=translate(exc.message_key, lang)),
    )
    return JSONResponse(status_code=exc.status_code, content=body.model_dump(mode="json"))


@router.get("/audit-logs", response_model=ApiResponse[list[AuditLogEntry]])
def list_audit_logs(
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    action: Annotated[str | None, Query()] = None,
) -> ApiResponse[list[AuditLogEntry]]:
    """Return recent security and administrative audit log entries for Admin inspection."""
    entries = audit_service.list_recent(limit=limit, offset=offset, action=action)
    return ApiResponse(
        data=entries,
        meta={"limit": limit, "offset": offset, "count": len(entries)},
    )


@router.get(
    "/workshop-applications",
    response_model=ApiResponse[list[AdminWorkshopApplicationItem]],
)
def list_workshop_applications(
    request: Request,
    _admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
    status: Annotated[str, Query()] = "pending",
) -> ApiResponse[list[AdminWorkshopApplicationItem]] | JSONResponse:
    """List household workshop applications filtered by status with per-status counts."""
    lang = get_request_lang(request)
    try:
        items, counts = review_service.list_applications(status_filter=status)
    except AdminReviewError as exc:
        return _review_error_response(exc, lang)
    return ApiResponse(
        data=items,
        meta={
            "status": status.strip().lower(),
            "count": len(items),
            "counts": counts.model_dump(mode="json"),
        },
    )


@router.post(
    "/workshop-applications/{application_id}/approve",
    response_model=ApiResponse[ReviewApplicationResult],
)
def approve_workshop_application(
    application_id: uuid.UUID,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
) -> ApiResponse[ReviewApplicationResult] | JSONResponse:
    """Approve a pending application, activate its Artisan owner, and create a verified Workshop."""
    lang = get_request_lang(request)
    try:
        result = review_service.approve_application(
            application_id=application_id,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminReviewError as exc:
        return _review_error_response(exc, lang)
    return ApiResponse(data=result)


@router.post(
    "/workshop-applications/{application_id}/reject",
    response_model=ApiResponse[ReviewApplicationResult],
)
def reject_workshop_application(
    application_id: uuid.UUID,
    payload: RejectApplicationInput,
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
) -> ApiResponse[ReviewApplicationResult] | JSONResponse:
    """Reject a pending application with a mandatory reason while keeping the user inactive."""
    lang = get_request_lang(request)
    try:
        result = review_service.reject_application(
            application_id=application_id,
            reason=payload.reason,
            admin_user_id=admin.id,
            admin_email=admin.email,
            ip_address=get_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
    except AdminReviewError as exc:
        return _review_error_response(exc, lang)
    return ApiResponse(data=result)
