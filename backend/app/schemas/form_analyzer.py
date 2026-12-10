"""Pydantic v2 schemas for P11.01 Strictly Read-Only Playwright ATS Form Analyzer."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ATSPlatformChoice = Literal["greenhouse", "lever", "ashby", "unknown"]
ConfidenceChoice = Literal["high", "medium", "low", "none"]
MappingStatusChoice = Literal[
    "high_confidence",
    "medium_confidence",
    "low_confidence",
    "unmapped",
    "requires_user_confirmation",
]
UserMappingDecisionChoice = Literal[
    "pending",
    "confirmed",
    "corrected",
    "rejected",
    "manual_fill_required",
]
AnalysisRunStatusChoice = Literal[
    "running",
    "succeeded",
    "partial",
    "unsupported",
    "login_required",
    "blocked_ssrf",
    "blocked_captcha",
    "browser_unavailable",
    "failed",
    "cancelled",
]


class BrowserAvailabilityResponse(BaseModel):
    playwright_installed: bool
    playwright_version: str | None = None
    playwright_browsers_path: str | None = None
    cached_chromium_available: bool
    chrome_path: str | None = None
    edge_path: str | None = None
    preferred_engine: str | None = None
    is_ready: bool
    missing_prerequisite: str | None = None
    manual_setup_hint: str | None = None


class FormAnalyzeTargetPreviewResponse(BaseModel):
    job_id: int | None = None
    application_id: int | None = None
    job_title: str | None = None
    company_name: str | None = None
    candidate_urls: list[dict[str, str]] = Field(default_factory=list)
    recommended_url: str | None = None
    recommended_url_redacted: str | None = None
    hinted_platform: ATSPlatformChoice = "unknown"
    browser_availability: BrowserAvailabilityResponse
    read_only_notice: str = (
        "Strictly READ-ONLY inspection: P11.01 never fills fields, uploads files, clicks Next/Submit, "
        "saves cookies/credentials, or submits applications."
    )


class FormAnalyzeRequest(BaseModel):
    job_id: int | None = Field(default=None, ge=1)
    application_id: int | None = Field(default=None, ge=1)
    target_url: str | None = Field(default=None, min_length=8, max_length=2000)
    confirm_target_navigation: bool = False

    @field_validator("target_url")
    @classmethod
    def _clean_url(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class FormFieldMappingResponse(BaseModel):
    id: int
    snapshot_id: int
    field_id: int
    suggested_source_entity: str | None = None
    suggested_source_field: str | None = None
    suggested_source_record_id: int | None = None
    suggested_source_label: str | None = None
    preview_value_hint: str | None = None
    mapping_status: MappingStatusChoice
    mapping_reason: str
    requires_manual_confirmation: bool
    is_sensitive_field: bool
    user_decision: UserMappingDecisionChoice
    user_source_entity: str | None = None
    user_source_field: str | None = None
    user_source_record_id: int | None = None
    user_override_note: str | None = None
    reviewed_at: str | None = None
    created_at: str
    updated_at: str


class FormFieldResponse(BaseModel):
    id: int
    snapshot_id: int
    field_order: int
    stable_field_key: str
    canonical_field_type: str
    field_group: str
    label: str
    section_heading: str | None = None
    control_type: str
    required_status: Literal["required", "optional", "uncertain"]
    is_visible: bool
    is_multi_select: bool
    is_embedded_frame: bool
    conditional_visibility_hint: str | None = None
    placeholder: str | None = None
    aria_label: str | None = None
    aria_description: str | None = None
    min_length: int | None = None
    max_length: int | None = None
    numeric_min: float | None = None
    numeric_max: float | None = None
    validation_pattern: str | None = None
    accepted_file_types: list[str] = Field(default_factory=list)
    file_max_size_hint: str | None = None
    option_labels: list[str] = Field(default_factory=list)
    platform_metadata: dict[str, Any] = Field(default_factory=dict)
    extraction_confidence: Literal["high", "medium", "low"]
    warnings: list[str] = Field(default_factory=list)
    requires_manual_review: bool
    mapping: FormFieldMappingResponse | None = None


class FormSnapshotDiffResponse(BaseModel):
    parent_snapshot_id: int
    parent_version: int
    schema_changed: bool
    added_fields: list[dict[str, str]] = Field(default_factory=list)
    removed_fields: list[dict[str, str]] = Field(default_factory=list)
    label_changes: list[dict[str, Any]] = Field(default_factory=list)
    required_changes: list[dict[str, Any]] = Field(default_factory=list)
    option_changes: list[dict[str, Any]] = Field(default_factory=list)
    validation_changes: list[dict[str, Any]] = Field(default_factory=list)


class FormAnalysisSnapshotSummaryResponse(BaseModel):
    id: int
    run_id: int
    job_id: int | None = None
    application_id: int | None = None
    parent_snapshot_id: int | None = None
    snapshot_version: int
    platform: ATSPlatformChoice
    platform_confidence: ConfidenceChoice
    is_supported: bool
    requires_manual_inspection: bool
    target_origin: str
    target_url_redacted: str
    detected_step_label: str | None = None
    has_uninspected_steps: bool
    schema_sha256: str
    analyzer_version: str
    review_status: Literal["unreviewed", "reviewed", "superseded"]
    is_stale: bool
    stale_reason: str | None = None
    total_fields: int
    required_fields_count: int
    optional_fields_count: int
    uncertain_required_count: int
    unmapped_fields_count: int
    requires_confirmation_count: int
    required_file_uploads_count: int
    unsupported_controls_count: int
    created_at: str
    updated_at: str


class FormAnalysisSnapshotDetailResponse(FormAnalysisSnapshotSummaryResponse):
    detected_step_index: int | None = None
    estimated_total_steps: int | None = None
    uninspected_step_notes: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    detection_evidence: list[str] = Field(default_factory=list)
    summary_groups: dict[str, int] = Field(default_factory=dict)
    diff_from_parent: FormSnapshotDiffResponse | None = None
    fields: list[FormFieldResponse] = Field(default_factory=list)
    audit_logs: list[dict[str, Any]] = Field(default_factory=list)
    read_only_notice: str = (
        "Strictly READ-ONLY inspection snapshot. Suggestion mappings never populate, upload, or submit forms."
    )


class FormAnalysisRunResponse(BaseModel):
    id: int
    job_id: int | None = None
    application_id: int | None = None
    requested_url_redacted: str
    requested_origin: str | None = None
    resolved_url_redacted: str | None = None
    resolved_origin: str | None = None
    status: AnalysisRunStatusChoice
    detected_platform: ATSPlatformChoice
    platform_confidence: ConfidenceChoice
    is_supported: bool
    requires_manual_inspection: bool
    detection_evidence: list[str] = Field(default_factory=list)
    browser_engine: str | None = None
    playwright_version: str | None = None
    blocked_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    started_at: str
    completed_at: str | None = None
    duration_ms: int | None = None


class FormAnalyzeActionResponse(BaseModel):
    run: FormAnalysisRunResponse
    snapshot: FormAnalysisSnapshotDetailResponse | None = None
    notice: str


class FormFieldMappingUpdateRequest(BaseModel):
    user_decision: UserMappingDecisionChoice
    user_source_entity: str | None = Field(default=None, max_length=80)
    user_source_field: str | None = Field(default=None, max_length=120)
    user_source_record_id: int | None = Field(default=None, ge=1)
    user_override_note: str | None = Field(default=None, max_length=500)


class FormSnapshotReviewRequest(BaseModel):
    review_status: Literal["reviewed"] = "reviewed"
    note: str | None = Field(default=None, max_length=500)


class FormAnalyzerWorkspaceResponse(BaseModel):
    browser_availability: BrowserAvailabilityResponse
    target_preview: FormAnalyzeTargetPreviewResponse | None = None
    runs: list[FormAnalysisRunResponse] = Field(default_factory=list)
    snapshots: list[FormAnalysisSnapshotSummaryResponse] = Field(default_factory=list)
    latest_snapshot: FormAnalysisSnapshotDetailResponse | None = None
    candidate_mapping_sources: list[dict[str, Any]] = Field(default_factory=list)
