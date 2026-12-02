"""Pydantic schemas for P6.04 Resource Manager & Controlled Company Workspace Synchronization."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ResourceType = Literal[
    "docs",
    "course",
    "video",
    "article",
    "practice",
    "interview_exp",
    "note",
    "file",
]
CostClassification = Literal[
    "free",
    "free_course_paid_certificate",
    "freemium",
    "paid",
    "unknown",
]
ResourceStatus = Literal["to_review", "active", "in_progress", "completed", "archived"]
SourceOrigin = Literal[
    "manual",
    "company_research",
    "skill_gap",
    "certification",
    "workspace_import",
]
SyncMode = Literal["preview", "apply"]
ConflictPolicy = Literal["preserve_local", "overwrite_app"]


class ResourceCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=240)
    resource_type: ResourceType = "docs"
    url: str | None = Field(default=None, max_length=1200)
    cost_classification: CostClassification = "unknown"
    source_origin: SourceOrigin = "manual"
    summary: str | None = Field(default=None, max_length=1500)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] = Field(default_factory=list)
    status: ResourceStatus = "to_review"
    company_ids: list[int] = Field(default_factory=list)
    job_ids: list[int] = Field(default_factory=list)
    skill_ids: list[int] = Field(default_factory=list)
    certification_ids: list[int] = Field(default_factory=list)

    @field_validator("title", "url", "summary", "notes", mode="before")
    @classmethod
    def _clean_text(cls, value: Any) -> Any:
        if isinstance(value, str):
            return clean_optional_str(value)
        return value


class ResourceUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=240)
    resource_type: ResourceType | None = None
    cost_classification: CostClassification | None = None
    summary: str | None = Field(default=None, max_length=1500)
    notes: str | None = Field(default=None, max_length=4000)
    tags: list[str] | None = None
    status: ResourceStatus | None = None
    is_archived: bool | None = None


class ResourceLinkRequest(BaseModel):
    company_ids: list[int] = Field(default_factory=list)
    job_ids: list[int] = Field(default_factory=list)
    skill_ids: list[int] = Field(default_factory=list)
    certification_ids: list[int] = Field(default_factory=list)
    relevance_note: str | None = Field(default=None, max_length=500)


class ResourceFileUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=200)
    content_base64: str = Field(..., min_length=1)
    mime_type: str | None = Field(default=None, max_length=120)
    title: str | None = Field(default=None, max_length=240)
    resource_type: ResourceType = "file"
    cost_classification: CostClassification = "free"
    summary: str | None = Field(default=None, max_length=1500)
    notes: str | None = Field(default=None, max_length=4000)
    company_id: int | None = Field(default=None, ge=1)
    job_id: int | None = Field(default=None, ge=1)
    skill_id: int | None = Field(default=None, ge=1)


class ResourceCompanyLinkInfo(BaseModel):
    company_id: int
    company_name: str
    company_slug: str
    relevance_note: str | None = None
    is_pinned: bool = False
    sync_to_workspace: bool = True


class ResourceFileInfo(BaseModel):
    id: int
    original_filename: str
    safe_filename: str
    relative_path: str
    file_extension: str
    mime_type: str | None = None
    size_bytes: int
    sha256: str
    uploaded_at: str


class ResourceResponse(BaseModel):
    id: int
    title: str
    resource_type: ResourceType
    url: str | None = None
    canonical_url: str | None = None
    local_rel_path: str | None = None
    cost_classification: CostClassification
    source_origin: SourceOrigin
    summary: str | None = None
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    status: ResourceStatus
    is_archived: bool
    content_sha256: str | None = None
    deduplicated_existing: bool = False
    linked_companies: list[ResourceCompanyLinkInfo] = Field(default_factory=list)
    linked_job_ids: list[int] = Field(default_factory=list)
    linked_skill_ids: list[int] = Field(default_factory=list)
    linked_certification_ids: list[int] = Field(default_factory=list)
    files: list[ResourceFileInfo] = Field(default_factory=list)
    created_at: str
    updated_at: str


class ResourceSuggestionResponse(BaseModel):
    id: int
    company_id: int
    research_source_id: int | None = None
    title: str
    url: str
    canonical_url: str
    suggested_type: str
    cost_classification: CostClassification
    reason: str | None = None
    status: Literal["pending", "approved", "rejected"]
    approved_resource_id: int | None = None
    created_at: str
    reviewed_at: str | None = None


class ResourceSuggestionReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    cost_classification: CostClassification | None = None
    title: str | None = Field(default=None, min_length=2, max_length=240)
    resource_type: ResourceType | None = None


class WorkspaceSyncRequest(BaseModel):
    mode: SyncMode = "apply"
    conflict_policy: ConflictPolicy = "preserve_local"


class WorkspaceSyncItemStatus(BaseModel):
    id: int | None = None
    relative_path: str
    origin_kind: str
    item_status: str
    written_sha256: str | None = None
    disk_sha256: str | None = None
    last_synced_at: str | None = None


class WorkspaceSyncPlanAction(BaseModel):
    relative_path: str
    action: Literal["create", "update", "unchanged", "conflict_preserved", "discovered_untracked", "preserved_deleted_db"]
    reason: str


class WorkspaceSyncReportResponse(BaseModel):
    id: int | None = None
    company_id: int
    company_name: str
    company_slug: str
    agent_run_id: int | None = None
    sync_mode: SyncMode
    status: str
    manifest_rel_path: str
    index_rel_path: str
    manifest_sha256: str | None = None
    index_sha256: str | None = None
    files_created: int
    files_updated: int
    conflicts_detected: int
    orphaned_files_detected: int
    errors_count: int
    actions: list[WorkspaceSyncPlanAction] = Field(default_factory=list)
    discovered_files: list[WorkspaceSyncItemStatus] = Field(default_factory=list)
    conflicts: list[WorkspaceSyncItemStatus] = Field(default_factory=list)
    started_at: str
    completed_at: str | None = None


class ImportLocalWorkspaceFileRequest(BaseModel):
    relative_path: str = Field(..., min_length=3, max_length=400)
    title: str | None = Field(default=None, max_length=240)
    resource_type: ResourceType = "note"
    cost_classification: CostClassification = "free"
    notes: str | None = Field(default=None, max_length=2000)


class SyncAllWorkspacesResponse(BaseModel):
    total_companies: int
    succeeded: int
    conflicts_total: int
    reports: list[WorkspaceSyncReportResponse] = Field(default_factory=list)
