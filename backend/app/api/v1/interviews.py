"""API endpoints for Phase 9 Interview Center (P9.01 Deep-Dives, P9.02 Mock Interviewer & P9.03 Rubrics/Weak Topics)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request, Response

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunApprovalRequest, AgentRunCreateRequest
from app.schemas.mock_interviews import (
    DifficultyLevel,
    IdealAnswerRevealResponse,
    MockInterviewEvaluateActionResponse,
    MockInterviewEvaluateRequest,
    MockInterviewEvaluationResponse,
    MockInterviewIdealFeedbackRequest,
    MockInterviewReviseAnswerRequest,
    MockInterviewSelfReviewRequest,
    MockInterviewSessionDetailResponse,
    MockInterviewSessionSummaryResponse,
    MockInterviewStartRequest,
    MockInterviewSubmitAnswerRequest,
    QuestionBankCreateRequest,
    QuestionBankItemResponse,
    QuestionBankUpdateRequest,
    QuestionCategory,
    WeakTopicAddToLearningRequest,
    WeakTopicClassification,
    WeakTopicItemResponse,
    WeakTopicLearningIntegrationResponse,
    WeakTopicStatusUpdateRequest,
)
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
from app.services import (
    interview_evaluation_service,
    mock_interview_service,
    project_deep_dive_service,
)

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


# ---------------- P9.02: Curated Question Bank & 1-Question-at-a-Time Mock Interviewer ----------------


@router.get("/questions", response_model=list[QuestionBankItemResponse])
def list_question_bank_endpoint(
    request: Request,
    category: QuestionCategory | None = Query(default=None),
    difficulty: DifficultyLevel | None = Query(default=None),
    active_only: bool = Query(default=True),
    search: str | None = Query(default=None),
) -> list[QuestionBankItemResponse]:
    """List reusable interview questions (reference answers remain hidden before submission)."""
    return mock_interview_service.list_question_bank(
        request.app.state.db,
        category=category,
        difficulty=difficulty,
        active_only=active_only,
        search=search,
    )


@router.post("/questions", response_model=QuestionBankItemResponse, status_code=201)
def create_bank_question_endpoint(
    payload: QuestionBankCreateRequest,
    request: Request,
) -> QuestionBankItemResponse:
    """Add a custom versioned interview question to the bank."""
    return mock_interview_service.create_bank_question(request.app.state.db, payload)


@router.patch("/questions/{question_id}", response_model=QuestionBankItemResponse)
def update_bank_question_endpoint(
    question_id: int,
    payload: QuestionBankUpdateRequest,
    request: Request,
) -> QuestionBankItemResponse:
    """Update or toggle active status of a bank question (existing session snapshots remain frozen)."""
    return mock_interview_service.update_bank_question(
        request.app.state.db, question_id, payload
    )


@router.get("/sessions", response_model=list[MockInterviewSessionSummaryResponse])
def list_mock_interview_sessions_endpoint(
    request: Request,
    status: str | None = Query(default=None),
) -> list[MockInterviewSessionSummaryResponse]:
    """List interactive mock interview session history."""
    return mock_interview_service.list_sessions(request.app.state.db, status=status)


@router.post("/sessions/start", response_model=MockInterviewSessionDetailResponse, status_code=201)
def start_mock_interview_session_endpoint(
    payload: MockInterviewStartRequest,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Start a mock interview session returning strictly Question #1 only."""
    return mock_interview_service.start_session(request.app.state.db, payload)


@router.get("/sessions/{session_id}", response_model=MockInterviewSessionDetailResponse)
def get_mock_interview_session_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Retrieve current session state (strictly current active + completed questions; NEVER future pending)."""
    return mock_interview_service.get_session_detail(request.app.state.db, session_id)


@router.post("/sessions/{session_id}/answer", response_model=MockInterviewSessionDetailResponse)
def submit_mock_interview_answer_endpoint(
    session_id: int,
    payload: MockInterviewSubmitAnswerRequest,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Submit an answer strictly for the active question and optionally advance 1 step."""
    return mock_interview_service.submit_answer(request.app.state.db, session_id, payload)


@router.post("/sessions/{session_id}/next", response_model=MockInterviewSessionDetailResponse)
def advance_mock_interview_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Advance strictly 1 step after an already-answered question."""
    return mock_interview_service.advance_to_next_question(request.app.state.db, session_id)


@router.post(
    "/sessions/{session_id}/questions/{session_question_id}/revise",
    response_model=MockInterviewSessionDetailResponse,
)
def revise_mock_interview_answer_endpoint(
    session_id: int,
    session_question_id: int,
    payload: MockInterviewReviseAnswerRequest,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Record an auditable revision preserving original_answer_text immutably."""
    return mock_interview_service.revise_answer(
        request.app.state.db, session_id, session_question_id, payload
    )


@router.post("/sessions/{session_id}/skip", response_model=MockInterviewSessionDetailResponse)
def skip_mock_interview_question_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    """Skip the current active question and advance strictly 1 step."""
    return mock_interview_service.skip_current_question(request.app.state.db, session_id)


@router.post("/sessions/{session_id}/pause", response_model=MockInterviewSessionDetailResponse)
def pause_mock_interview_session_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    return mock_interview_service.pause_session(request.app.state.db, session_id)


@router.post("/sessions/{session_id}/resume", response_model=MockInterviewSessionDetailResponse)
def resume_mock_interview_session_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    return mock_interview_service.resume_session(request.app.state.db, session_id)


@router.post("/sessions/{session_id}/complete", response_model=MockInterviewSessionDetailResponse)
def complete_mock_interview_session_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    return mock_interview_service.complete_session(request.app.state.db, session_id)


