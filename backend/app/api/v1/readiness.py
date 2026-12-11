"""FastAPI v1 P12.02 Transparent Readiness, Competitiveness & Pipeline Health Router."""

from __future__ import annotations

from fastapi import APIRouter, Path, Query, Request

from app.db import DatabaseManager
from app.schemas.career_analytics import RoleCategoryChoice
from app.schemas.readiness import (
    PipelineHealthConfig,
    PipelineHealthConfigUpdateRequest,
    ReadinessOverviewResponse,
    ReadinessRecommendationItem,
    RecommendationStateUpdateRequest,
)
from app.services import readiness_service

router = APIRouter(prefix="/readiness", tags=["Readiness Indicators (P12.02)"])


@router.get("/overview", response_model=ReadinessOverviewResponse)
def read_readiness_overview(
    request: Request,
    job_ids: list[int] | None = Query(default=None),
    role_category: RoleCategoryChoice | None = Query(default=None),
) -> ReadinessOverviewResponse:
    db: DatabaseManager = request.app.state.db
    return readiness_service.get_readiness_overview(
        db,
        job_ids=job_ids,
        role_category=role_category,
        persist_snapshots=False,
    )


@router.post("/snapshots/capture", response_model=ReadinessOverviewResponse)
def capture_readiness_snapshots(
    request: Request,
    job_ids: list[int] | None = Query(default=None),
    role_category: RoleCategoryChoice | None = Query(default=None),
) -> ReadinessOverviewResponse:
    db: DatabaseManager = request.app.state.db
    return readiness_service.get_readiness_overview(
        db,
        job_ids=job_ids,
        role_category=role_category,
        persist_snapshots=True,
    )


@router.get("/pipeline-config", response_model=PipelineHealthConfig)
def get_pipeline_config(request: Request) -> PipelineHealthConfig:
    db: DatabaseManager = request.app.state.db
    return readiness_service.load_pipeline_health_config(db)


@router.patch("/pipeline-config", response_model=PipelineHealthConfig)
def patch_pipeline_config(
    request: Request, payload: PipelineHealthConfigUpdateRequest
) -> PipelineHealthConfig:
    db: DatabaseManager = request.app.state.db
    return readiness_service.save_pipeline_health_config(db, payload)


@router.patch("/recommendations/{recommendation_key}", response_model=ReadinessRecommendationItem)
def update_readiness_recommendation(
    request: Request,
    payload: RecommendationStateUpdateRequest,
    recommendation_key: str = Path(..., min_length=2, max_length=150),
    indicator_kind: str = Query(default="readiness"),
    title: str | None = Query(default=None),
) -> ReadinessRecommendationItem:
    db: DatabaseManager = request.app.state.db
    return readiness_service.update_recommendation_state(
        db,
        recommendation_key,
        payload,
        indicator_kind=indicator_kind,
        title=title,
    )
