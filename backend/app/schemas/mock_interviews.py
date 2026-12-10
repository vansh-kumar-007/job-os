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


class MockInterviewSessionDetailResponse(MockInterviewSessionSummaryResponse):
    """Strict 1-question-at-a-time payload: NEVER exposes unpresented pending questions or ideal answers."""

    selection_summary: dict[str, Any] = Field(default_factory=dict)
    notes: str | None = None
    current_question: MockInterviewQuestionPublicResponse | None = None
    completed_questions: list[MockInterviewQuestionPublicResponse] = Field(default_factory=list)
    audit_logs: list[MockInterviewAuditLogResponse] = Field(default_factory=list)
