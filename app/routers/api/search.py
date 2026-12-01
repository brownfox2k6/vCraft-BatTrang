"""Public JSON API endpoint for instant header search autocomplete."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.responses import ApiResponse
from app.i18n import Lang
from app.routers.dependencies import get_request_lang, get_search_suggest_service
from app.services.search_suggest_service import SearchSuggestionsPayload, SearchSuggestService

router = APIRouter(prefix="/api/search", tags=["search"])


@router.get("/suggest", response_model=ApiResponse[SearchSuggestionsPayload])
def suggest_search(
    service: Annotated[SearchSuggestService, Depends(get_search_suggest_service)],
    lang: Annotated[Lang, Depends(get_request_lang)],
    q: Annotated[str | None, Query()] = None,
) -> ApiResponse[SearchSuggestionsPayload]:
    """Return localized suggestions for public products (<=5) and verified workshops (<=3)."""
    return ApiResponse(data=service.suggest(q, lang=lang))
