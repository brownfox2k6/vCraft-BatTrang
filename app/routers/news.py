"""Public village news and the verified artisan bulletin."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.i18n.catalog import translate
from app.i18n.fallback import localized_field
from app.models.auth import UserRole
from app.models.community import CommunityPostCategory
from app.routers.dependencies import get_db, get_request_lang, get_templates
from app.routers.guards import (
    ApiGuardError,
    WebForbiddenError,
    require_roles_api,
    require_roles_web,
)
from app.routers.web.portals import build_artisan_sidebar
from app.services.auth_service import AuthenticatedUser
from app.services.news_reader import NewsCard, NewsPage, eligible_artisan, read_article, read_page

router = APIRouter(tags=["news"])
Db = Annotated[Session, Depends(get_db)]
Language = Annotated[Lang, Depends(get_request_lang)]
Templates = Annotated[Jinja2Templates, Depends(get_templates)]
PageNumber = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
WORKSPACE = "/nghe-nhan/tin-tuc"
PUBLIC = "/tin-lang-nghe"


def artisan_web(
    db: Db, user: Annotated[AuthenticatedUser, Depends(require_roles_web(UserRole.ARTISAN))]
) -> AuthenticatedUser:
    if not eligible_artisan(db, user):
        raise WebForbiddenError()
    return user


def artisan_api(
    db: Db, user: Annotated[AuthenticatedUser, Depends(require_roles_api(UserRole.ARTISAN))]
) -> AuthenticatedUser:
    if not eligible_artisan(db, user):
        raise ApiGuardError(status_code=403, code="FORBIDDEN", message_key="auth.errors.forbidden")
    return user


def envelope(result: NewsPage) -> ApiResponse[list[NewsCard]]:
    return ApiResponse(data=result.items, meta=result.model_dump(exclude={"items"}))


@router.get("/api/news")
def public_feed(
    db: Db, lang: Language, category: str = "", page: PageNumber = 1, page_size: PageSize = 12
) -> ApiResponse[list[NewsCard]]:
    return envelope(
        read_page(db, lang, workspace=False, category=category, page=page, page_size=page_size)
    )


@router.get("/api/artisan/news", dependencies=[Depends(artisan_api)])
def artisan_feed(
    db: Db, lang: Language, response: Response, category: str = ""
) -> ApiResponse[list[NewsCard]]:
    response.headers["Cache-Control"] = "private, no-store"
    return envelope(read_page(db, lang, workspace=True, category=category))


def context(
    lang: Lang,
    user: AuthenticatedUser | None,
    *,
    db: Session | None = None,
) -> dict[str, object]:
    return {
        "workspace": user is not None,
        "base_path": WORKSPACE if user else PUBLIC,
        "page_title": translate("admin_news.page_title" if user else "nav.news", lang),
        "workspace_role_label": translate("portals.artisan.role_label", lang),
        "sidebar_items": (
            build_artisan_sidebar(
                lang,
                active_href=WORKSPACE,
                db=db,
                owner_user_id=user.id,
            )
            if user
            else []
        ),
        "portal_user": user,
        "active_nav": "news",
        "categories": list(CommunityPostCategory),
    }


def render_list(
    request: Request,
    templates: Jinja2Templates,
    lang: Lang,
    user: AuthenticatedUser | None,
    result: NewsPage,
    category: str,
    *,
    db: Session | None = None,
) -> Response:
    return templates.TemplateResponse(
        request=request,
        name="news/list.html",
        context=context(lang, user, db=db) | {"result": result, "category": category},
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(PUBLIC, response_class=HTMLResponse)
def public_list(
    request: Request,
    templates: Templates,
    db: Db,
    lang: Language,
    category: str = "",
    page: PageNumber = 1,
    page_size: PageSize = 12,
) -> Response:
    result = read_page(db, lang, workspace=False, category=category, page=page, page_size=page_size)
    return render_list(request, templates, lang, None, result, category)


@router.get(WORKSPACE, response_class=HTMLResponse)
def workspace_list(
    request: Request,
    templates: Templates,
    db: Db,
    lang: Language,
    user: Annotated[AuthenticatedUser, Depends(artisan_web)],
    category: str = "",
) -> Response:
    result = read_page(db, lang, workspace=True, category=category)
    return render_list(request, templates, lang, user, result, category, db=db)


def article(
    request: Request,
    templates: Jinja2Templates,
    db: Session,
    lang: Lang,
    slug: str,
    user: AuthenticatedUser | None,
) -> Response:
    item = read_article(db, slug, workspace=user is not None)
    values = context(lang, user, db=db)
    if item is None:
        return templates.TemplateResponse(
            request=request,
            name="errors/404.html",
            context=values | {"page_title": translate("errors.404.page_title", lang)},
            status_code=404,
            headers={"Cache-Control": "private, no-store"},
        )
    post, cover = item
    return templates.TemplateResponse(
        request=request,
        name="news/article.html",
        context=values
        | {"post": post, "cover": cover, "page_title": localized_field(post, "title", lang)},
        headers={"Cache-Control": "private, no-store"},
    )


@router.get(PUBLIC + "/{slug}", response_class=HTMLResponse)
def public_article(
    request: Request, templates: Templates, db: Db, lang: Language, slug: str
) -> Response:
    return article(request, templates, db, lang, slug, None)


@router.get(WORKSPACE + "/{slug}", response_class=HTMLResponse)
def workspace_article(
    request: Request,
    templates: Templates,
    db: Db,
    lang: Language,
    slug: str,
    user: Annotated[AuthenticatedUser, Depends(artisan_web)],
) -> Response:
    return article(request, templates, db, lang, slug, user)
