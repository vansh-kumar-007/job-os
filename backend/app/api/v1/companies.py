"""Company Record CRUD, Normalized Match Check, and Workspace Sync under /api/v1/companies."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.db import DatabaseManager
from app.schemas.companies import (
    CompanyCreate,
    CompanyDetailResponse,
    CompanyMatchCheckResponse,
    CompanyPriority,
    CompanyResponse,
    CompanyUpdate,
    WorkspaceStatus,
)
from app.schemas.search import PaginatedResponse
from app.services.companies_service import (
    browse_companies,
    check_company_matches,
    create_company,
    delete_company,
    get_company_detail,
    list_companies,
    sync_company_workspace,
    update_company,
)
from app.services.vault import WorkspaceVaultManager

router = APIRouter(prefix="/companies", tags=["companies"])


@router.get("/match", response_model=CompanyMatchCheckResponse)
def check_existing_company_match(
    request: Request,
    name: str = Query(..., min_length=1, max_length=200),
) -> CompanyMatchCheckResponse:
    """Check case-insensitive and punctuation-normalized duplicate company matches."""
    db: DatabaseManager = request.app.state.db
    return check_company_matches(db, name)


@router.get("/browse", response_model=PaginatedResponse[CompanyResponse])
def browse_companies_endpoint(
    request: Request,
    q: str | None = Query(default=None),
    priority: CompanyPriority | None = Query(default=None),
    workspace_status: WorkspaceStatus | None = Query(default=None),
    industry: str | None = Query(default=None),
    location: str | None = Query(default=None),
    sort_by: str = Query(default="priority"),
    sort_order: str = Query(default="asc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[CompanyResponse]:
    """Paginated, filtered, and allowlist-sorted company listing."""
    db: DatabaseManager = request.app.state.db
    return browse_companies(
        db,
        query=q,
        priority=priority,
        workspace_status=workspace_status,
        industry=industry,
        location=location,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[CompanyResponse])
def read_companies(
    request: Request,
    q: str | None = Query(default=None),
    priority: CompanyPriority | None = Query(default=None),
    workspace_status: WorkspaceStatus | None = Query(default=None),
    industry: str | None = Query(default=None),
    location: str | None = Query(default=None),
    sort_by: str = Query(default="priority"),
    sort_order: str = Query(default="asc"),
) -> list[CompanyResponse]:
    """List saved company records."""
    db: DatabaseManager = request.app.state.db
    return list_companies(
        db,
        query=q,
        priority=priority,
        workspace_status=workspace_status,
        industry=industry,
        location=location,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post("", response_model=CompanyDetailResponse, status_code=status.HTTP_201_CREATED)
def add_company(payload: CompanyCreate, request: Request) -> CompanyDetailResponse:
    """Create a company record and automatically generate its workspace folder tree."""
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager | None = getattr(request.app.state, "vault", None)
    return create_company(db, vault, payload)


@router.get("/{company_id}", response_model=CompanyDetailResponse)
def read_company_detail(company_id: int, request: Request) -> CompanyDetailResponse:
    """Return company details alongside live subfolder status and linked jobs."""
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager | None = getattr(request.app.state, "vault", None)
    return get_company_detail(db, vault, company_id)


@router.patch("/{company_id}", response_model=CompanyDetailResponse)
def edit_company(
    company_id: int, payload: CompanyUpdate, request: Request
) -> CompanyDetailResponse:
    """Update editable company metadata."""
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager | None = getattr(request.app.state, "vault", None)
    return update_company(db, vault, company_id, payload)


@router.post("/{company_id}/workspace/sync", response_model=CompanyDetailResponse)
def retry_workspace_sync(company_id: int, request: Request) -> CompanyDetailResponse:
    """Retry/repair company workspace folder creation and export pending job JDs."""
    db: DatabaseManager = request.app.state.db
    vault: WorkspaceVaultManager | None = getattr(request.app.state, "vault", None)
    return sync_company_workspace(db, vault, company_id)


@router.delete("/{company_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_company(company_id: int, request: Request) -> Response:
    """Delete a company DB record while preserving disk workspace files."""
    db: DatabaseManager = request.app.state.db
    delete_company(db, company_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
