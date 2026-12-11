"""FastAPI v1 P12.01 Conversion, Role/Source/Resume-Version & Response-Time Analytics Router."""

from __future__ import annotations

from fastapi import APIRouter, Path, Query, Request

from app.db import DatabaseManager
from app.schemas.career_analytics import (
    CareerAnalyticsDashboardResponse,
    CareerConversionFunnelResponse,
    JobRoleClassificationItem,
    JobSourceAnalyticsResponse,
    PeriodPresetChoice,
    ResponseTimeAnalyticsResponse,
    ResumeVersionAnalyticsResponse,
    RoleCategoryAnalyticsResponse,
    RoleCategoryChoice,
    RoleClassificationUpdateRequest,
)
from app.services import career_analytics_service

router = APIRouter(prefix="/analytics/career", tags=["Career Analytics (P12.01)"])


@router.get("/dashboard", response_model=CareerAnalyticsDashboardResponse)
def read_career_analytics_dashboard(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> CareerAnalyticsDashboardResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_career_analytics_dashboard(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )


@router.get("/conversion-funnel", response_model=CareerConversionFunnelResponse)
def read_career_conversion_funnel(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> CareerConversionFunnelResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_career_conversion_funnel(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )


@router.get("/role-categories", response_model=RoleCategoryAnalyticsResponse)
def read_role_category_analytics(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> RoleCategoryAnalyticsResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_role_category_analytics(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )


@router.put("/role-categories/{job_id}", response_model=JobRoleClassificationItem)
def override_job_role_classification(
    request: Request,
    payload: RoleClassificationUpdateRequest,
    job_id: int = Path(..., ge=1),
) -> JobRoleClassificationItem:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.update_job_role_classification(db, job_id, payload)


@router.get("/sources", response_model=JobSourceAnalyticsResponse)
def read_job_source_analytics(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> JobSourceAnalyticsResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_job_source_analytics(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )


@router.get("/resume-versions", response_model=ResumeVersionAnalyticsResponse)
def read_resume_version_analytics(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> ResumeVersionAnalyticsResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_resume_version_analytics(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )


@router.get("/response-times", response_model=ResponseTimeAnalyticsResponse)
def read_response_time_analytics(
    request: Request,
    period_preset: PeriodPresetChoice = Query(default="all"),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    company_id: int | None = Query(default=None, ge=1),
    role_category: RoleCategoryChoice | None = Query(default=None),
    source: str | None = Query(default=None),
    application_status: str | None = Query(default=None),
    resume_version_id: int | None = Query(default=None, ge=1),
) -> ResponseTimeAnalyticsResponse:
    db: DatabaseManager = request.app.state.db
    return career_analytics_service.get_response_time_analytics(
        db,
        period_preset=period_preset,
        date_from=date_from,
        date_to=date_to,
        tz=tz,
        company_id=company_id,
        role_category=role_category,
        source=source,
        application_status=application_status,
        resume_version_id=resume_version_id,
    )
