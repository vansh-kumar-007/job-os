"""FastAPI route for P3.03 Cross-Entity Global Search."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.core.exceptions import BadRequestError
from app.db import DatabaseManager
from app.schemas.search import GlobalSearchResponse, SearchEntityType
from app.services.search_service import global_search

router = APIRouter(prefix="/search", tags=["Global Search"])


@router.get("", response_model=GlobalSearchResponse)
def run_global_search(
    request: Request,
    q: str = Query(default=""),
    types: str | None = Query(
        default=None,
        description="Optional comma-separated entity types: jobs,companies,applications,skills,follow_ups,contacts",
    ),
    limit_per_group: int = Query(default=6, ge=1, le=25),
) -> GlobalSearchResponse:
    db: DatabaseManager = request.app.state.db
    parsed_types: list[SearchEntityType] | None = None
    if types and types.strip():
        raw = [part.strip() for part in types.split(",") if part.strip()]
        valid = {"jobs", "companies", "applications", "skills", "follow_ups", "contacts"}
        for item in raw:
            if item not in valid:
                raise BadRequestError(
                    f"Unsupported entity type '{item}'. Allowed: {sorted(valid)}."
                )
        parsed_types = raw  # type: ignore[assignment]
    return global_search(
        db,
        query=q,
        entity_types=parsed_types,
        limit_per_group=limit_per_group,
    )
