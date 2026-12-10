"""API endpoints for Phase 8: Cross-Job Skill Gap Analysis, Shared Learning Tracks, Assessments & Study Planner."""

from __future__ import annotations

from fastapi import APIRouter, Body, Query, Request

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.learning_tracks import (
    GenerateStarterTrackRequest,
    LearningTrackDetailResponse,
    LearningTrackUpdateRequest,
    TrackFreeResourceAttachRequest,
    TrackJobLinkCreateRequest,
    TrackModuleCreateRequest,
    TrackModulesReorderRequest,
    TrackModuleUpdateRequest,
    TrackStatus,
)
from app.schemas.skill_gaps import (
    JobGapScope,
    SkillAliasMappingResponse,
    SkillAliasReviewRequest,
    SkillGapAggregateRequest,
    SkillGapItemResponse,
    SkillGapRunResponse,
)
from app.services import learning_tracks_service, skill_gap_service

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


# --- P8.02 Shared Learning Tracks Engine ---


@router.post("/learning/tracks/starter", response_model=LearningTrackDetailResponse, status_code=201)
def create_or_get_shared_track_endpoint(
    payload: GenerateStarterTrackRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Create or reuse one deduplicated canonical skill learning track via AgentOrchestrator."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="learning_tracks.generate_starter_track",
            payload=payload.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return LearningTrackDetailResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Shared learning track generation failed ({run_detail.status})."
    )


@router.get("/learning/tracks", response_model=list[LearningTrackDetailResponse])
def list_shared_tracks_endpoint(
    request: Request,
    status: TrackStatus | None = Query(default=None),
    job_id: int | None = Query(default=None, ge=1),
) -> list[LearningTrackDetailResponse]:
    """List shared learning tracks filtered optionally by lifecycle status or linked job ID."""
    return learning_tracks_service.list_shared_tracks(
        request.app.state.db, status_filter=status, job_id=job_id
    )


@router.get("/learning/tracks/{track_id}", response_model=LearningTrackDetailResponse)
def get_shared_track_detail_endpoint(
    track_id: int, request: Request
) -> LearningTrackDetailResponse:
    """Retrieve one shared learning track including modules, free resources, linked jobs, and audit logs."""
    return learning_tracks_service.get_shared_track_detail(request.app.state.db, track_id)


@router.patch("/learning/tracks/{track_id}", response_model=LearningTrackDetailResponse)
def update_shared_track_endpoint(
    track_id: int,
    payload: LearningTrackUpdateRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Update track metadata or transition track lifecycle status (start/pause/complete/archive)."""
    return learning_tracks_service.update_shared_track(request.app.state.db, track_id, payload)


@router.post("/learning/tracks/{track_id}/modules", response_model=LearningTrackDetailResponse, status_code=201)
def add_track_module_endpoint(
    track_id: int,
    payload: TrackModuleCreateRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Add an authored module with cycle-checked prerequisite ordering to an existing shared track."""
    return learning_tracks_service.add_track_module(request.app.state.db, track_id, payload)


@router.patch(
    "/learning/tracks/{track_id}/modules/{module_id}",
    response_model=LearningTrackDetailResponse,
)
def update_track_module_endpoint(
    track_id: int,
    module_id: int,
    payload: TrackModuleUpdateRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Update module completion, notes, or prerequisite without auto-promoting Skills Matrix levels."""
    return learning_tracks_service.update_track_module(
        request.app.state.db, track_id, module_id, payload
    )


@router.post("/learning/tracks/{track_id}/modules/reorder", response_model=LearningTrackDetailResponse)
def reorder_track_modules_endpoint(
    track_id: int,
    payload: TrackModulesReorderRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Persist ordered module positions within a shared learning track."""
    return learning_tracks_service.reorder_track_modules(request.app.state.db, track_id, payload)


@router.post("/learning/tracks/{track_id}/jobs", response_model=LearningTrackDetailResponse, status_code=201)
def link_job_to_track_endpoint(
    track_id: int,
    payload: TrackJobLinkCreateRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Link an additional job opportunity to an existing shared learning track."""
    return learning_tracks_service.link_job_to_track(request.app.state.db, track_id, payload)


@router.delete("/learning/tracks/{track_id}/jobs/{job_id}", response_model=LearningTrackDetailResponse)
def unlink_job_from_track_endpoint(
    track_id: int,
    job_id: int,
    request: Request,
) -> LearningTrackDetailResponse:
    """Unlink a job from the shared track while preserving all module & resource study progress."""
    return learning_tracks_service.unlink_job_from_track(request.app.state.db, track_id, job_id)


@router.post("/learning/tracks/{track_id}/resources", response_model=LearningTrackDetailResponse, status_code=201)
def attach_free_resource_to_track_endpoint(
    track_id: int,
    payload: TrackFreeResourceAttachRequest,
    request: Request,
) -> LearningTrackDetailResponse:
    """Attach an existing or new strictly zero-cost verified free resource to a track/module."""
    return learning_tracks_service.attach_free_resource_to_track(
        request.app.state.db, track_id, payload
    )
