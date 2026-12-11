"""FastAPI v1 Analytics, Funnel, Weekly Activity, and Eligible Queue Router (P3.01)."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.core.config import Settings
from app.db import DatabaseManager
from app.schemas.analytics import (
    AnalyticsKPIResponse,
    AnalyticsOverviewResponse,
    ApplicationFunnelResponse,
    EligibleQueueResponse,
    RecentApplicationActivityItem,
    WeeklyActivityResponse,
)
from app.schemas.followups import DashboardActionQueueResponse
from app.schemas.insights import DashboardOnboardingChecklistResponse
from app.services import market_insights_service
from app.services.analytics_service import (
    get_analytics_overview,
    get_eligible_job_queue,
    get_funnel,
    get_kpis,
    get_recent_application_activity,
    get_weekly_activity,
)
from app.services.followups_service import get_dashboard_action_queue

router = APIRouter(prefix="/analytics", tags=["Analytics & Command Center"])


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def read_analytics_overview(
    request: Request,
    tz: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    weeks: int = Query(default=8, ge=1, le=52),
) -> AnalyticsOverviewResponse:
    db: DatabaseManager = request.app.state.db
    return get_analytics_overview(
        db, tz=tz, date_from=date_from, date_to=date_to, weeks=weeks
    )


@router.get("/kpis", response_model=AnalyticsKPIResponse)
def read_analytics_kpis(
    request: Request,
    tz: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> AnalyticsKPIResponse:
    db: DatabaseManager = request.app.state.db
    return get_kpis(db, tz=tz, date_from=date_from, date_to=date_to)


@router.get("/funnel", response_model=ApplicationFunnelResponse)
def read_analytics_funnel(
    request: Request,
    tz: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> ApplicationFunnelResponse:
    db: DatabaseManager = request.app.state.db
    return get_funnel(db, tz=tz, date_from=date_from, date_to=date_to)


@router.get("/activity", response_model=WeeklyActivityResponse)
def read_analytics_activity(
    request: Request,
    weeks: int = Query(default=8, ge=1, le=52),
    tz: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
) -> WeeklyActivityResponse:
    db: DatabaseManager = request.app.state.db
    return get_weekly_activity(
        db, weeks=weeks, tz=tz, date_from=date_from, date_to=date_to
    )


@router.get("/eligible-queue", response_model=EligibleQueueResponse)
def read_eligible_queue(
    request: Request,
    eligibility_filter: str = Query(default="eligible"),
    fit_tier: str | None = Query(default=None),
    closing_soon: bool = Query(default=False),
    sort_by: str = Query(default="priority"),
    sort_order: str = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    tz: str | None = Query(default=None),
) -> EligibleQueueResponse:
    db: DatabaseManager = request.app.state.db
    return get_eligible_job_queue(
        db,
        eligibility_filter=eligibility_filter,
        fit_tier=fit_tier,
        closing_soon=closing_soon,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
        tz=tz,
    )


@router.get("/follow-ups", response_model=DashboardActionQueueResponse)
def read_analytics_followups(request: Request) -> DashboardActionQueueResponse:
    db: DatabaseManager = request.app.state.db
    return get_dashboard_action_queue(db)


@router.get("/recent-activity", response_model=list[RecentApplicationActivityItem])
def read_recent_application_activity(
    request: Request,
    limit: int = Query(default=12, ge=1, le=50),
) -> list[RecentApplicationActivityItem]:
    db: DatabaseManager = request.app.state.db
    return get_recent_application_activity(db, limit=limit)


@router.get("/onboarding", response_model=DashboardOnboardingChecklistResponse)
def read_dashboard_onboarding(request: Request) -> DashboardOnboardingChecklistResponse:
    db: DatabaseManager = request.app.state.db
    settings: Settings = request.app.state.settings
    return market_insights_service.get_dashboard_onboarding_checklist(db, settings)
