"""API endpoints for Phase 8: Cross-Job Skill Gap Analysis, Shared Learning Tracks, Assessments & Study Planner."""

from __future__ import annotations

from fastapi import APIRouter, Body, Query, Request

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.skill_gaps import (
    JobGapScope,
    SkillAliasMappingResponse,
    SkillAliasReviewRequest,
    SkillGapAggregateRequest,
    SkillGapItemResponse,
    SkillGapRunResponse,
)
from app.services import skill_gap_service

router = APIRouter(tags=["learning"])


# --- P8.01 Cross-Job Recurring Skill Gap Aggregator ---


@router.post("/skills/gaps/aggregate", response_model=SkillGapRunResponse, status_code=201)
def aggregate_skill_gaps_endpoint(
    request: Request,
    payload: SkillGapAggregateRequest | None = Body(default=None),
) -> SkillGapRunResponse:
    """Run deterministic cross-job skill gap aggregation & save traceable snapshot via AgentOrchestrator."""
    req = payload or SkillGapAggregateRequest()
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="skills.aggregate_cross_job_gaps",
            payload=req.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return SkillGapRunResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Cross-job skill gap aggregation failed ({run_detail.status})."
    )


@router.get("/skills/gaps/latest", response_model=SkillGapRunResponse | None)
def get_latest_skill_gaps_endpoint(
    request: Request,
    job_scope: JobGapScope | None = Query(default=None),
) -> SkillGapRunResponse | None:
    """Return latest persisted cross-job skill gap run along with live staleness detection."""
    return skill_gap_service.get_latest_skill_gap_run(
        request.app.state.db, job_scope=job_scope
    )


@router.get("/skills/gaps/aliases", response_model=list[SkillAliasMappingResponse])
def list_skill_aliases_endpoint(
    request: Request,
    review_status: str | None = Query(default=None),
) -> list[SkillAliasMappingResponse]:
    """List canonical skill normalization aliases and ambiguous terms awaiting review."""
    return skill_gap_service.list_skill_aliases(
        request.app.state.db, review_status=review_status
    )


@router.post("/skills/gaps/aliases/review", response_model=SkillAliasMappingResponse)
def review_skill_alias_endpoint(
    payload: SkillAliasReviewRequest, request: Request
) -> SkillAliasMappingResponse:
    """Confirm, re-map, or reject a skill alias mapping so future aggregations respect user preference."""
    return skill_gap_service.review_skill_alias(request.app.state.db, payload)


@router.get("/skills/gaps/{gap_item_id}", response_model=SkillGapItemResponse)
def get_skill_gap_detail_endpoint(
    gap_item_id: int, request: Request
) -> SkillGapItemResponse:
    """Return contributing jobs, requirements, aliases, evidence refs & priority factor breakdown for one skill."""
    return skill_gap_service.get_skill_gap_item_detail(request.app.state.db, gap_item_id)
