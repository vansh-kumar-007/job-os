"""Pydantic schemas for P5.03 Static Project Code Analysis, README Claims & Skill Confirmation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

ClaimType = Literal["technology", "feature", "architecture", "deployment", "performance", "testing"]
ClaimVerificationStatus = Literal[
    "supported_by_code",
    "partially_supported",
    "no_evidence_found",
    "potentially_inconsistent",
    "requires_manual_review",
]
OwnershipType = Literal[
    "sole_author",
    "primary_maintainer",
    "contributor",
    "team_project",
    "unconfirmed",
]
CompletionStatus = Literal["completed", "in_progress", "prototype", "archived", "unknown"]


class ProjectLanguageStatsResponse(BaseModel):
    language: str
    file_count: int
    byte_count: int
    loc_count: int
    pct: float


class ProjectDependencyResponse(BaseModel):
    id: int
    name: str
    canonical_name: str
    version_spec: str | None = None
    scope: Literal["runtime", "dev", "optional"]
    package_manager: str
    manifest_rel_path: str
    used_in_code: bool
    import_evidence: list[str] = Field(default_factory=list)


class ProjectTestEvidenceResponse(BaseModel):
    id: int
    framework: str
    category: str
    file_rel_path: str
    execution_status: str


class ProjectReadmeClaimResponse(BaseModel):
    id: int
    claim_type: ClaimType
    section_name: str | None = None
    claim_text: str
    extracted_keywords: list[str] = Field(default_factory=list)
    verification_status: ClaimVerificationStatus
    confidence: Literal["high", "medium", "low"]
    evidence_summary: str
    evidence_refs: list[dict[str, Any]] = Field(default_factory=list)


class ProjectCodeEvidenceResponse(BaseModel):
    id: int
    evidence_type: str
    symbol_or_topic: str
    file_rel_path: str
    symbol_name: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    explanation: str
    confidence: Literal["high", "medium", "low"]


class ProjectCommitResponse(BaseModel):
    commit_sha: str
    commit_date: str | None = None
    author_name: str | None = None
    author_login: str | None = None
    message: str
    source: str
    is_shallow_history_only: bool


class ProjectSkillSuggestionResponse(BaseModel):
    id: int
    repository_id: int
    skill_id: int | None = None
    skill_name: str
    canonical_name: str
    detected_from: str
    evidence_excerpt: str | None = None
    evidence_file_path: str | None = None
    user_confirmed: bool
    skill_evidence_id: int | None = None
    confirmed_at: str | None = None


class ProjectSkillConfirmRequest(BaseModel):
    """Explicit user confirmation linking a static project skill to the Skills Matrix."""

    confirm: bool = True
    target_skill_id: int | None = Field(default=None, ge=1)


class ProjectContributionUpsert(BaseModel):
    """Manual user confirmation of personal role, ownership, and real features built."""

    ownership_type: OwnershipType = "sole_author"
    user_role: str | None = Field(default=None, max_length=160)
    personal_responsibilities: list[str] = Field(default_factory=list)
    implemented_features: list[str] = Field(default_factory=list)
    completion_status: CompletionStatus = "completed"
    verified_metrics_notes: str | None = Field(default=None, max_length=2000)

    @field_validator("user_role", "verified_metrics_notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class ProjectContributionResponse(ProjectContributionUpsert):
    id: int | None = None
    repository_id: int
    confirmed_at: str | None = None


class ProjectAnalysisSnapshotSummary(BaseModel):
    id: int
    repository_id: int
    snapshot_version: int
    commit_sha: str | None = None
    commit_date: str | None = None
    commit_message: str | None = None
    analyzer_version: str
    total_files: int
    total_loc: int
    primary_architecture: str | None = None
    detected_frameworks: list[str] = Field(default_factory=list)
    detected_databases: list[str] = Field(default_factory=list)
    entry_points: list[str] = Field(default_factory=list)
    api_endpoints_count: int = 0
    has_frontend: bool = False
    has_backend: bool = False
    has_docker: bool = False
    has_ci: bool = False
    test_status_note: str
    diff_from_previous: dict[str, Any] = Field(default_factory=dict)
    readme_present: bool = False
    readme_sha256: str | None = None
    overall_evidence_confidence: Literal["high", "medium", "low"]
    summary_text: str
    analyzed_at: str


class ProjectAnalysisReportResponse(BaseModel):
    """Full static code reality, dependencies, tests, commits & README verification bundle."""

    repository_id: int
    full_name: str
    snapshot: ProjectAnalysisSnapshotSummary | None = None
    history: list[ProjectAnalysisSnapshotSummary] = Field(default_factory=list)
    languages: list[ProjectLanguageStatsResponse] = Field(default_factory=list)
    dependencies: list[ProjectDependencyResponse] = Field(default_factory=list)
    test_evidence: list[ProjectTestEvidenceResponse] = Field(default_factory=list)
    readme_claims: list[ProjectReadmeClaimResponse] = Field(default_factory=list)
    code_evidence: list[ProjectCodeEvidenceResponse] = Field(default_factory=list)
    commits: list[ProjectCommitResponse] = Field(default_factory=list)
    skill_suggestions: list[ProjectSkillSuggestionResponse] = Field(default_factory=list)
    contribution: ProjectContributionResponse
