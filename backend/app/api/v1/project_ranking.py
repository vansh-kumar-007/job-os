"""API endpoints for P5.04 Deterministic Project-to-Job Relevance Ranking."""

from __future__ import annotations

from fastapi import APIRouter, Body, Request

from app.schemas.project_ranking import JobProjectRankingReportResponse, ProjectRankingRequest
from app.services import project_ranking_service

router = APIRouter(prefix="/jobs", tags=["project-ranking"])


@router.post("/{job_id}/projects/rank", response_model=JobProjectRankingReportResponse)
def rank_projects_for_job_endpoint(
    job_id: int,
    request: Request,
    payload: ProjectRankingRequest | None = Body(default=None),
) -> JobProjectRankingReportResponse:
    """Rank analyzed GitHub projects for a specific job using verified static code evidence."""
    return project_ranking_service.rank_projects_for_job(
        request.app.state.db, job_id, payload=payload
    )


@router.get("/{job_id}/projects/ranking", response_model=JobProjectRankingReportResponse)
def get_job_project_ranking_endpoint(
    job_id: int, request: Request
) -> JobProjectRankingReportResponse:
    """Fetch the latest deterministic project relevance ranking report for a job."""
    return project_ranking_service.get_latest_project_ranking(request.app.state.db, job_id)
