"""P12.03 Pydantic v2 schemas for Backup/Restore Drill, CSV/JSON Export, Security Audit & Release Verification."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

BackupTriggerMode = Literal["manual", "cli_scheduled", "pre_restore"]
BackupStatusChoice = Literal["in_progress", "verified", "failed", "incomplete"]
RestoreModeChoice = Literal["staging_drill", "new_directory", "active_replacement"]
ExportFormatChoice = Literal["csv_bundle", "json"]

EXPORT_ENTITY_CHOICES: tuple[str, ...] = (
    "profile_and_education",
    "skills_and_evidence",
    "companies_and_jobs",
    "applications_and_history",
    "follow_ups",
    "contacts_and_interactions",
    "resume_metadata",
    "learning_and_assessments",
    "mock_interviews",
    "project_deep_dives",
    "outreach_drafts",
    "submission_verifications",
)


class BackupPolicyConfig(BaseModel):
    frequency: Literal["manual_only", "daily", "weekly"] = "daily"
    retention_count: int = Field(default=5, ge=1, le=50)
    retention_days: int = Field(default=30, ge=1, le=365)
    min_free_disk_mb: int = Field(default=100, ge=10, le=50000)


class BackupPolicyUpdateRequest(BaseModel):
    frequency: Literal["manual_only", "daily", "weekly"] | None = None
    retention_count: int | None = Field(default=None, ge=1, le=50)
    retention_days: int | None = Field(default=None, ge=1, le=365)
    min_free_disk_mb: int | None = Field(default=None, ge=10, le=50000)


class BackupCreateRequest(BaseModel):
    trigger_mode: BackupTriggerMode = "manual"
    apply_retention: bool = True


class BackupRunResponse(BaseModel):
    id: int
    backup_id: str
    trigger_mode: BackupTriggerMode
    status: BackupStatusChoice
    backup_rel_path: str
    schema_version: str
    migration_version: str
    db_sha256: str | None = None
    db_integrity_result: str | None = None
    included_artifact_count: int = 0
    total_size_bytes: int = 0
    manifest_rel_path: str | None = None
    manifest_sha256: str | None = None
    missing_files: list[str] = Field(default_factory=list)
    excluded_categories: list[str] = Field(default_factory=list)
    disk_free_bytes: int = 0
    error_message: str | None = None
    created_at: str
    completed_at: str | None = None


class RestoreRequest(BaseModel):
    backup_id: str = Field(..., min_length=4, max_length=120)
    restore_mode: RestoreModeChoice = "staging_drill"
    target_new_dir: str | None = Field(default=None, max_length=250)
    confirm_destructive_replacement: bool = False
    confirmation_phrase: str | None = Field(default=None, max_length=100)

    @field_validator("target_new_dir", "confirmation_phrase")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class RestoreDrillResponse(BaseModel):
    id: int
    backup_run_id: int | None = None
    backup_id_ref: str
    restore_mode: RestoreModeChoice
    target_dir_label: str
    status: Literal["staged_verified", "failed", "activated", "rolled_back"]
    manifest_verified: bool
    db_integrity_ok: bool
    fk_check_ok: bool
    artifact_hashes_matched: int
    total_artifacts_checked: int
    missing_or_mismatched: list[str] = Field(default_factory=list)
    report: dict[str, Any] = Field(default_factory=dict)
    user_confirmed: bool
    pre_restore_backup_id: str | None = None
    created_at: str


class ExportRequest(BaseModel):
    export_format: ExportFormatChoice = "json"
    entities: list[str] = Field(default_factory=lambda: list(EXPORT_ENTITY_CHOICES))
    date_from: str | None = None
    date_to: str | None = None
    include_private_notes: bool = False
    confirm_pii_export: bool = False
    output_filename_prefix: str | None = Field(default=None, max_length=80)
    preview_only: bool = False

    @field_validator("output_filename_prefix")
    @classmethod
    def _clean_pref(cls, v: str | None) -> str | None:
        return clean_optional_str(v)


class ExportPreviewOrResultResponse(BaseModel):
    id: int | None = None
    preview_only: bool
    export_format: ExportFormatChoice
    selected_entities: list[str] = Field(default_factory=list)
    date_from: str | None = None
    date_to: str | None = None
    include_private_notes: bool
    pii_confirmed: bool
    pii_warning: str
    non_recoverable_notice: str
    excluded_sensitive_categories: list[str] = Field(default_factory=list)
    record_counts: dict[str, int] = Field(default_factory=dict)
    output_rel_path: str | None = None
    bundle_sha256: str | None = None
    warnings: list[str] = Field(default_factory=list)
    created_at: str | None = None


class SecurityFindingItem(BaseModel):
    finding_key: str
    title: str
    severity: Literal["critical", "high", "medium", "low", "informational"]
    affected_component: str
    evidence_ref: str
    impact: str
    validation_method: str
    remediation: str
    status: Literal["pass_verified", "finding_open", "manual_review_needed", "out_of_scope"]


class SecurityAuditRunResponse(BaseModel):
    id: int
    audit_version: str
    status: Literal["completed", "completed_with_findings"]
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    info_count: int
    disclaimer: str
    findings: list[SecurityFindingItem] = Field(default_factory=list)
    created_at: str


class ReleaseCheckItem(BaseModel):
    check_key: str
    category: Literal["environment", "database", "backend", "frontend", "workflow", "manual_gate"]
    title: str
    status: Literal["passed", "failed", "blocked", "not_run", "manual_verification_required"]
    details: str


class ReleaseVerificationRunResponse(BaseModel):
    id: int
    app_version: str
    migration_version: str
    overall_status: Literal["passed", "passed_with_manual_notes", "failed", "blocked"]
    passed_count: int
    failed_count: int
    blocked_count: int
    not_run_count: int
    manual_required_count: int
    checks: list[ReleaseCheckItem] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)
    created_at: str


class SystemHardeningWorkspaceResponse(BaseModel):
    backup_policy: BackupPolicyConfig
    last_verified_backup_at: str | None = None
    scheduler_command: str
    backups: list[BackupRunResponse] = Field(default_factory=list)
    restore_drills: list[RestoreDrillResponse] = Field(default_factory=list)
    exports: list[ExportPreviewOrResultResponse] = Field(default_factory=list)
    latest_security_audit: SecurityAuditRunResponse | None = None
    latest_release_verification: ReleaseVerificationRunResponse | None = None
