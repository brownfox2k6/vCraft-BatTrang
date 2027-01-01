"""Role-protected SSR workspace portal shells (/nghe-nhan and /quan-tri)."""

import uuid
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.i18n import Lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.i18n.formatting import format_datetime
from app.models.auth import UserRole
from app.models.batch import BatchStatus
from app.models.community import CommunityPost, CommunityPostCategory, CommunityPostVisibility
from app.models.product import GlazeType
from app.repositories.product_repository import ProductRepository
from app.routers.dependencies import (
    get_admin_workshop_review_service,
    get_admin_workshop_service,
    get_artisan_batch_service,
    get_artisan_product_service,
    get_artisan_workshop_service,
    get_audit_service,
    get_community_post_service,
    get_db,
    get_product_repository,
    get_request_lang,
    get_settings,
    get_templates,
)
from app.routers.guards import WebForbiddenError, require_roles_web
from app.services.admin_dashboard import (
    admin_sidebar_badges,
    dashboard_charts,
    dashboard_orders,
    dashboard_totals,
)
from app.services.admin_workshop_review_service import (
    AdminWorkshopApplicationItem,
    AdminWorkshopReviewService,
)
from app.services.admin_workshop_service import (
    AdminWorkshopItem,
    AdminWorkshopService,
)
from app.services.artisan_batch_service import (
    ArtisanBatchError,
    ArtisanBatchService,
)
from app.services.artisan_dashboard import artisan_sidebar_badges, build_artisan_dashboard
from app.services.artisan_product_service import (
    ArtisanProductError,
    ArtisanProductService,
)
from app.services.artisan_workshop_service import (
    ArtisanWorkshopError,
    ArtisanWorkshopService,
)
from app.services.audit_service import AuditAction, AuditService
from app.services.auth_service import AuthenticatedUser
from app.services.community_post_service import CommunityPostItem, CommunityPostService
from app.services.vietqr_service import SUPPORTED_BANKS

router = APIRouter(tags=["web-portals"])

_VALID_STATUS_FILTERS: frozenset[str] = frozenset({"pending", "approved", "rejected", "all"})
_VALID_WORKSHOP_STATUS_FILTERS: frozenset[str] = frozenset({"all", "active", "locked"})


def build_artisan_sidebar(
    lang: Lang,
    *,
    active_href: str,
    db: Session | None = None,
    owner_user_id: uuid.UUID | None = None,
    badges: Mapping[str, int] | None = None,
) -> list[dict[str, object]]:
    """Build synchronized Artisan Workspace navigation links shared across /nghe-nhan/* pages."""
    resolved_badges: Mapping[str, int] = (
        badges
        if badges is not None
        else (
            artisan_sidebar_badges(db, owner_user_id).to_href_map()
            if db is not None and owner_user_id is not None
            else {}
        )
    )
    items: list[tuple[str, str]] = [
        (translate("portals.artisan.nav_overview", lang), "/nghe-nhan"),
        (translate("portals.artisan.nav_profile", lang), "/nghe-nhan/ho-so"),
        (translate("portals.artisan.nav_products", lang), "/nghe-nhan/san-pham"),
        (translate("portals.artisan.nav_batches", lang), "/nghe-nhan/lo-san-xuat"),
        (translate("artisan_bids.page_title", lang), "/nghe-nhan/bao-gia"),
        (translate("orders.nav_artisan", lang), "/nghe-nhan/don-hang"),
        (translate("visits.page_title", lang), "/nghe-nhan/lich-tham-quan"),
        (translate("admin_news.page_title", lang), "/nghe-nhan/tin-tuc"),
    ]
    return [
        {
            "label": label,
            "href": href,
            "active": active_href == href,
            "badge_count": int(resolved_badges.get(href, 0)),
        }
        for label, href in items
    ]


