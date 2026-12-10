"""API endpoints for Phase 9 P9.01 Evidence-Backed Project Deep-Dive Builder."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request, Response

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.project_deep_dives import (
    DeepDiveClaimReviewRequest,
    DeepDiveQuestionUpdateRequest,
    PortfolioProjectOverviewResponse,
    ProjectDeepDiveApproveRequest,
    ProjectDeepDiveDetailResponse,
    ProjectDeepDiveGenerateRequest,
    ProjectDeepDiveRegeneratePreviewResponse,
    ProjectDeepDiveSectionsUpdateRequest,
)
from app.services import project_deep_dive_service

router = APIRouter(prefix="/interviews", tags=["interviews"])


@router.get("/projects", response_model=list[PortfolioProjectOverviewResponse])
def list_portfolio_projects_endpoint(
    request: Request,
) -> list[PortfolioProjectOverviewResponse]:
    """List portfolio GitHub projects with clone status, snapshot confidence, contribution status & deep-dive state."""
    return project_deep_dive_service.list_portfolio_projects_for_deep_dive(request.app.state.db)


@router.get("/deep-dives", response_model=list[ProjectDeepDiveDetailResponse])
def list_project_deep_dives_endpoint(
    request: Request,
    repository_id: int | None = Query(default=None, ge=1),
) -> list[ProjectDeepDiveDetailResponse]:
    """List generated and user-edited project deep-dives filtered optionally by repository_id."""
    return project_deep_dive_service.list_deep_dives(
        request.app.state.db, repository_id=repository_id
    )


@router.post(
    "/deep-dives/preview-regenerate",
    response_model=ProjectDeepDiveRegeneratePreviewResponse,
)
def preview_regenerate_deep_dive_endpoint(
    payload: ProjectDeepDiveGenerateRequest,
    request: Request,
) -> ProjectDeepDiveRegeneratePreviewResponse:
    """Preview regeneration diffs & preserved user edits before superseding an approved deep-dive."""
    return project_deep_dive_service.preview_regenerate_deep_dive(request.app.state.db, payload)


@router.post("/deep-dives", response_model=ProjectDeepDiveDetailResponse, status_code=201)
def generate_project_deep_dive_endpoint(
    payload: ProjectDeepDiveGenerateRequest,
    request: Request,
) -> ProjectDeepDiveDetailResponse:
    """Generate an evidence-backed project deep-dive cleanly via AgentOrchestrator."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="project_deep_dive.generate",
            payload=payload.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return ProjectDeepDiveDetailResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Project deep-dive generation failed ({run_detail.status})."
    )


@router.get("/deep-dives/{deep_dive_id}", response_model=ProjectDeepDiveDetailResponse)
def get_project_deep_dive_detail_endpoint(
    deep_dive_id: int, request: Request
) -> ProjectDeepDiveDetailResponse:
    """Retrieve one deep-dive including live staleness, claim provenance, trade-offs & audit log."""
    return project_deep_dive_service.get_deep_dive_detail(request.app.state.db, deep_dive_id)


@router.patch("/deep-dives/{deep_dive_id}/sections", response_model=ProjectDeepDiveDetailResponse)
def update_deep_dive_sections_endpoint(
    deep_dive_id: int,
    payload: ProjectDeepDiveSectionsUpdateRequest,
    request: Request,
) -> ProjectDeepDiveDetailResponse:
    """Edit individual deep-dive sections while preserving generated baseline untouched."""
    return project_deep_dive_service.update_deep_dive_sections(
        request.app.state.db, deep_dive_id, payload
    )


@router.patch(
    "/deep-dives/{deep_dive_id}/claims/{claim_id}",
    response_model=ProjectDeepDiveDetailResponse,
)
def review_deep_dive_claim_endpoint(
    deep_dive_id: int,
    claim_id: int,
    payload: DeepDiveClaimReviewRequest,
    request: Request,
) -> ProjectDeepDiveDetailResponse:
    """Confirm or reject an inferred/uncertain claim with optional user evidence note."""
    return project_deep_dive_service.review_deep_dive_claim(
        request.app.state.db, deep_dive_id, claim_id, payload
    )


@router.patch(
    "/deep-dives/{deep_dive_id}/questions/{question_id}",
    response_model=ProjectDeepDiveDetailResponse,
)
def update_deep_dive_question_endpoint(
    deep_dive_id: int,
    question_id: int,
    payload: DeepDiveQuestionUpdateRequest,
    request: Request,
) -> ProjectDeepDiveDetailResponse:
    """Edit an interview Q&A answer or supply confirmation details for a missing-info item."""
    return project_deep_dive_service.update_deep_dive_question(
        request.app.state.db, deep_dive_id, question_id, payload
    )


@router.post("/deep-dives/{deep_dive_id}/approve", response_model=ProjectDeepDiveDetailResponse)
def approve_project_deep_dive_endpoint(
    deep_dive_id: int,
    payload: ProjectDeepDiveApproveRequest,
    request: Request,
) -> ProjectDeepDiveDetailResponse:
    """Approve a reviewed project deep-dive version and record immutable approval audit log."""
    return project_deep_dive_service.approve_deep_dive(request.app.state.db, deep_dive_id, payload)


@router.get("/deep-dives/{deep_dive_id}/export/{fmt}")
def export_project_deep_dive_endpoint(
    deep_dive_id: int,
    fmt: Literal["md", "txt"],
    request: Request,
) -> Response:
    """Export project deep-dive in Markdown or Plain Text with verified evidence provenance."""
    filename, media_type, body = project_deep_dive_service.export_deep_dive_document(
        request.app.state.db, deep_dive_id, fmt
    )
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
