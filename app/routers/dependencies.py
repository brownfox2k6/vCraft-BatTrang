"""FastAPI request-scoped dependencies."""

from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import Argon2PasswordHasher
from app.i18n import DEFAULT_LANG, Lang, normalize_lang
from app.i18n.catalog import translate
from app.repositories.audit_repository import AuditRepository
from app.repositories.auth_repository import AuthRepository
from app.repositories.batch_repository import BatchRepository
from app.repositories.community_post_repository import CommunityPostRepository
from app.repositories.media_repository import MediaRepository
from app.repositories.product_repository import ProductRepository
from app.repositories.retail_order_repository import RetailOrderRepository
from app.repositories.search_repository import SearchRepository
from app.repositories.workshop_application_repository import WorkshopApplicationRepository
from app.repositories.workshop_repository import WorkshopRepository
from app.services.admin_workshop_review_service import AdminWorkshopReviewService
from app.services.admin_workshop_service import AdminWorkshopService
from app.services.artisan_batch_service import ArtisanBatchService
from app.services.artisan_product_service import ArtisanProductService
from app.services.artisan_workshop_service import ArtisanWorkshopService
from app.services.audit_service import AuditService
from app.services.auth_service import AuthError, AuthService, RateLimitExceededAuthError
from app.services.batch_qr_service import BatchQrService
from app.services.cart_service import CartService
from app.services.community_post_service import CommunityPostService
from app.services.media_service import MediaService
from app.services.public_batch_service import PublicBatchService
from app.services.public_product_service import PublicProductService
from app.services.public_workshop_service import PublicWorkshopService
from app.services.retail_order_service import RetailOrderService
from app.services.search_suggest_service import SearchSuggestService
from app.services.workshop_application_service import WorkshopApplicationService


def build_audit_service(
    db: Session,
    *,
    clock: Callable[[], datetime],
) -> AuditService:
    """Construct an AuditService bound to the supplied DB session and clock."""
    return AuditService(repository=AuditRepository(db), clock=clock)


def build_auth_service(
    db: Session,
    *,
    password_hasher: Argon2PasswordHasher,
    settings: Settings,
    clock: Callable[[], datetime],
) -> AuthService:
    """Construct an AuthService bound to the supplied DB session, audit service, and clock."""
    return AuthService(
        repository=AuthRepository(db),
        password_hasher=password_hasher,
        settings=settings,
        clock=clock,
        audit_service=build_audit_service(db, clock=clock),
    )


def translate_auth_error(exc: AuthError, lang: str) -> tuple[str, dict[str, str]]:
    """Translate an AuthError message and its per-field validation errors."""
    message = translate(exc.message_key, lang, **exc.message_params)
    field_errors = {field: translate(key, lang) for field, key in exc.field_errors.items()}
    return message, field_errors


def rate_limit_headers(exc: AuthError) -> dict[str, str] | None:
    """Return Retry-After headers when an AuthError represents rate limiting."""
    if isinstance(exc, RateLimitExceededAuthError):
        return {"Retry-After": str(exc.retry_after_seconds)}
    return None


def get_settings(request: Request) -> Settings:
    """Return the application's typed runtime Settings."""
    settings: Settings = request.app.state.settings
    return settings


def get_db(request: Request) -> Iterator[Session]:
    """Yield a scoped ORM session per HTTP request."""
    session_factory: sessionmaker[Session] = request.app.state.session_factory
    with session_factory() as session:
        yield session


def get_audit_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AuditService:
    """Build AuditService wired with the request DB session and application clock."""
    clock: Callable[[], datetime] = request.app.state.clock
    return build_audit_service(db, clock=clock)


