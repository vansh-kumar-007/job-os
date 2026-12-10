"""Pydantic v2 schemas for P9.02 Interactive 1-Question-at-a-Time Mock Interviewer."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

InterviewMode = Literal[
    "technical_fundamentals",
    "dsa",
    "python",
    "sql",
    "ml",
    "hr_behavioral",
    "mixed_technical",
    "project_deep_dive",
]
QuestionCategory = Literal[
    "technical",
    "dsa",
    "python",
    "sql",
    "ml",
    "hr",
    "project_deep_dive",
]
DifficultyLevel = Literal["beginner", "intermediate", "advanced"]
InterviewStyle = Literal["supportive", "professional", "challenging"]
QuestionType = Literal[
    "conceptual",
    "coding",
    "query_reasoning",
    "debugging",
    "system_design",
    "case_scenario",
    "behavioral_star",
    "project_defense",
]
ExpectedAnswerFormat = Literal[
    "text",
    "code_dsa",
    "code_python",
    "code_sql",
    "structured_ml",
    "star_hr",
    "structured_technical",
]
SessionStatus = Literal["in_progress", "paused", "completed", "abandoned"]
SessionQuestionState = Literal["pending", "active", "answered", "skipped"]
EvaluationSource = Literal[
    "deterministic",
    "local_llm",
    "cloud_llm_with_consent",
    "self_review",
    "not_evaluated",
]
WeakTopicClassification = Literal["weak", "developing", "strong", "insufficient_samples"]
WeakTopicUserStatus = Literal["active", "priority_flagged", "dismissed", "resolved"]
TrendDirection = Literal["improving", "stable", "declining", "insufficient_data"]


class QuestionBankItemResponse(BaseModel):
    """Public question bank metadata without exposing pre-submission reference answers."""

    id: int
    question_key: str
    version_number: int
    category: QuestionCategory
    topic: str
    canonical_skill_key: str | None = None
    difficulty: DifficultyLevel
    question_type: QuestionType
    expected_answer_format: ExpectedAnswerFormat
    question_text: str
    constraints_text: str | None = None
    provenance: str
    skill_tags: list[str] = Field(default_factory=list)
    has_reference_answer: bool = True
    is_active: bool
    created_at: str
    updated_at: str


class QuestionBankCreateRequest(BaseModel):
    question_key: str | None = Field(default=None, max_length=120)
    category: QuestionCategory
    topic: str = Field(min_length=2, max_length=120)
    canonical_skill_key: str | None = Field(default=None, max_length=100)
    difficulty: DifficultyLevel = "intermediate"
    question_type: QuestionType = "conceptual"
    expected_answer_format: ExpectedAnswerFormat = "text"
    question_text: str = Field(min_length=10, max_length=4000)
    constraints_text: str | None = Field(default=None, max_length=1000)
    key_concepts: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    ideal_answer_payload: dict[str, Any] = Field(default_factory=dict)
    skill_tags: list[str] = Field(default_factory=list)


class QuestionBankUpdateRequest(BaseModel):
    topic: str | None = Field(default=None, min_length=2, max_length=120)
    difficulty: DifficultyLevel | None = None
    question_text: str | None = Field(default=None, min_length=10, max_length=4000)
    constraints_text: str | None = Field(default=None, max_length=1000)
    key_concepts: list[str] | None = None
    common_mistakes: list[str] | None = None
    ideal_answer_payload: dict[str, Any] | None = None
    is_active: bool | None = None


class MockInterviewStartRequest(BaseModel):
    mode: InterviewMode = "mixed_technical"
    difficulty: DifficultyLevel = "intermediate"
    question_count: int = Field(default=5, ge=1, le=20)
    style: InterviewStyle = "professional"
    job_id: int | None = Field(default=None, ge=1)
    repository_id: int | None = Field(default=None, ge=1)
    deep_dive_id: int | None = Field(default=None, ge=1)
    focus_topics: list[str] = Field(default_factory=list)
    mixed_categories: list[QuestionCategory] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=1000)


class MockInterviewSubmitAnswerRequest(BaseModel):
    session_question_id: int | None = Field(default=None, ge=1)
    answer_text: str = Field(min_length=1, max_length=20000)
    user_notes: str | None = Field(default=None, max_length=2000)
    advance: bool = True


class MockInterviewReviseAnswerRequest(BaseModel):
    answer_text: str = Field(min_length=1, max_length=20000)
    revision_reason: str | None = Field(default=None, max_length=500)


class MockInterviewAnswerRevisionResponse(BaseModel):
    id: int
    revision_number: int
    answer_text: str
    revision_reason: str | None = None
    created_at: str


class MockInterviewAnswerResponse(BaseModel):
    id: int
    session_id: int
    session_question_id: int
    original_answer_text: str
    current_answer_text: str
    answer_format: ExpectedAnswerFormat
    user_notes: str | None = None
    revision_count: int
    revisions: list[MockInterviewAnswerRevisionResponse] = Field(default_factory=list)
    submitted_at: str
    updated_at: str


class RubricDimensionScore(BaseModel):
    dimension_key: str
    label: str
    weight: float = Field(gt=0.0, le=1.0)
    score_0_to_5: float = Field(ge=0.0, le=5.0)
    weighted_points: float = Field(ge=0.0, le=5.0)
    rationale: str


class IdealAnswerRevealResponse(BaseModel):
    """Post-submission reference walkthrough — strictly blocked before answer submission."""

    session_id: int
    session_question_id: int
    question_order: int
    category: QuestionCategory
    topic: str
    summary: str | None = None
    structure: list[str] = Field(default_factory=list)
    reference_code: str | None = None
    edge_cases: list[str] = Field(default_factory=list)
    key_concepts: list[str] = Field(default_factory=list)
    common_mistakes: list[str] = Field(default_factory=list)
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)
    truthfulness_note: str | None = None
    revealed_at: str
    reference_useful: bool | None = None


class MockInterviewEvaluationResponse(BaseModel):
    id: int
    session_id: int
    session_question_id: int
    answer_id: int
    rubric_version: str
    category: QuestionCategory
    evaluation_source: EvaluationSource
    is_estimate_disclaimer: str
    model_name: str | None = None
    agent_run_id: int | None = None
    overall_score_pct: float | None = None
    weighted_score_0_to_5: float | None = None
    dimension_scores: list[RubricDimensionScore] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    missing_concepts: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    better_structure_hint: str | None = None
    follow_up_questions: list[str] = Field(default_factory=list)
    reference_revealed: bool = False
    reference_revealed_at: str | None = None
    reference_useful: bool | None = None
    evaluator_confidence: Literal["high", "medium", "low"] = "medium"
    limitation_note: str | None = None
    evaluated_revision_number: int = 1
    revealed_reference: IdealAnswerRevealResponse | None = None
    created_at: str
    updated_at: str


class MockInterviewQuestionPublicResponse(BaseModel):
    """Single interview question view with strict pre-submission concealment of ideal answers."""

    id: int
    session_id: int
    question_order: int
    category: QuestionCategory
    topic: str
    canonical_skill_key: str | None = None
    difficulty: DifficultyLevel
    question_type: QuestionType
    expected_answer_format: ExpectedAnswerFormat
    question_text: str
    constraints_text: str | None = None
    selection_reason: str | None = None
    style_cue: str
    state: SessionQuestionState
    presented_at: str | None = None
    answered_at: str | None = None
    skipped_at: str | None = None
    answer: MockInterviewAnswerResponse | None = None
    evaluation: MockInterviewEvaluationResponse | None = None


class MockInterviewAuditLogResponse(BaseModel):
    id: int
    session_id: int
    session_question_id: int | None = None
    action: str
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class MockInterviewSessionSummaryResponse(BaseModel):
    id: int
    mode: InterviewMode
    difficulty: DifficultyLevel
    style: InterviewStyle
    status: SessionStatus
    requested_question_count: int
    actual_question_count: int
    answered_count: int
    skipped_count: int
    current_question_order: int
    job_id: int | None = None
    job_title: str | None = None
    company_name: str | None = None
    repository_id: int | None = None
    repository_name: str | None = None
    deep_dive_id: int | None = None
    focus_topics: list[str] = Field(default_factory=list)
    mixed_categories: list[QuestionCategory] = Field(default_factory=list)
    started_at: str
    paused_at: str | None = None
    completed_at: str | None = None
    abandoned_at: str | None = None
    updated_at: str
    evaluated_count: int = 0
    avg_score_pct: float | None = None
    evaluation_sources_used: list[EvaluationSource] = Field(default_factory=list)


class MockInterviewSessionDetailResponse(MockInterviewSessionSummaryResponse):
    """Strict 1-question-at-a-time payload: NEVER exposes unpresented pending questions or ideal answers."""

    selection_summary: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    current_question: MockInterviewQuestionPublicResponse | None = None
    completed_questions: list[MockInterviewQuestionPublicResponse] = Field(default_factory=list)
    audit_logs: list[MockInterviewAuditLogResponse] = Field(default_factory=list)


# ---------------- P9.03: Evaluation, Ideal Answer Feedback & Weak-Topic Schemas ----------------


class MockInterviewEvaluateRequest(BaseModel):
    mode: Literal["deterministic", "ollama", "gemini_free"] = "deterministic"
    model_name: str | None = Field(default=None, max_length=120)
    approval_token: str | None = Field(default=None, max_length=160)
    confirm_external_data_warning: bool = False


class MockInterviewSelfReviewRequest(BaseModel):
    dimension_scores: dict[str, float] = Field(default_factory=dict)
    strengths: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=2000)


class MockInterviewIdealFeedbackRequest(BaseModel):
    useful: bool


class PendingCloudApprovalInfo(BaseModel):
    run_id: int
    approval_token: str | None = None
    provider: str
    model_name: str | None = None
    privacy_gate_status: str
    block_reason: str | None = None
    sanitized_payload: dict[str, Any] = Field(default_factory=dict)
    redacted_fields: list[str] = Field(default_factory=list)
    provider_terms_notice: str | None = None


class MockInterviewEvaluateActionResponse(BaseModel):
    status: Literal["evaluated", "awaiting_approval", "blocked_by_privacy", "provider_unavailable"]
    evaluation: MockInterviewEvaluationResponse | None = None
    pending_cloud_approval: PendingCloudApprovalInfo | None = None
    session: MockInterviewSessionDetailResponse
    provider_notice: str


class WeakTopicSourceBreakdown(BaseModel):
    source: EvaluationSource
    attempts_count: int
    avg_score_pct: float | None = None


class WeakTopicItemResponse(BaseModel):
    topic_key: str
    category: QuestionCategory
    display_topic: str
    canonical_skill_key: str | None = None
    classification: WeakTopicClassification
    user_status: WeakTopicUserStatus
    attempts_count: int
    distinct_sessions_count: int
    min_attempts_required: int = 2
    recency_weighted_avg_pct: float | None = None
    unweighted_avg_pct: float | None = None
    latest_score_pct: float | None = None
    trend_direction: TrendDirection = "insufficient_data"
    last_practiced_at: str | None = None
    recurring_missing_concepts: list[str] = Field(default_factory=list)
    common_dimension_weakness: str | None = None
    source_breakdown: list[WeakTopicSourceBreakdown] = Field(default_factory=list)
    has_mixed_sources: bool = False
    linked_skill_id: int | None = None
    current_skill_level: str | None = None
    skill_gap_classification: str | None = None
    linked_track_id: int | None = None
    linked_track_title: str | None = None
    latest_assessment_id: int | None = None
    latest_assessment_score_pct: float | None = None
    notes: str | None = None
    recommended_action: str


class WeakTopicStatusUpdateRequest(BaseModel):
    user_status: WeakTopicUserStatus
    notes: str | None = Field(default=None, max_length=1000)


class WeakTopicAddToLearningRequest(BaseModel):
    job_id: int | None = Field(default=None, ge=1)
    create_assessment: bool = False


class WeakTopicLearningIntegrationResponse(BaseModel):
    topic_key: str
    track_id: int
    track_title: str
    reused_existing_track: bool
    linked_job_ids: list[int] = Field(default_factory=list)
    assessment_id: int | None = None
    skill_level_auto_promoted: bool = False
    message: str
