"""API endpoints for P5.02 GitHub REST API Discovery, Repository Inventory & Shallow Clones."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.github import (
    GitHubAccountResponse,
    GitHubBulkSelectRequest,
    GitHubCloneRequest,
    GitHubDiscoverRequest,
    GitHubDiscoveryResultResponse,
    GitHubRepositoryResponse,
    GitHubRepositoryUpdateRequest,
    GitHubScanRunResponse,
)
from app.services import github_service

router = APIRouter(prefix="/github", tags=["github"])


@router.get("/account", response_model=GitHubAccountResponse)
def get_github_account_endpoint(request: Request) -> GitHubAccountResponse:
    """Return configured/connected GitHub account telemetry without exposing any tokens."""
    return github_service.get_account_status(request.app.state.db, settings=request.app.state.settings)


@router.post("/account/discover", response_model=GitHubDiscoveryResultResponse)
def discover_github_repos_endpoint(
    request: Request,
    payload: GitHubDiscoverRequest | None = None,
) -> GitHubDiscoveryResultResponse:
    """Discover public repositories for the configured GitHub username via read-only REST API."""
    req = payload or GitHubDiscoverRequest()
    return github_service.discover_github_repositories(
        request.app.state.db, req, settings=request.app.state.settings
    )


@router.get("/repositories", response_model=list[GitHubRepositoryResponse])
def list_github_repositories_endpoint(
    request: Request,
    include_forks: bool = Query(default=True),
    include_archived: bool = Query(default=True),
    include_excluded: bool = Query(default=True),
    category: str | None = Query(default=None),
    cloned_only: bool = Query(default=False),
) -> list[GitHubRepositoryResponse]:
    """List discovered GitHub repositories and check on-disk clone health."""
    return github_service.list_repositories(
        request.app.state.db,
        vault=request.app.state.vault,
        include_forks=include_forks,
        include_archived=include_archived,
        include_excluded=include_excluded,
        category=category,
        cloned_only=cloned_only,
    )


@router.patch("/repositories/{repo_id}", response_model=GitHubRepositoryResponse)
def update_github_repository_endpoint(
    repo_id: int, payload: GitHubRepositoryUpdateRequest, request: Request
) -> GitHubRepositoryResponse:
    """Update selection, importance, exclusion, or manual category override."""
    return github_service.update_repository(request.app.state.db, repo_id, payload)


@router.post("/repositories/bulk-select", response_model=list[GitHubRepositoryResponse])
def bulk_select_repositories_endpoint(
    payload: GitHubBulkSelectRequest, request: Request
) -> list[GitHubRepositoryResponse]:
    """Bulk update selection, exclusion, or importance flags across multiple repositories."""
    return github_service.bulk_select_repositories(request.app.state.db, payload)


@router.post("/repositories/{repo_id}/refresh-meta", response_model=GitHubRepositoryResponse)
def refresh_repo_metadata_endpoint(
    repo_id: int, request: Request
) -> GitHubRepositoryResponse:
    """Fetch language bytes and recent commit summaries from GitHub REST API cleanly."""
    return github_service.refresh_repository_metadata(
        request.app.state.db, repo_id, settings=request.app.state.settings
    )


@router.post("/repositories/{repo_id}/clone", response_model=GitHubRepositoryResponse)
def clone_or_update_repo_endpoint(
    repo_id: int,
    request: Request,
    payload: GitHubCloneRequest | None = None,
) -> GitHubRepositoryResponse:
    """Create or safely fast-forward update a depth=1 shallow local clone."""
    req = payload or GitHubCloneRequest()
    return github_service.clone_or_update_repository(
        request.app.state.db,
        request.app.state.vault,
        repo_id,
        max_repo_size_kb=req.max_repo_size_kb,
    )


@router.delete("/repositories/{repo_id}/clone", response_model=GitHubRepositoryResponse)
def remove_repo_clone_endpoint(repo_id: int, request: Request) -> GitHubRepositoryResponse:
    """Delete local shallow clone files inside Career_Vault/GitHub_Projects cleanly."""
    return github_service.remove_managed_clone(
        request.app.state.db, request.app.state.vault, repo_id
    )


@router.post("/clones/sync-selected", response_model=list[GitHubRepositoryResponse])
def sync_selected_clones_endpoint(
    request: Request,
    payload: GitHubCloneRequest | None = None,
) -> list[GitHubRepositoryResponse]:
    """Clone or fast-forward update all selected non-excluded repositories."""
    req = payload or GitHubCloneRequest()
    return github_service.sync_selected_clones(
        request.app.state.db,
        request.app.state.vault,
        max_repo_size_kb=req.max_repo_size_kb,
    )


@router.get("/runs", response_model=list[GitHubScanRunResponse])
def list_github_runs_endpoint(
    request: Request, limit: int = Query(default=50, ge=1, le=200)
) -> list[GitHubScanRunResponse]:
    """Inspect recent GitHub API discovery and shallow clone audit runs."""
    return github_service.list_scan_runs(request.app.state.db, limit=limit)
