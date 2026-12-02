"""API endpoints for P5.03 Static Project Analysis, README Reality Checks & Skill Confirmation."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.project_analysis import (
    ProjectAnalysisReportResponse,
    ProjectContributionResponse,
    ProjectContributionUpsert,
    ProjectSkillConfirmRequest,
    ProjectSkillSuggestionResponse,
)
from app.services import project_analysis_service

router = APIRouter(prefix="/github/repositories", tags=["project-analysis"])


@router.post("/{repo_id}/analyze", response_model=ProjectAnalysisReportResponse)
def analyze_repository_endpoint(
    repo_id: int, request: Request
) -> ProjectAnalysisReportResponse:
    """Statically analyze source AST, manifests, tests, commits & README claims (zero execution)."""
    return project_analysis_service.analyze_repository(
        request.app.state.db, request.app.state.vault, repo_id
    )


@router.get("/{repo_id}/analysis", response_model=ProjectAnalysisReportResponse)
def get_repository_analysis_endpoint(
    repo_id: int,
    request: Request,
    snapshot_id: int | None = Query(default=None, ge=1),
) -> ProjectAnalysisReportResponse:
    """Return latest or historical static analysis snapshot, evidence, claims & skill suggestions."""
    return project_analysis_service.get_project_analysis_report(
        request.app.state.db, repo_id, snapshot_id=snapshot_id
    )


@router.post(
    "/{repo_id}/skills/{link_id}/confirm",
    response_model=ProjectSkillSuggestionResponse,
)
def confirm_project_skill_endpoint(
    repo_id: int,
    link_id: int,
    payload: ProjectSkillConfirmRequest,
    request: Request,
) -> ProjectSkillSuggestionResponse:
    """Explicitly approve or revoke linking a statically verified project skill to Skills Matrix."""
    return project_analysis_service.confirm_project_skill_link(
        request.app.state.db, repo_id, link_id, payload
    )


@router.put("/{repo_id}/contribution", response_model=ProjectContributionResponse)
def upsert_project_contribution_endpoint(
    repo_id: int,
    payload: ProjectContributionUpsert,
    request: Request,
) -> ProjectContributionResponse:
    """Record user-confirmed personal ownership, role, responsibilities & completion status."""
    return project_analysis_service.upsert_project_contribution(
        request.app.state.db, repo_id, payload
    )