def build_admin_sidebar(
    lang: Lang,
    *,
    active_href: str,
    db: Session | None = None,
    badges: Mapping[str, int] | None = None,
) -> list[dict[str, object]]:
    """Build synchronized Management Board navigation links shared across /quan-tri/* pages."""
    resolved_badges: Mapping[str, int] = (
        badges if badges is not None else (admin_sidebar_badges(db) if db is not None else {})
    )
    items: list[tuple[str, str]] = [
        (translate("portals.admin.nav_overview", lang), "/quan-tri"),
        (translate("portals.admin.nav_approvals", lang), "/quan-tri/ho-so-cho-duyet"),
        (translate("portals.admin.nav_workshops", lang), "/quan-tri/ho-gia-dinh"),
        (translate("coordination.nav", lang), "/quan-tri/dieu-phoi"),
        (translate("orders.nav_admin", lang), "/quan-tri/don-hang"),
        (translate("admin_news.page_title", lang), "/quan-tri/tin-cong-dong"),
        (translate("board.audit", lang), "/quan-tri/nhat-ky"),
    ]
    return [
        {
            "label": label,
            "href": href,
            "active": active_href == href,
            "badge_count": int(resolved_badges.get(href, 0)),
        }
        for label, href in items
    ]


def _serialize_bootstrap_item(item: AdminWorkshopApplicationItem, lang: Lang) -> dict[str, object]:
    payload = item.model_dump(mode="json")
    payload["submitted_at_display"] = format_datetime(item.created_at, lang)
    payload["reviewed_at_display"] = (
        format_datetime(item.reviewed_at, lang) if item.reviewed_at else None
    )
    return payload


def _serialize_community_post(item: CommunityPostItem, lang: Lang) -> dict[str, object]:
    payload = item.model_dump(mode="json")
    payload["published_at_display"] = format_datetime(item.published_at, lang)
    return payload


@router.get("/quan-tri/tin-cong-dong", response_class=HTMLResponse)
def admin_community_news_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    service: Annotated[CommunityPostService, Depends(get_community_post_service)],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    category: Annotated[str | None, Query()] = None,
    visibility: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
) -> HTMLResponse:
    """Render Admin community news management with current filters and post list."""
    category_filter = (
        category if category in {item.value for item in CommunityPostCategory} else None
    )
    visibility_filter = (
        visibility if visibility in {item.value for item in CommunityPostVisibility} else None
    )
    cleaned_q = (q or "").strip()
    posts = service.list_posts(
        category=category_filter,
        visibility=visibility_filter,
        q=cleaned_q,
    )
    return templates.TemplateResponse(
        request=request,
        name="admin/community_news.html",
        context={
            "page_title": translate("admin_news.page_title", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(
                lang, active_href="/quan-tri/tin-cong-dong", db=db
            ),
            "portal_user": admin,
            "posts": posts,
            "initial_q": cleaned_q,
            "initial_category": category_filter,
            "initial_visibility": visibility_filter,
            "bootstrap_payload": {
                "lang": lang,
                "items": [_serialize_community_post(item, lang) for item in posts],
                "i18n": {
                    "empty": translate("admin_news.empty", lang),
                    "pinned": translate("admin_news.pinned", lang),
                    "categories": {
                        key: translate(f"admin_news.{key}", lang)
                        for key in ("material_price", "power_schedule", "policy", "event")
                    },
                    "visibility": {
                        "public": translate("admin_news.public", lang),
                        "internal": translate("admin_news.internal", lang),
                    },
                    "actions": {
                        "edit": translate("admin_news.actions.edit", lang),
                        "pin": translate("admin_news.actions.pin", lang),
                        "unpin": translate("admin_news.actions.unpin", lang),
                        "changeVisibility": translate("admin_news.actions.change_visibility", lang),
                        "delete": translate("admin_news.actions.delete", lang),
                        "confirmDelete": translate("admin_news.actions.confirm_delete", lang),
                    },
                    "messages": {
                        "loadFailed": translate("admin_news.messages.load_failed", lang),
                        "actionFailed": translate("admin_news.messages.action_failed", lang),
                        "validationFailed": translate(
                            "admin_news.messages.validation_failed", lang
                        ),
                        "created": translate("admin_news.messages.created", lang),
                        "updated": translate("admin_news.messages.updated", lang),
                        "deleted": translate("admin_news.messages.deleted", lang),
                    },
                },
            },
        },
    )


@router.get("/nghe-nhan", response_class=HTMLResponse)
def artisan_portal(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    """Render the Artisan workspace dashboard with isolated live KPIs, SVG charts, and todos."""
    summary = build_artisan_dashboard(db, artisan.id, lang)
    return templates.TemplateResponse(
        request=request,
        name="portals/artisan.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("portals.artisan.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang,
                active_href="/nghe-nhan",
                badges=summary.sidebar_badges.to_href_map(),
            ),
            "portal_user": artisan,
            "dashboard": summary,
        },
    )