@router.post("/sessions/{session_id}/abandon", response_model=MockInterviewSessionDetailResponse)
def abandon_mock_interview_session_endpoint(
    session_id: int,
    request: Request,
) -> MockInterviewSessionDetailResponse:
    return mock_interview_service.abandon_session(request.app.state.db, session_id)


# ---------------- P9.03: Rubrics, Ideal Answer Reveal & Multi-Sample Weak-Topic Tracking ----------------


@router.post(
    "/sessions/{session_id}/questions/{session_question_id}/evaluate",
    response_model=MockInterviewEvaluateActionResponse,
)
def evaluate_mock_interview_question_endpoint(
    session_id: int,
    session_question_id: int,
    payload: MockInterviewEvaluateRequest,
    request: Request,
) -> MockInterviewEvaluateActionResponse:
    """Evaluate an already-submitted interview answer via deterministic, local Ollama, or consented Gemini."""
    return interview_evaluation_service.evaluate_session_question(
        request.app.state.db,
        session_id=session_id,
        session_question_id=session_question_id,
        payload=payload,
        orchestrator=getattr(request.app.state, "orchestrator", None),
        settings=request.app.state.settings,
    )


@router.post(
    "/sessions/{session_id}/questions/{session_question_id}/evaluate/approve/{run_id}",
    response_model=MockInterviewEvaluateActionResponse,
)
def approve_cloud_mock_evaluation_endpoint(
    session_id: int,
    session_question_id: int,
    run_id: int,
    payload: AgentRunApprovalRequest,
    request: Request,
) -> MockInterviewEvaluateActionResponse:
    """Approve & run a privacy-gated Gemini evaluation using explicit one-time token."""
    return interview_evaluation_service.approve_cloud_evaluation(
        request.app.state.db,
        session_id=session_id,
        session_question_id=session_question_id,
        run_id=run_id,
        approval_req=payload,
        orchestrator=getattr(request.app.state, "orchestrator", None),
    )


@router.post(
    "/sessions/{session_id}/questions/{session_question_id}/self-review",
    response_model=MockInterviewEvaluationResponse,
)
def submit_mock_interview_self_review_endpoint(
    session_id: int,
    session_question_id: int,
    payload: MockInterviewSelfReviewRequest,
    request: Request,
) -> MockInterviewEvaluationResponse:
    """Save candidate self-evaluation dimension scores & reflection notes explicitly labeled as self_review."""
    return interview_evaluation_service.submit_self_review(
        request.app.state.db,
        session_id=session_id,
        session_question_id=session_question_id,
        payload=payload,
    )


@router.post(
    "/sessions/{session_id}/questions/{session_question_id}/ideal-answer",
    response_model=IdealAnswerRevealResponse,
)
def reveal_ideal_answer_endpoint(
    session_id: int,
    session_question_id: int,
    request: Request,
) -> IdealAnswerRevealResponse:
    """Unlock structured ideal/reference walkthrough strictly AFTER answer submission."""
    return interview_evaluation_service.reveal_ideal_answer(
        request.app.state.db,
        session_id=session_id,
        session_question_id=session_question_id,
    )


@router.patch(
    "/sessions/{session_id}/questions/{session_question_id}/ideal-answer/feedback",
    response_model=MockInterviewEvaluationResponse,
)
def mark_ideal_answer_feedback_endpoint(
    session_id: int,
    session_question_id: int,
    payload: MockInterviewIdealFeedbackRequest,
    request: Request,
) -> MockInterviewEvaluationResponse:
    """Record whether the revealed reference walkthrough was useful."""
    return interview_evaluation_service.mark_ideal_answer_feedback(
        request.app.state.db,
        session_id=session_id,
        session_question_id=session_question_id,
        payload=payload,
    )


@router.get("/weak-topics", response_model=list[WeakTopicItemResponse])
def list_weak_topics_endpoint(
    request: Request,
    category: QuestionCategory | None = Query(default=None),
    classification: WeakTopicClassification | None = Query(default=None),
    source: Literal["all", "deterministic", "local_llm", "cloud_llm_with_consent", "self_review"] = Query(
        default="all"
    ),
    job_id: int | None = Query(default=None, ge=1),
    include_dismissed: bool = Query(default=False),
    min_attempts: int = Query(default=2, ge=1, le=10),
) -> list[WeakTopicItemResponse]:
    """Aggregate repeated weak/developing interview topics enforcing multi-attempt thresholds."""
    return interview_evaluation_service.list_weak_topics(
        request.app.state.db,
        category=category,
        classification=classification,
        source=source,
        job_id=job_id,
        include_dismissed=include_dismissed,
        min_attempts=min_attempts,
    )


@router.patch("/weak-topics/{topic_key}/status", response_model=WeakTopicItemResponse)
def update_weak_topic_status_endpoint(
    topic_key: str,
    payload: WeakTopicStatusUpdateRequest,
    request: Request,
) -> WeakTopicItemResponse:
    """Flag, dismiss, or resolve an interview weak topic with user notes."""
    return interview_evaluation_service.update_weak_topic_status(
        request.app.state.db, topic_key, payload
    )


@router.post(
    "/weak-topics/{topic_key}/add-to-learning-track",
    response_model=WeakTopicLearningIntegrationResponse,
)
def add_weak_topic_to_learning_track_endpoint(
    topic_key: str,
    payload: WeakTopicAddToLearningRequest,
    request: Request,
) -> WeakTopicLearningIntegrationResponse:
    """Link an interview weak topic to Phase 8 deduplicated Shared Learning Tracks without auto-promoting skills."""
    return interview_evaluation_service.add_weak_topic_to_learning_track(
        request.app.state.db, topic_key, payload
    )
