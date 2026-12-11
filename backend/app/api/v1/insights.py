"""FastAPI v1 Market Insights Endpoint (/api/v1/insights/*)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.db import DatabaseManager
from app.schemas.career_analytics import RoleCategoryChoice
from app.schemas.insights import (
    MarketInsightsResponse,
    RequirementClassificationFilter,
)
from app.schemas.skill_gaps import JobGapScope
from app.services import market_insights_service

router = APIRouter(prefix="/insights", tags=["Market Insights (P8 + P12)"])


@router.get("/market", response_model=MarketInsightsResponse)
def read_market_insights(
    request: Request,
    job_scope: JobGapScope = Query(default="all"),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    classification_filter: RequirementClassificationFilter = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> MarketInsightsResponse:
    db: DatabaseManager = request.app.state.db
    return market_insights_service.get_market_insights(
        db,
        job_scope=job_scope,
        role_category=role_category,
        source=source,
        classification_filter=classification_filter,
        date_from=date_from,
        date_to=date_to,
    )
