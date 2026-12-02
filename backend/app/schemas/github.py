"""Pydantic schemas for P5.02 GitHub REST Discovery, Inventory & Shallow Clone Manager."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.core.helpers import clean_optional_str

RepoCategory = Literal[
    "ai_ml",
    "llm_applied_ai",
    "backend",
    "frontend",
    "full_stack",
    "data_science",
    "automation",
    "developer_tools",
    "other",
]
CloneStatus = Literal[
    "not_cloned",
    "cloned",
    "updating",
    "dirty",
    "missing_on_disk",
    "error",
]


class GitHubAccountResponse(BaseModel):
    """GitHub profile connection status and latest API rate-limit telemetry."""

    id: int | None = None
    username: str
    profile_url: str
    avatar_url: str | None = None
    bio: str | None = None
    public_repos_count: int = 0
    followers_count: int = 0
    following_count: int = 0
    connection_status: Literal["connected", "rate_limited", "error", "disconnected"]
    auth_mode: Literal["public", "token_configured"]
    last_error: str | None = None
    last_rate_limit_limit: int | None = None
    last_rate_limit_remaining: int | None = None
    last_rate_limit_reset_at: str | None = None
    last_scan_at: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class GitHubDiscoverRequest(BaseModel):
    """Trigger public repository discovery from GitHub REST API (never writes to GitHub)."""

    username: str | None = Field(default=None, min_length=1, max_length=100)
    include_forks: bool = False
    include_archived: bool = False
    use_token_if_configured: bool = False
    max_pages: int = Field(default=5, ge=1, le=10)

    @field_validator("username")
    @classmethod
    def _clean_user(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class GitHubCloneRecordResponse(BaseModel):
    """Local shallow-clone state under Career_Vault/GitHub_Projects/."""

    id: int
    repository_id: int
    clone_rel_path: str
    clone_status: CloneStatus
    clone_depth: int
    shallow_branch: str | None = None
    head_commit_sha: str | None = None
    head_commit_date: str | None = None
    head_commit_message: str | None = None
    is_dirty_tree: bool = False
    disk_size_bytes: int = 0
    last_error: str | None = None
    cloned_at: str | None = None
    last_updated_at: str | None = None


class GitHubRepositoryResponse(BaseModel):
    """Discovered GitHub repository inventory entry + optional shallow clone state."""

    id: int
    account_id: int
    github_repo_id: int
    owner: str
    name: str
    full_name: str
    description: str | None = None
    html_url: str
    clone_url: str
    default_branch: str
    primary_language: str | None = None
    languages: dict[str, int] = Field(default_factory=dict)
    topics: list[str] = Field(default_factory=list)
    stars: int
    forks: int
    open_issues: int
    size_kb: int
    is_fork: bool
    is_archived: bool
    is_private: bool
    license_spdx: str | None = None
    license_name: str | None = None
    repo_created_at: str | None = None
    repo_updated_at: str | None = None
    pushed_at: str | None = None
    category: RepoCategory
    category_manual_override: bool
    selected_for_clone: bool
    excluded: bool
    important: bool
    recent_commits: list[dict[str, Any]] = Field(default_factory=list)
    last_discovered_at: str
    last_scanned_at: str | None = None
    last_analyzed_at: str | None = None
    clone: GitHubCloneRecordResponse | None = None


class GitHubRepositoryUpdateRequest(BaseModel):
    """Update selection flags or manual category override on a discovered repository."""

    category: RepoCategory | None = None
    selected_for_clone: bool | None = None
    excluded: bool | None = None
    important: bool | None = None


class GitHubBulkSelectRequest(BaseModel):
    """Bulk select, exclude, or flag repositories prior to cloning."""

    repository_ids: list[int] = Field(..., min_length=1, max_length=200)
    selected_for_clone: bool | None = None
    excluded: bool | None = None
    important: bool | None = None


class GitHubCloneRequest(BaseModel):
    """Explicit shallow clone / update options (with safety size & disk bounds)."""

    max_repo_size_kb: int = Field(default=250_000, ge=100, le=2_000_000)


class GitHubScanRunResponse(BaseModel):
    """Audit trail record of GitHub discovery, clone, or analysis runs."""

    id: int
    account_id: int | None = None
    repository_id: int | None = None
    run_kind: str
    status: str
    discovered_count: int
    cloned_count: int
    updated_count: int
    failed_count: int
    rate_limit_remaining: int | None = None
    rate_limit_reset_at: str | None = None
    error_summary: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    started_at: str
    finished_at: str | None = None


class GitHubDiscoveryResultResponse(BaseModel):
    """Result summary returned after running a read-only GitHub API repository sync."""

    account: GitHubAccountResponse
    run: GitHubScanRunResponse
    repositories: list[GitHubRepositoryResponse] = Field(default_factory=list)
