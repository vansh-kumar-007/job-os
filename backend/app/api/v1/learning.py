"""API endpoints for Phase 8: Cross-Job Skill Gap Analysis, Shared Learning Tracks, Assessments & Study Planner."""

from __future__ import annotations

from fastapi import APIRouter, Body, Query, Request

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.assessments_planner import (
    AssessmentAttemptResponse,
    AssessmentAttemptSubmitRequest,
    AssessmentCreateRequest,
    AssessmentDetailResponse,
    AssessmentQuestionCreateRequest,
    AssessmentQuestionUpdateRequest,
    ConfirmProficiencyRequest,
    LearningProgressSummaryResponse,
    OllamaDraftQuestionsRequest,
    StudyPlanGenerateRequest,
    StudyPlanGenerationSummary,
    StudyPlanReplanRequest,
    StudyPlanSessionResponse,
    StudyPlanSessionUpdateRequest,
    StudyPlannerPreferencesResponse,
    StudyPlannerPreferencesUpdate,
)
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
from app.services import (
    assessments_service,
    learning_tracks_service,
    skill_gap_service,
    study_planner_service,
)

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


# --- P8.03 Skill Assessments / Quizzes ---


@router.post("/learning/assessments", response_model=AssessmentDetailResponse, status_code=201)
def create_assessment_endpoint(
    payload: AssessmentCreateRequest, request: Request
) -> AssessmentDetailResponse:
    """Create or bootstrap a curated offline deterministic skill assessment."""
    return assessments_service.create_or_bootstrap_assessment(request.app.state.db, payload)


@router.get("/learning/assessments", response_model=list[AssessmentDetailResponse])
def list_assessments_endpoint(
    request: Request,
    track_id: int | None = Query(default=None, ge=1),
    canonical_key: str | None = Query(default=None),
) -> list[AssessmentDetailResponse]:
    """List saved skill assessments filtered optionally by shared track or canonical skill key."""
    return assessments_service.list_assessments(
        request.app.state.db, track_id=track_id, canonical_key=canonical_key
    )


# Note: static /attempts paths MUST precede /{assessment_id} to avoid integer path conflict!
@router.get("/learning/assessments/attempts", response_model=list[AssessmentAttemptResponse])
def list_assessment_attempts_endpoint(
    request: Request,
    assessment_id: int | None = Query(default=None, ge=1),
    canonical_key: str | None = Query(default=None),
) -> list[AssessmentAttemptResponse]:
    """List historical assessment attempts with frozen question snapshots & weak-topic records."""
    return assessments_service.list_attempts(
        request.app.state.db, assessment_id=assessment_id, canonical_key=canonical_key
    )


@router.get("/learning/assessments/attempts/{attempt_id}", response_model=AssessmentAttemptResponse)
def get_assessment_attempt_detail_endpoint(
    attempt_id: int, request: Request
) -> AssessmentAttemptResponse:
    """Retrieve one graded assessment attempt including frozen versioned questions & rationale."""
    return assessments_service.get_attempt_detail(request.app.state.db, attempt_id)


@router.post(
    "/learning/assessments/attempts/{attempt_id}/confirm-proficiency",
    response_model=AssessmentAttemptResponse,
)
def confirm_proficiency_endpoint(
    attempt_id: int,
    payload: ConfirmProficiencyRequest,
    request: Request,
) -> AssessmentAttemptResponse:
    """Explicitly confirm a Skills Matrix L0-L5 update backed by this assessment attempt."""
    return assessments_service.confirm_proficiency_from_attempt(
        request.app.state.db, attempt_id, payload
    )


@router.get("/learning/assessments/{assessment_id}", response_model=AssessmentDetailResponse)
def get_assessment_detail_endpoint(
    assessment_id: int, request: Request
) -> AssessmentDetailResponse:
    """Fetch a single skill assessment and all objective / self-evaluation questions."""
    return assessments_service.get_assessment_detail(request.app.state.db, assessment_id)


@router.post(
    "/learning/assessments/{assessment_id}/questions",
    response_model=AssessmentDetailResponse,
    status_code=201,
)
def add_assessment_question_endpoint(
    assessment_id: int,
    payload: AssessmentQuestionCreateRequest,
    request: Request,
) -> AssessmentDetailResponse:
    """Add an authored MCQ, multi-select, true/false, or self-eval rubric question."""
    return assessments_service.add_question(request.app.state.db, assessment_id, payload)


@router.patch(
    "/learning/assessments/{assessment_id}/questions/{question_id}",
    response_model=AssessmentDetailResponse,
)
def update_assessment_question_endpoint(
    assessment_id: int,
    question_id: int,
    payload: AssessmentQuestionUpdateRequest,
    request: Request,
) -> AssessmentDetailResponse:
    """Edit a question or mark an AI draft as user-reviewed (increments version_tag on content change)."""
    return assessments_service.update_question(
        request.app.state.db, assessment_id, question_id, payload
    )


