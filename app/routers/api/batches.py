"""Public ProductionBatch QR code PNG endpoint (/api/batches/{batch_code}/qr)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from app.core.responses import ApiError, ApiResponse
from app.i18n import Lang
from app.i18n.catalog import translate
from app.repositories.batch_repository import BatchRepository
from app.routers.dependencies import (
    get_batch_qr_service,
    get_batch_repository,
    get_public_batch_service,
    get_request_lang,
)
from app.services.batch_qr_service import BatchQrService
from app.services.public_batch_service import BatchLookup, PublicBatchService

router = APIRouter(prefix="/api/batches", tags=["batches-qr"])


def _batch_not_found_response(lang: Lang) -> JSONResponse:
    body = ApiResponse[None](
        error=ApiError(
            code="BATCH_NOT_FOUND",
            message=translate("artisan_batches.errors.batch_not_found", lang),
        )
    )
    return JSONResponse(status_code=404, content=body.model_dump(mode="json"))


@router.get("/lookup", response_model_exclude_none=True)
def lookup_batch(
    service: Annotated[PublicBatchService, Depends(get_public_batch_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    response: Response,
    code: str = "",
) -> ApiResponse[BatchLookup]:
    response.headers["Vary"] = "Cookie"
    return ApiResponse(data=service.lookup(code, lang=lang))


@router.get("/{batch_code}/qr")
def get_batch_qr_png(
    batch_code: str,
    batches: Annotated[BatchRepository, Depends(get_batch_repository)],
    qr_service: Annotated[BatchQrService, Depends(get_batch_qr_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    download: Annotated[int, Query(ge=0, le=1)] = 0,
) -> Response:
    """Return a high-contrast PNG QR image encoding `{PUBLIC_BASE_URL}/lo-gom/{batch_code}`."""
    normalized_code = batch_code.strip()
    batch = (
        batches.get_by_batch_code(normalized_code)
        if qr_service.is_safe_batch_code(normalized_code)
        else None
    )
    if batch is None or not qr_service.is_safe_batch_code(batch.batch_code):
        return _batch_not_found_response(lang)

    png_bytes = qr_service.render_qr_png(batch.batch_code)
    headers: dict[str, str] = {}
    if download == 1:
        filename = qr_service.download_filename(batch.batch_code)
        headers["Content-Disposition"] = f'attachment; filename="{filename}"'
    else:
        headers["Cache-Control"] = "public, max-age=3600"

    return Response(content=png_bytes, media_type="image/png", headers=headers)
