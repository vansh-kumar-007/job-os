"""Pydantic v2 schemas for P8.03 Skill Assessments, Quizzes & Adaptive Daily/Weekly Study Planner."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

QuestionType = Literal["mcq", "multi_select", "true_false", "self_eval_short"]
QuestionSource = Literal["curated_offline", "user_authored", "ai_draft"]
TargetLevel = Literal["L1", "L2", "L3", "L4", "L5"]
ProficiencyLevel = Literal["L0", "L1", "L2", "L3", "L4", "L5"]
PlannerSessionType = Literal["concept", "practice", "mini_project", "assessment", "revision"]
PlannerSessionStatus = Literal[
    "planned",
    "in_progress",
    "completed",
    "skipped",
    "rescheduled",
    "cancelled",
]
WeekdayCode = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


class AssessmentQuestionOption(BaseModel):
    key: str = Field(..., min_length=1, max_length=32)
    text: str = Field(..., min_length=1, max_length=600)


class AssessmentQuestionResponse(BaseModel):
    id: int
    assessment_id: int
    question_order: int
    question_type: QuestionType
    subtopic: str
    difficulty_level: TargetLevel
    prompt: str
    options: list[AssessmentQuestionOption] = Field(default_factory=list)
    correct_answers: list[str] = Field(default_factory=list)
    rubric_text: str | None = None
    explanation: str | None = None
    question_source: QuestionSource
    user_reviewed: bool
    version_tag: int
    created_at: str
    updated_at: str


class AssessmentDetailResponse(BaseModel):
    id: int
    track_id: int | None = None
    skill_id: int | None = None
    canonical_key: str
    skill_display_name: str | None = None
    candidate_proficiency: ProficiencyLevel | None = None
    title: str
    description: str | None = None
    target_level: TargetLevel
    question_source: QuestionSource
    user_reviewed: bool
    passing_score_pct: float
    question_count: int
    objective_question_count: int
    self_eval_question_count: int
    unreviewed_ai_count: int
    notes: str | None = None
    questions: list[AssessmentQuestionResponse] = Field(default_factory=list)
    latest_attempt_score_pct: float | None = None
    latest_attempt_passed: bool | None = None
    created_at: str
    updated_at: str


class AssessmentCreateRequest(BaseModel):
    track_id: int | None = Field(default=None, ge=1)
    canonical_key: str | None = Field(default=None, min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1500)
    target_level: TargetLevel = "L3"
    passing_score_pct: float = Field(default=70.0, ge=10.0, le=100.0)
    seed_curated_offline: bool = True
    notes: str | None = Field(default=None, max_length=1500)


class AssessmentQuestionCreateRequest(BaseModel):
    question_type: QuestionType
    subtopic: str = Field(..., min_length=2, max_length=120)
    difficulty_level: TargetLevel = "L2"
    prompt: str = Field(..., min_length=5, max_length=2000)
    options: list[AssessmentQuestionOption] = Field(default_factory=list)
    correct_answers: list[str] = Field(default_factory=list)
    rubric_text: str | None = Field(default=None, max_length=1500)
    explanation: str | None = Field(default=None, max_length=1500)
    question_source: QuestionSource = "user_authored"
    user_reviewed: bool = True

    @model_validator(mode="after")
    def _validate_question_shape(self) -> AssessmentQuestionCreateRequest:
        if self.question_type in {"mcq", "multi_select"}:
            if len(self.options) < 2:
                raise ValueError(f"{self.question_type} questions require at least 2 options.")
            if not self.correct_answers:
                raise ValueError(f"{self.question_type} questions require at least 1 correct answer key.")
            option_keys = {o.key for o in self.options}
            if not set(self.correct_answers).issubset(option_keys):
                raise ValueError("correct_answers keys must match provided option keys.")
            if self.question_type == "mcq" and len(self.correct_answers) != 1:
                raise ValueError("mcq questions must specify exactly 1 correct answer key.")
        elif self.question_type == "true_false":
            if not self.correct_answers or self.correct_answers[0].lower() not in {"true", "false"}:
                raise ValueError("true_false questions must specify 'true' or 'false' as correct answer.")
        elif self.question_type == "self_eval_short":
            if not (self.rubric_text and self.rubric_text.strip()):
                raise ValueError("self_eval_short questions require an explicit self-evaluation rubric.")
        return self


class AssessmentQuestionUpdateRequest(BaseModel):
    subtopic: str | None = Field(default=None, min_length=2, max_length=120)
    difficulty_level: TargetLevel | None = None
    prompt: str | None = Field(default=None, min_length=5, max_length=2000)
    options: list[AssessmentQuestionOption] | None = None
    correct_answers: list[str] | None = None
    rubric_text: str | None = Field(default=None, max_length=1500)
    explanation: str | None = Field(default=None, max_length=1500)
    user_reviewed: bool | None = None


class OllamaDraftQuestionsRequest(BaseModel):
    subtopic: str | None = Field(default=None, min_length=2, max_length=120)
    count: int = Field(default=3, ge=1, le=5)


class SubmittedAnswerItem(BaseModel):
    question_id: int = Field(..., ge=1)
    selected_answers: list[str] = Field(default_factory=list)
    self_eval_response: str | None = Field(default=None, max_length=3000)
    self_eval_passed: bool | None = None


class AssessmentAttemptSubmitRequest(BaseModel):
    answers: list[SubmittedAnswerItem] = Field(..., min_length=1)


class GradedQuestionBreakdown(BaseModel):
    question_id: int
    question_type: QuestionType
    subtopic: str
    difficulty_level: TargetLevel
    prompt: str
    question_source: QuestionSource
    user_reviewed: bool
    version_tag: int
    is_objective: bool
    is_correct: bool | None = None
    selected_answers: list[str] = Field(default_factory=list)
    expected_answers: list[str] = Field(default_factory=list)
    self_eval_response: str | None = None
    self_eval_passed: bool | None = None
    explanation: str | None = None


class WeakSubtopicItem(BaseModel):
    subtopic: str
    correct_count: int
    total_count: int
    accuracy_pct: float
    recommended_action: str


class AssessmentAttemptResponse(BaseModel):
    id: int
    assessment_id: int
    track_id: int | None = None
    skill_id: int | None = None
    canonical_key: str
    assessment_title: str
    target_level: TargetLevel
    status: Literal["completed", "cancelled"]
    objective_score_pct: float | None = None
    objective_correct_count: int
    objective_total_count: int
    self_eval_count: int
    self_eval_passed_count: int
    passed_threshold: bool
    weak_subtopics: list[WeakSubtopicItem] = Field(default_factory=list)
    recommended_level: ProficiencyLevel | None = None
    recommendation_rationale: str | None = None
    candidate_level_at_attempt: ProficiencyLevel | None = None
    skill_level_auto_promoted: bool = False
    user_confirmed_level: ProficiencyLevel | None = None
    user_confirmed_at: str | None = None
    agent_run_id: int | None = None
    question_snapshots: list[dict[str, Any]] = Field(default_factory=list)
    grading_breakdown: list[GradedQuestionBreakdown] = Field(default_factory=list)
    started_at: str
    completed_at: str


class ConfirmProficiencyRequest(BaseModel):
    target_level: ProficiencyLevel
    create_skill_if_missing: bool = True
    notes: str | None = Field(default=None, max_length=1000)


class StudyPlannerPreferencesResponse(BaseModel):
    timezone_name: str
    daily_target_minutes: int
    max_daily_minutes: int
    weekly_target_minutes: int
    session_length_minutes: int
    preferred_days: list[WeekdayCode]
    unavailable_dates: list[str]
    prioritize_overdue_first: bool
    updated_at: str


class StudyPlannerPreferencesUpdate(BaseModel):
    timezone_name: str | None = Field(default=None, min_length=2, max_length=64)
    daily_target_minutes: int | None = Field(default=None, ge=15, le=480)
    max_daily_minutes: int | None = Field(default=None, ge=15, le=720)
    weekly_target_minutes: int | None = Field(default=None, ge=30, le=3360)
    session_length_minutes: int | None = Field(default=None, ge=15, le=180)
    preferred_days: list[WeekdayCode] | None = None
    unavailable_dates: list[str] | None = None
    prioritize_overdue_first: bool | None = None

    @model_validator(mode="after")
    def _validate_caps(self) -> StudyPlannerPreferencesUpdate:
        if (
            self.daily_target_minutes is not None
            and self.max_daily_minutes is not None
            and self.daily_target_minutes > self.max_daily_minutes
        ):
            raise ValueError("daily_target_minutes cannot exceed max_daily_minutes.")
        return self


class StudyPlanGenerateRequest(BaseModel):
    start_date: str | None = Field(default=None, max_length=20)
    horizon_days: int = Field(default=7, ge=1, le=28)
    track_ids: list[int] = Field(default_factory=list)
    include_weak_subtopic_revisions: bool = True
    include_assessment_slots: bool = True
    replace_future_auto_planned: bool = True


class StudyPlanReplanRequest(BaseModel):
    apply: bool = False
    start_date: str | None = Field(default=None, max_length=20)
    horizon_days: int = Field(default=7, ge=1, le=28)
    mark_past_planned_as_missed: bool = True
    preserve_manual_edits: bool = True
    include_weak_subtopic_revisions: bool = True


class StudyPlanSessionResponse(BaseModel):
    id: int
    track_id: int
    track_title: str
    canonical_key: str
    linked_jobs_count: int
    module_id: int | None = None
    module_title: str | None = None
    assessment_id: int | None = None
    scheduled_date: str
    session_order: int
    session_type: PlannerSessionType
    title: str
    planned_minutes: int
    actual_minutes: int | None = None
    status: PlannerSessionStatus
    is_manually_edited: bool
    priority_score: float
    selection_reason: str
    completion_notes: str | None = None
    completed_at: str | None = None
    created_at: str
    updated_at: str


class StudyPlanSessionUpdateRequest(BaseModel):
    scheduled_date: str | None = Field(default=None, max_length=20)
    planned_minutes: int | None = Field(default=None, ge=5, le=480)
    actual_minutes: int | None = Field(default=None, ge=0, le=600)
    title: str | None = Field(default=None, min_length=2, max_length=200)
    status: PlannerSessionStatus | None = None
    completion_notes: str | None = Field(default=None, max_length=1500)


class StudyPlanGenerationSummary(BaseModel):
    timezone_name: str
    local_today: str
    start_date: str
    end_date: str
    horizon_days: int
    planned_sessions_created: int
    preserved_completed_sessions: int
    preserved_manual_sessions: int
    missed_sessions_rescheduled: int = 0
    total_scheduled_minutes: int
    available_budget_minutes: int
    total_active_backlog_minutes: int
    unscheduled_backlog_minutes: int
    budget_shortfall: bool
    shortfall_notice: str | None = None
    preview_only: bool = False
    planned_changes_summary: list[str] = Field(default_factory=list)
    sessions: list[StudyPlanSessionResponse] = Field(default_factory=list)


class SkillProgressSignalItem(BaseModel):
    canonical_key: str
    display_name: str
    track_id: int | None = None
    track_status: str | None = None
    module_completion_pct: float | None = None
    completed_modules: int = 0
    total_modules: int = 0
    study_minutes_completed: int = 0
    study_sessions_completed: int = 0
    latest_quiz_score_pct: float | None = None
    latest_quiz_passed: bool | None = None
    weak_subtopics_count: int = 0
    official_proficiency_level: ProficiencyLevel | None = None
    verified_evidence_count: int = 0
    unconfirmed_recommended_level: ProficiencyLevel | None = None


class LearningProgressSummaryResponse(BaseModel):
    timezone_name: str
    local_today: str
    total_tracks: int
    completed_tracks: int
    total_modules_completed: int
    total_modules: int
    total_study_sessions_completed: int
    total_study_minutes_completed: int
    total_assessment_attempts: int
    passed_assessment_attempts: int
    skills_with_unconfirmed_recommendation: int
    signal_separation_notice: str
    skills: list[SkillProgressSignalItem] = Field(default_factory=list)