@router.get("/nghe-nhan/ho-so", response_class=HTMLResponse)
def artisan_workshop_profile_page(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    service: Annotated[ArtisanWorkshopService, Depends(get_artisan_workshop_service)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render the Artisan workshop profile self-management form."""
    try:
        profile = service.get_profile_for_user(artisan)
    except ArtisanWorkshopError as exc:
        if exc.status_code == 403:
            raise WebForbiddenError(exc.message_key) from exc
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_heading": translate("workshops_public.detail.not_found_heading", lang),
                "error_message": translate(exc.message_key, lang),
                "primary_cta_href": "/nghe-nhan",
                "primary_cta_label": translate("portals.artisan.nav_overview", lang),
            },
            status_code=404,
        )

    max_files = settings.media_max_files_per_request
    max_bytes = settings.media_max_bytes
    max_mb = max(1, max_bytes // (1024 * 1024))
    bootstrap_payload = {
        "lang": lang,
        "workshop": profile.model_dump(mode="json"),
        "i18n": {
            "media": {
                "cover_badge": translate("artisan_profile.media.cover_badge", lang),
                "set_cover": translate("artisan_profile.media.set_cover", lang),
                "move_up": translate("artisan_profile.media.move_up", lang),
                "move_down": translate("artisan_profile.media.move_down", lang),
                "move_up_aria": translate("artisan_profile.media.move_up_aria", lang),
                "move_down_aria": translate("artisan_profile.media.move_down_aria", lang),
                "remove": translate("artisan_profile.media.remove", lang),
                "remove_aria": translate("artisan_profile.media.remove_aria", lang),
                "empty_gallery": translate("artisan_profile.media.empty_gallery", lang),
                "empty_certificate": translate("artisan_profile.media.empty_certificate", lang),
            },
            "actions": {
                "save": translate("artisan_profile.actions.save", lang),
                "saving": translate("artisan_profile.actions.saving", lang),
            },
            "messages": {
                "save_success": translate("artisan_profile.messages.save_success", lang),
                "save_failed": translate("artisan_profile.messages.save_failed", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="artisan/workshop_profile.html",
        context={
            "page_title": translate("artisan_profile.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href="/nghe-nhan/ho-so", db=db, owner_user_id=artisan.id
            ),
            "portal_user": artisan,
            "workshop": profile,
            "supported_banks": SUPPORTED_BANKS,
            "max_files": max_files,
            "max_bytes": max_bytes,
            "max_mb": max_mb,
            "bootstrap_payload": bootstrap_payload,
        },
    )


@router.get("/nghe-nhan/san-pham", response_class=HTMLResponse)
def artisan_products_page(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    product_service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
    product_repo: Annotated[ProductRepository, Depends(get_product_repository)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render the Artisan Workspace ceramic product CRUD management page."""
    try:
        products = product_service.list_products_for_user(artisan, lang=lang)
    except ArtisanProductError as exc:
        if exc.status_code == 403:
            raise WebForbiddenError(exc.message_key) from exc
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_heading": translate("workshops_public.detail.not_found_heading", lang),
                "error_message": translate(exc.message_key, lang),
                "primary_cta_href": "/nghe-nhan",
                "primary_cta_label": translate("portals.artisan.nav_overview", lang),
            },
            status_code=404,
        )

    categories = [
        {
            "id": str(cat.id),
            "slug": cat.slug,
            "name": localized_field(cat, "name", lang),
        }
        for cat in product_repo.list_categories()
    ]
    glaze_options = [
        (item.value, translate(f"artisan_products.glazes.{item.value}", lang)) for item in GlazeType
    ]
    max_files = settings.media_max_files_per_request
    max_bytes = settings.media_max_bytes
    max_mb = max(1, max_bytes // (1024 * 1024))

    bootstrap_payload = {
        "lang": lang,
        "products": [item.model_dump(mode="json") for item in products],
        "i18n": {
            "count_badge_tpl": translate("artisan_products.count_badge", lang, count="__COUNT__"),
            "glazes": dict(glaze_options),
            "status": {
                "published": translate("artisan_products.status.published", lang),
                "hidden": translate("artisan_products.status.hidden", lang),
                "stock_count_tpl": translate(
                    "artisan_products.status.stock_count", lang, count="__COUNT__"
                ),
                "out_of_stock": translate("artisan_products.status.out_of_stock", lang),
                "rfq_only": translate("artisan_products.status.rfq_only", lang),
            },
            "empty": {
                "heading": translate("artisan_products.empty.heading", lang),
                "body": translate("artisan_products.empty.body", lang),
            },
            "form": {
                "create_heading": translate("artisan_products.form.create_heading", lang),
                "edit_heading": translate("artisan_products.form.edit_heading", lang),
            },
            "actions": {
                "create": translate("artisan_products.actions.create", lang),
                "creating": translate("artisan_products.actions.creating", lang),
                "save": translate("artisan_products.actions.save", lang),
                "saving": translate("artisan_products.actions.saving", lang),
                "edit": translate("artisan_products.actions.edit", lang),
                "delete": translate("artisan_products.actions.delete", lang),
                "publish": translate("artisan_products.actions.publish", lang),
                "hide": translate("artisan_products.actions.hide", lang),
                "confirm_delete": translate("artisan_products.actions.confirm_delete", lang),
            },
            "media": {
                "cover_badge": translate("artisan_profile.media.cover_badge", lang),
                "set_cover": translate("artisan_profile.media.set_cover", lang),
                "remove": translate("artisan_profile.media.remove", lang),
            },
            "messages": {
                "create_success": translate("artisan_products.messages.create_success", lang),
                "update_success": translate("artisan_products.messages.update_success", lang),
                "delete_success": translate("artisan_products.messages.delete_success", lang),
                "action_failed": translate("artisan_products.messages.action_failed", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="artisan/products.html",
        context={
            "page_title": translate("artisan_products.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href="/nghe-nhan/san-pham", db=db, owner_user_id=artisan.id
            ),
            "portal_user": artisan,
            "products": products,
            "categories": categories,
            "glaze_options": glaze_options,
            "max_files": max_files,
            "max_bytes": max_bytes,
            "max_mb": max_mb,
            "bootstrap_payload": bootstrap_payload,
        },
    )


@router.get("/nghe-nhan/lo-san-xuat", response_class=HTMLResponse)
def artisan_batches_page(
    request: Request,
    artisan: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))],
    batch_service: Annotated[ArtisanBatchService, Depends(get_artisan_batch_service)],
    product_service: Annotated[ArtisanProductService, Depends(get_artisan_product_service)],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> Response:
    """Render the Artisan Workspace production batch & milestone log management page."""
    try:
        batches = batch_service.list_batches_for_user(artisan, lang=lang)
        products = product_service.list_products_for_user(artisan, lang=lang)
    except (ArtisanBatchError, ArtisanProductError) as exc:
        if exc.status_code == 403:
            raise WebForbiddenError(exc.message_key) from exc
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context={
                "page_title": translate("errors.404.page_title", lang),
                "error_heading": translate("workshops_public.detail.not_found_heading", lang),
                "error_message": translate(exc.message_key, lang),
                "primary_cta_href": "/nghe-nhan",
                "primary_cta_label": translate("portals.artisan.nav_overview", lang),
            },
            status_code=404,
        )

    status_options = [
        (item.value, translate(f"artisan_batches.statuses.{item.value}", lang))
        for item in BatchStatus
    ]
    workshop_products = [
        {
            "id": str(prod.id),
            "slug": prod.slug,
            "name": localized_field(prod, "name", lang),
            "is_published": prod.is_published,
        }
        for prod in products
    ]
    max_bytes = settings.media_max_bytes
    max_mb = max(1, max_bytes // (1024 * 1024))

    bootstrap_payload = {
        "lang": lang,
        "public_base_url": settings.public_base_url,
        "batches": [item.model_dump(mode="json") for item in batches],
        "i18n": {
            "count_badge_tpl": translate("artisan_batches.count_badge", lang, count="__COUNT__"),
            "milestone_count_tpl": translate(
                "artisan_batches.milestones.count_badge", lang, count="__COUNT__"
            ),
            "qr_alt_tpl": translate("artisan_batches.qr.preview_alt", lang, batch_code="__CODE__"),
            "batch_types": {
                "exhibition": translate("artisan_batches.batch_types.exhibition", lang),
                "rfq_order": translate("artisan_batches.batch_types.rfq_order", lang),
            },
            "statuses": dict(status_options),
            "empty": {
                "heading": translate("artisan_batches.empty.heading", lang),
                "body": translate("artisan_batches.empty.body", lang),
            },
            "form": {
                "create_heading": translate("artisan_batches.form.create_heading", lang),
                "edit_heading": translate("artisan_batches.form.edit_heading", lang),
            },
            "milestones": {
                "add_heading": translate("artisan_batches.milestones.add_heading", lang),
                "edit_heading": translate("artisan_batches.milestones.edit_heading", lang),
                "empty": translate("artisan_batches.milestones.empty", lang),
                "move_up": translate("artisan_batches.milestones.move_up", lang),
                "move_down": translate("artisan_batches.milestones.move_down", lang),
            },
            "qr": {
                "section_label": translate("artisan_batches.qr.section_label", lang),
                "print_title": translate("artisan_batches.qr.print_title", lang),
                "print_brand": translate("artisan_batches.qr.print_brand", lang),
                "print_scan_note": translate("artisan_batches.qr.print_scan_note", lang),
                "print_quantity_label": translate("artisan_batches.qr.print_quantity_label", lang),
                "print_products_label": translate("artisan_batches.qr.print_products_label", lang),
            },
            "actions": {
                "create": translate("artisan_batches.actions.create", lang),
                "creating": translate("artisan_batches.actions.creating", lang),
                "save": translate("artisan_batches.actions.save", lang),
                "saving": translate("artisan_batches.actions.saving", lang),
                "edit": translate("artisan_batches.actions.edit", lang),
                "delete": translate("artisan_batches.actions.delete", lang),
                "confirm_delete": translate("artisan_batches.actions.confirm_delete", lang),
                "manage_milestones": translate("artisan_batches.actions.manage_milestones", lang),
                "add_milestone": translate("artisan_batches.actions.add_milestone", lang),
                "adding_milestone": translate("artisan_batches.actions.adding_milestone", lang),
                "save_milestone": translate("artisan_batches.actions.save_milestone", lang),
                "delete_milestone": translate("artisan_batches.actions.delete_milestone", lang),
                "confirm_delete_milestone": translate(
                    "artisan_batches.actions.confirm_delete_milestone", lang
                ),
                "remove_photo": translate("artisan_batches.actions.remove_photo", lang),
                "download_qr": translate("artisan_batches.actions.download_qr", lang),
                "print_label": translate("artisan_batches.actions.print_label", lang),
                "open_qr_page": translate("artisan_batches.actions.open_qr_page", lang),
                "print_now": translate("artisan_batches.actions.print_now", lang),
                "close_print_preview": translate(
                    "artisan_batches.actions.close_print_preview", lang
                ),
            },
            "messages": {
                "create_success": translate("artisan_batches.messages.create_success", lang),
                "update_success": translate("artisan_batches.messages.update_success", lang),
                "delete_success": translate("artisan_batches.messages.delete_success", lang),
                "milestone_create_success": translate(
                    "artisan_batches.messages.milestone_create_success", lang
                ),
                "milestone_update_success": translate(
                    "artisan_batches.messages.milestone_update_success", lang
                ),
                "milestone_delete_success": translate(
                    "artisan_batches.messages.milestone_delete_success", lang
                ),
                "action_failed": translate("artisan_batches.messages.action_failed", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="artisan/batches.html",
        context={
            "page_title": translate("artisan_batches.page_title", lang),
            "workspace_role_label": translate("portals.artisan.role_label", lang),
            "sidebar_items": build_artisan_sidebar(
                lang, active_href="/nghe-nhan/lo-san-xuat", db=db, owner_user_id=artisan.id
            ),
            "portal_user": artisan,
            "batches": batches,
            "workshop_products": workshop_products,
            "status_options": status_options,
            "max_bytes": max_bytes,
            "max_mb": max_mb,
            "bootstrap_payload": bootstrap_payload,
        },
    )


@router.get("/quan-tri", response_class=HTMLResponse)
@router.get("/quan-tri/dieu-phoi", response_class=HTMLResponse)
def admin_portal(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    path = request.url.path
    queue = path == "/quan-tri/dieu-phoi"
    return templates.TemplateResponse(
        request=request,
        name="portals/admin.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate(
                "coordination.nav" if queue else "portals.admin.page_title", lang
            ),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href=path, db=db),
            "queue": queue,
            "orders": dashboard_orders(db, open_only=queue),
            "totals": {} if queue else dashboard_totals(db),
            "charts": None if queue else dashboard_charts(db),
            "news": None
            if queue
            else db.scalar(
                select(CommunityPost)
                .order_by(CommunityPost.published_at.desc(), CommunityPost.id.desc())
                .limit(1)
            ),
        },
    )


@router.get("/quan-tri/nhat-ky", response_class=HTMLResponse)
def admin_audit_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    audit: Annotated[AuditService, Depends(get_audit_service)],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
) -> HTMLResponse:
    limit = 20
    entries, total = audit.list_recent(limit=limit)
    return templates.TemplateResponse(
        request=request,
        name="admin/audit.html",
        headers={"Cache-Control": "private, no-store"},
        context={
            "page_title": translate("board.audit", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href=request.url.path, db=db),
            "entries": entries,
            "total": total,
            "limit": limit,
            "actions": list(AuditAction),
        },
    )


@router.get("/quan-tri/ho-so-cho-duyet", response_class=HTMLResponse)
def admin_workshop_applications_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    review_service: Annotated[
        AdminWorkshopReviewService, Depends(get_admin_workshop_review_service)
    ],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    status: Annotated[str, Query()] = "pending",
) -> HTMLResponse:
    """Render the Admin household workshop application moderation dashboard."""
    normalized_status = status.strip().lower()
    if normalized_status not in _VALID_STATUS_FILTERS:
        normalized_status = "pending"

    applications, counts = review_service.list_applications(status_filter=normalized_status)
    bootstrap_payload = {
        "lang": lang,
        "status": normalized_status,
        "counts": counts.model_dump(mode="json"),
        "items": [_serialize_bootstrap_item(item, lang) for item in applications],
        "i18n": {
            "statusLabels": {
                "pending": translate("admin_review.status.pending", lang),
                "approved": translate("admin_review.status.approved", lang),
                "rejected": translate("admin_review.status.rejected", lang),
            },
            "emptyMessages": {
                "pending": translate("admin_review.empty.pending", lang),
                "approved": translate("admin_review.empty.approved", lang),
                "rejected": translate("admin_review.empty.rejected", lang),
                "all": translate("admin_review.empty.all", lang),
            },
            "badges": {
                "verified": translate("admin_review.badges.verified", lang),
                "open_now": translate("admin_review.badges.open_now", lang),
                "has_experience": translate("admin_review.badges.has_experience", lang),
            },
            "fields": {
                "code": translate("admin_review.fields.code", lang),
                "slug": translate("admin_review.fields.slug", lang),
                "artisan": translate("admin_review.fields.artisan", lang),
                "email": translate("admin_review.fields.email", lang),
                "phone": translate("admin_review.fields.phone", lang),
                "address": translate("admin_review.fields.address", lang),
                "opening_hours": translate("admin_review.fields.opening_hours", lang),
                "coordinates": translate("admin_review.fields.coordinates", lang),
                "submitted_at": translate("admin_review.fields.submitted_at", lang),
                "reviewed_at": translate("admin_review.fields.reviewed_at", lang),
                "history": translate("admin_review.fields.history", lang),
                "experience": translate("admin_review.fields.experience", lang),
                "rejection_reason": translate("admin_review.fields.rejection_reason", lang),
                "workshop_photos": translate("admin_review.fields.workshop_photos", lang),
                "certificate_photos": translate("admin_review.fields.certificate_photos", lang),
                "no_photos": translate("admin_review.fields.no_photos", lang),
            },
            "actions": {
                "approve": translate("admin_review.actions.approve", lang),
                "approving": translate("admin_review.actions.approving", lang),
                "reject_toggle": translate("admin_review.actions.reject_toggle", lang),
                "confirm_reject": translate("admin_review.actions.confirm_reject", lang),
                "rejecting": translate("admin_review.actions.rejecting", lang),
                "cancel_reject": translate("admin_review.actions.cancel_reject", lang),
                "view_photo_aria": translate("admin_review.actions.view_photo_aria", lang),
            },
            "rejectForm": {
                "reason_label": translate("admin_review.reject_form.reason_label", lang),
                "reason_placeholder": translate(
                    "admin_review.reject_form.reason_placeholder", lang
                ),
                "reason_hint": translate("admin_review.reject_form.reason_hint", lang),
            },
            "lightbox": {
                "caption_workshop": translate("admin_review.lightbox.caption_workshop", lang),
                "caption_certificate": translate("admin_review.lightbox.caption_certificate", lang),
            },
            "messages": {
                "approved_success": translate("admin_review.messages.approved_success", lang),
                "rejected_success": translate("admin_review.messages.rejected_success", lang),
                "load_failed": translate("admin_review.messages.load_failed", lang),
                "review_failed": translate("admin_review.messages.review_failed", lang),
            },
            "errors": {
                "reason_invalid": translate("admin_review.errors.reason_invalid", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="admin/workshop_applications.html",
        context={
            "page_title": translate("admin_review.page_title", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(
                lang, active_href="/quan-tri/ho-so-cho-duyet", db=db
            ),
            "portal_user": admin,
            "initial_status": normalized_status,
            "counts": counts,
            "applications": applications,
            "bootstrap_payload": bootstrap_payload,
        },
    )


def _serialize_workshop_item(item: AdminWorkshopItem, lang: Lang) -> dict[str, object]:
    payload = item.model_dump(mode="json")
    payload["created_at_display"] = format_datetime(item.created_at, lang)
    payload["locked_at_display"] = format_datetime(item.locked_at, lang) if item.locked_at else None
    return payload


@router.get("/quan-tri/ho-gia-dinh", response_class=HTMLResponse)
def admin_workshops_page(
    request: Request,
    admin: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ADMIN))],
    workshop_service: Annotated[AdminWorkshopService, Depends(get_admin_workshop_service)],
    db: Annotated[Session, Depends(get_db)],
    templates: Annotated[Jinja2Templates, Depends(get_templates)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    q: Annotated[str | None, Query()] = None,
    status: Annotated[str, Query()] = "all",
) -> HTMLResponse:
    """Render the Admin household workshop provisioning and lock management dashboard."""
    normalized_status = status.strip().lower()
    if normalized_status not in _VALID_WORKSHOP_STATUS_FILTERS:
        normalized_status = "all"
    cleaned_q = " ".join((q or "").split())

    workshops, counts = workshop_service.list_workshops(
        q=cleaned_q or None,
        status_filter=normalized_status,
    )
    bootstrap_payload = {
        "lang": lang,
        "q": cleaned_q,
        "status": normalized_status,
        "counts": counts.model_dump(mode="json"),
        "items": [_serialize_workshop_item(item, lang) for item in workshops],
        "i18n": {
            "statusLabels": {
                "active": translate("admin_workshops.status.active", lang),
                "locked": translate("admin_workshops.status.locked", lang),
            },
            "emptyMessages": {
                "all": translate("admin_workshops.empty.all", lang),
                "active": translate("admin_workshops.empty.active", lang),
                "locked": translate("admin_workshops.empty.locked", lang),
            },
            "originLabels": {
                "direct": translate("admin_workshops.origin.direct", lang),
                "application": translate("admin_workshops.origin.application", lang),
            },
            "badges": {
                "verified": translate("admin_workshops.badges.verified", lang),
            },
            "fields": {
                "artisan": translate("admin_workshops.fields.artisan", lang),
                "email": translate("admin_workshops.fields.email", lang),
                "phone": translate("admin_workshops.fields.phone", lang),
                "address": translate("admin_workshops.fields.address", lang),
                "slug": translate("admin_workshops.fields.slug", lang),
                "created_at": translate("admin_workshops.fields.created_at", lang),
                "locked_at": translate("admin_workshops.fields.locked_at", lang),
                "locked_reason": translate("admin_workshops.fields.locked_reason", lang),
            },
            "actions": {
                "lock_toggle": translate("admin_workshops.actions.lock_toggle", lang),
                "confirm_lock": translate("admin_workshops.actions.confirm_lock", lang),
                "locking": translate("admin_workshops.actions.locking", lang),
                "cancel_lock": translate("admin_workshops.actions.cancel_lock", lang),
                "unlock": translate("admin_workshops.actions.unlock", lang),
                "unlocking": translate("admin_workshops.actions.unlocking", lang),
                "copy_credentials": translate("admin_workshops.actions.copy_credentials", lang),
                "copied": translate("admin_workshops.actions.copied", lang),
            },
            "provision": {
                "submit": translate("admin_workshops.provision.submit", lang),
                "submitting": translate("admin_workshops.provision.submitting", lang),
            },
            "handover": {
                "auto_badge": translate("admin_workshops.handover.auto_badge", lang),
                "custom_badge": translate("admin_workshops.handover.custom_badge", lang),
            },
            "lockForm": {
                "reason_label": translate("admin_workshops.lock_form.reason_label", lang),
                "reason_placeholder": translate(
                    "admin_workshops.lock_form.reason_placeholder", lang
                ),
                "reason_hint": translate("admin_workshops.lock_form.reason_hint", lang),
            },
            "messages": {
                "provision_success": translate("admin_workshops.messages.provision_success", lang),
                "lock_success": translate("admin_workshops.messages.lock_success", lang),
                "unlock_success": translate("admin_workshops.messages.unlock_success", lang),
                "load_failed": translate("admin_workshops.messages.load_failed", lang),
                "action_failed": translate("admin_workshops.messages.action_failed", lang),
            },
        },
    }

    return templates.TemplateResponse(
        request=request,
        name="admin/workshops.html",
        context={
            "page_title": translate("admin_workshops.page_title", lang),
            "workspace_role_label": translate("portals.admin.role_label", lang),
            "sidebar_items": build_admin_sidebar(lang, active_href="/quan-tri/ho-gia-dinh", db=db),
            "portal_user": admin,
            "initial_q": cleaned_q,
            "initial_status": normalized_status,
            "counts": counts,
            "workshops": workshops,
            "bootstrap_payload": bootstrap_payload,
        },
    )