def get_media_service(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MediaService:
    """Build MediaService wired with the request DB session and runtime settings."""
    return MediaService(repository=MediaRepository(db), settings=settings)


def get_workshop_application_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> WorkshopApplicationService:
    """Build WorkshopApplicationService wired with request DB session, hasher, and audit log."""
    password_hasher: Argon2PasswordHasher = request.app.state.password_hasher
    clock: Callable[[], datetime] = request.app.state.clock
    return WorkshopApplicationService(
        application_repository=WorkshopApplicationRepository(db),
        auth_repository=AuthRepository(db),
        media_repository=MediaRepository(db),
        password_hasher=password_hasher,
        audit_service=build_audit_service(db, clock=clock),
    )


def get_admin_workshop_review_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AdminWorkshopReviewService:
    """Build AdminWorkshopReviewService wired with request DB session, clock, and audit log."""
    clock: Callable[[], datetime] = request.app.state.clock
    return AdminWorkshopReviewService(
        application_repository=WorkshopApplicationRepository(db),
        workshop_repository=WorkshopRepository(db),
        auth_repository=AuthRepository(db),
        media_repository=MediaRepository(db),
        audit_service=build_audit_service(db, clock=clock),
        clock=clock,
    )


def get_admin_workshop_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> AdminWorkshopService:
    """Build AdminWorkshopService wired with request DB session, hasher, clock, and audit log."""
    clock: Callable[[], datetime] = request.app.state.clock
    password_hasher: Argon2PasswordHasher = request.app.state.password_hasher
    return AdminWorkshopService(
        workshop_repository=WorkshopRepository(db),
        auth_repository=AuthRepository(db),
        password_hasher=password_hasher,
        audit_service=build_audit_service(db, clock=clock),
        clock=clock,
    )


def get_community_post_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> CommunityPostService:
    """Build CommunityPostService wired with the request DB session and audit log."""
    clock: Callable[[], datetime] = request.app.state.clock
    return CommunityPostService(
        posts=CommunityPostRepository(db),
        media=MediaRepository(db),
        audit=build_audit_service(db, clock=clock),
    )


def get_public_product_service(
    db: Annotated[Session, Depends(get_db)],
) -> PublicProductService:
    """Build PublicProductService wired with the request DB session."""
    return PublicProductService(
        product_repository=ProductRepository(db),
        workshop_repository=WorkshopRepository(db),
        media_repository=MediaRepository(db),
        batch_repository=BatchRepository(db),
    )


def get_cart_service(
    db: Annotated[Session, Depends(get_db)],
) -> CartService:
    """Build CartService wired with the request DB session."""
    return CartService(
        product_repository=ProductRepository(db),
        media_repository=MediaRepository(db),
    )


def get_public_workshop_service(
    db: Annotated[Session, Depends(get_db)],
) -> PublicWorkshopService:
    """Build PublicWorkshopService wired with the request DB session."""
    return PublicWorkshopService(
        workshop_repository=WorkshopRepository(db),
        media_repository=MediaRepository(db),
    )


def get_retail_order_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> RetailOrderService:
    """Build RetailOrderService wired with request DB session, audit service, and clock."""
    clock: Callable[[], datetime] = request.app.state.clock
    return RetailOrderService(
        order_repository=RetailOrderRepository(db),
        workshop_repository=WorkshopRepository(db),
        batch_repository=BatchRepository(db),
        audit_service=build_audit_service(db, clock=clock),
        clock=clock,
    )


def get_search_suggest_service(
    db: Annotated[Session, Depends(get_db)],
) -> SearchSuggestService:
    """Build SearchSuggestService wired with the request DB session."""
    return SearchSuggestService(repository=SearchRepository(db))


def get_product_repository(
    db: Annotated[Session, Depends(get_db)],
) -> ProductRepository:
    """Build ProductRepository wired with the request DB session."""
    return ProductRepository(db)


def get_artisan_product_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ArtisanProductService:
    """Build ArtisanProductService wired with request DB session and audit service."""
    clock: Callable[[], datetime] = request.app.state.clock
    return ArtisanProductService(
        product_repository=ProductRepository(db),
        workshop_repository=WorkshopRepository(db),
        media_repository=MediaRepository(db),
        audit_service=build_audit_service(db, clock=clock),
        max_media_per_product=settings.media_max_files_per_request,
    )


def get_artisan_batch_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> ArtisanBatchService:
    """Build ArtisanBatchService wired with request DB session and audit service."""
    clock: Callable[[], datetime] = request.app.state.clock
    return ArtisanBatchService(
        batch_repository=BatchRepository(db),
        workshop_repository=WorkshopRepository(db),
        media_repository=MediaRepository(db),
        audit_service=build_audit_service(db, clock=clock),
    )


def get_batch_repository(
    db: Annotated[Session, Depends(get_db)],
) -> BatchRepository:
    """Build BatchRepository wired with the request DB session."""
    return BatchRepository(db)


def get_batch_qr_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> BatchQrService:
    """Build BatchQrService wired with runtime settings (PUBLIC_BASE_URL)."""
    return BatchQrService(settings=settings)


def get_public_batch_service(
    db: Annotated[Session, Depends(get_db)],
) -> PublicBatchService:
    """Build PublicBatchService wired with the request DB session."""
    return PublicBatchService(
        batch_repository=BatchRepository(db),
        media_repository=MediaRepository(db),
    )


def get_artisan_workshop_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ArtisanWorkshopService:
    """Build ArtisanWorkshopService wired with request DB session and audit service."""
    clock: Callable[[], datetime] = request.app.state.clock
    return ArtisanWorkshopService(
        workshop_repository=WorkshopRepository(db),
        media_repository=MediaRepository(db),
        audit_service=build_audit_service(db, clock=clock),
        max_media_per_group=settings.media_max_files_per_request,
    )


def get_auth_service(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthService:
    """Build AuthService wired with request DB session, hasher, audit service, and clock."""
    password_hasher: Argon2PasswordHasher = request.app.state.password_hasher
    clock: Callable[[], datetime] = request.app.state.clock
    return build_auth_service(
        db,
        password_hasher=password_hasher,
        settings=settings,
        clock=clock,
    )


def get_templates(request: Request) -> Jinja2Templates:
    """Return the application's configured Jinja2Templates instance."""
    templates: Jinja2Templates = request.app.state.templates
    return templates


def get_request_lang(request: Request) -> Lang:
    """Return the normalized active language for the current HTTP request."""
    raw_lang = getattr(request.state, "lang", DEFAULT_LANG)
    return normalize_lang(raw_lang if isinstance(raw_lang, str) else None)
