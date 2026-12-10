"""Pydantic v2 schemas for P8.02 Shared Learning Tracks Engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.resources import ResourceResponse

TrackStatus = Literal["not_started", "in_progress", "paused", "completed", "archived"]
ModuleStatus = Literal["not_started", "in_progress", "completed", "skipped"]
TargetLevel = Literal["L1", "L2", "L3", "L4", "L5"]


class TrackJobLinkResponse(BaseModel):
    id: int
    track_id: int
    job_id: int
    job_title: str
    company_name: str
    application_status: str | None = None
    requirement_id: int | None = None
    relevance_classification: Literal["mandatory", "preferred", "optional", "needs_review"]
    relevance_reason: str | None = None
    is_active_link: bool
    created_at: str


class TrackModuleResponse(BaseModel):
    id: int
    track_id: int
    module_order: int
    title: str
    learning_objective: str
    description: str | None = None
    prerequisite_module_id: int | None = None
    prerequisite_module_title: str | None = None
    prerequisite_note: str | None = None
    estimated_minutes: int
    practice_activity: str | None = None
    completion_criteria: str | None = None
    assessment_slot_label: str | None = None
    status: ModuleStatus
    is_starter_authored: bool
    user_notes: str | None = None
    completed_at: str | None = None
    created_at: str
    updated_at: str


class TrackResourceLinkResponse(BaseModel):
    id: int
    track_id: int
    module_id: int | None = None
    resource_id: int
    access_verified_free: bool
    user_reviewed: bool
    usefulness_rating: int | None = None
    notes: str | None = None
    created_at: str
    resource: ResourceResponse


class LearningTrackAuditResponse(BaseModel):
    id: int
    track_id: int
    action: str
    actor: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class LearningTrackDetailResponse(BaseModel):
    id: int
    canonical_key: str
    skill_id: int | None = None
    skill_display_name: str | None = None
    candidate_proficiency: str | None = None
    skill_level_auto_promoted: bool = False
    title: str
    description: str | None = None
    track_scope: str
    target_level: TargetLevel
    status: TrackStatus
    estimated_hours: float
    is_starter_authored: bool
    reused_existing_track: bool = False
    notes: str | None = None
    progress_pct: float = 0.0
    completed_modules_count: int = 0
    total_modules_count: int = 0
    linked_jobs: list[TrackJobLinkResponse] = Field(default_factory=list)
    modules: list[TrackModuleResponse] = Field(default_factory=list)
    resources: list[TrackResourceLinkResponse] = Field(default_factory=list)
    audit_logs: list[LearningTrackAuditResponse] = Field(default_factory=list)
    started_at: str | None = None
    completed_at: str | None = None
    archived_at: str | None = None
    created_at: str
    updated_at: str


class StarterTrackModuleSeed(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    learning_objective: str = Field(..., min_length=4, max_length=600)
    description: str | None = Field(default=None, max_length=1500)
    estimated_minutes: int = Field(default=45, ge=5, le=600)
    practice_activity: str | None = Field(default=None, max_length=1000)
    completion_criteria: str | None = Field(default=None, max_length=600)
    assessment_slot_label: str | None = Field(default=None, max_length=200)


class GenerateStarterTrackRequest(BaseModel):
    gap_item_id: int | None = Field(default=None, ge=1)
    canonical_key: str | None = Field(default=None, min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=160)
    target_level: TargetLevel = "L3"
    track_scope: str = Field(default="core", min_length=1, max_length=64)
    job_ids: list[int] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=1500)


class LearningTrackUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    target_level: TargetLevel | None = None
    status: TrackStatus | None = None
    estimated_hours: float | None = Field(default=None, ge=0.0, le=500.0)
    notes: str | None = Field(default=None, max_length=2000)


class TrackModuleCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    learning_objective: str = Field(..., min_length=4, max_length=600)
    description: str | None = Field(default=None, max_length=1500)
    prerequisite_module_id: int | None = Field(default=None, ge=1)
    prerequisite_note: str | None = Field(default=None, max_length=400)
    estimated_minutes: int = Field(default=45, ge=5, le=600)
    practice_activity: str | None = Field(default=None, max_length=1000)
    completion_criteria: str | None = Field(default=None, max_length=600)
    assessment_slot_label: str | None = Field(default=None, max_length=200)
    module_order: int | None = Field(default=None, ge=1)


class TrackModuleUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=200)
    learning_objective: str | None = Field(default=None, min_length=4, max_length=600)
    description: str | None = Field(default=None, max_length=1500)
    prerequisite_module_id: int | None = None
    clear_prerequisite: bool = False
    prerequisite_note: str | None = Field(default=None, max_length=400)
    estimated_minutes: int | None = Field(default=None, ge=5, le=600)
    practice_activity: str | None = Field(default=None, max_length=1000)
    completion_criteria: str | None = Field(default=None, max_length=600)
    status: ModuleStatus | None = None
    user_notes: str | None = Field(default=None, max_length=2000)
    bypass_prerequisite: bool = False


class TrackModulesReorderRequest(BaseModel):
    ordered_module_ids: list[int] = Field(..., min_length=1)


class TrackJobLinkCreateRequest(BaseModel):
    job_id: int = Field(..., ge=1)
    requirement_id: int | None = Field(default=None, ge=1)
    relevance_classification: Literal["mandatory", "preferred", "optional", "needs_review"] = "mandatory"
    relevance_reason: str | None = Field(default=None, max_length=400)


class TrackFreeResourceAttachRequest(BaseModel):
    existing_resource_id: int | None = Field(default=None, ge=1)
    title: str | None = Field(default=None, min_length=2, max_length=250)
    resource_type: Literal["docs", "course", "video", "article", "practice", "interview_exp", "note", "file"] = "docs"
    url: str | None = Field(default=None, max_length=1500)
    cost_classification: Literal["free", "free_course_paid_certificate", "freemium", "paid", "unknown"] = "free"
    summary: str | None = Field(default=None, max_length=1200)
    module_id: int | None = Field(default=None, ge=1)
    user_reviewed: bool = True
    usefulness_rating: int | None = Field(default=None, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=800)