@router.post(
    "/learning/assessments/{assessment_id}/draft-ollama",
    response_model=AssessmentDetailResponse,
)
def draft_questions_ollama_endpoint(
    assessment_id: int,
    payload: OllamaDraftQuestionsRequest,
    request: Request,
) -> AssessmentDetailResponse:
    """Optionally draft unreviewed practice questions via local Ollama through AgentOrchestrator."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="assessments.draft_questions_ollama",
            payload={"assessment_id": assessment_id, **payload.model_dump()},
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return AssessmentDetailResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Local Ollama question drafting unavailable ({run_detail.status})."
    )


@router.post(
    "/learning/assessments/{assessment_id}/attempts",
    response_model=AssessmentAttemptResponse,
    status_code=201,
)
def submit_assessment_attempt_endpoint(
    assessment_id: int,
    payload: AssessmentAttemptSubmitRequest,
    request: Request,
) -> AssessmentAttemptResponse:
    """Submit assessment answers via AgentOrchestrator; computes objective score without auto-promotion."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="assessments.evaluate_attempt",
            payload={"assessment_id": assessment_id, **payload.model_dump()},
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return AssessmentAttemptResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Assessment grading failed ({run_detail.status})."
    )


# --- P8.03 Adaptive Daily/Weekly Study Planner & Honest Progress Analytics ---


@router.get("/learning/planner/preferences", response_model=StudyPlannerPreferencesResponse)
def get_planner_preferences_endpoint(request: Request) -> StudyPlannerPreferencesResponse:
    """Retrieve time-budget caps, timezone, preferred weekdays & unavailable study dates."""
    return study_planner_service.get_planner_preferences(request.app.state.db)


@router.put("/learning/planner/preferences", response_model=StudyPlannerPreferencesResponse)
def update_planner_preferences_endpoint(
    payload: StudyPlannerPreferencesUpdate, request: Request
) -> StudyPlannerPreferencesResponse:
    """Persist daily/weekly study minute caps, timezone, preferred days, and unavailable dates."""
    return study_planner_service.update_planner_preferences(request.app.state.db, payload)


@router.post("/learning/planner/generate", response_model=StudyPlanGenerationSummary, status_code=201)
def generate_study_plan_endpoint(
    request: Request,
    payload: StudyPlanGenerateRequest | None = Body(default=None),
) -> StudyPlanGenerationSummary:
    """Generate a deterministic, time-budgeted daily/weekly study schedule via AgentOrchestrator."""
    req = payload or StudyPlanGenerateRequest()
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="study_planner.generate_plan",
            payload=req.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return StudyPlanGenerationSummary(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Study plan generation failed ({run_detail.status})."
    )


@router.post("/learning/planner/replan", response_model=StudyPlanGenerationSummary)
def replan_study_schedule_endpoint(
    request: Request,
    payload: StudyPlanReplanRequest | None = Body(default=None),
) -> StudyPlanGenerationSummary:
    """Preview (apply=false) or apply (apply=true) adaptive study replan preserving history & manual edits."""
    req = payload or StudyPlanReplanRequest()
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="study_planner.rebalance_plan",
            payload=req.model_dump(),
            execution_mode="sync",
        )
    )
    if (
        run_detail.status == "succeeded"
        and run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return StudyPlanGenerationSummary(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Adaptive study replan failed ({run_detail.status})."
    )


@router.get("/learning/planner/sessions", response_model=list[StudyPlanSessionResponse])
def list_study_sessions_endpoint(
    request: Request,
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    track_id: int | None = Query(default=None, ge=1),
) -> list[StudyPlanSessionResponse]:
    """List scheduled study sessions filtered by local date window and optional track ID."""
    return study_planner_service.list_study_sessions(
        request.app.state.db, start_date=start_date, end_date=end_date, track_id=track_id
    )


@router.patch("/learning/planner/sessions/{session_id}", response_model=StudyPlanSessionResponse)
def update_study_session_endpoint(
    session_id: int,
    payload: StudyPlanSessionUpdateRequest,
    request: Request,
) -> StudyPlanSessionResponse:
    """Complete, skip, or manually reschedule a study session (manual edits are protected from replan)."""
    return study_planner_service.update_study_session(request.app.state.db, session_id, payload)


@router.get("/learning/progress", response_model=LearningProgressSummaryResponse)
def get_learning_progress_endpoint(request: Request) -> LearningProgressSummaryResponse:
    """Return multi-signal honest learning progress distinguishing modules, study time, quizzes & Skills Matrix."""
    return study_planner_service.get_learning_progress_summary(request.app.state.db)
