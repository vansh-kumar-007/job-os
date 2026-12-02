"""API endpoints for P6.04 Global Resource Manager & Bidirectional Company Workspace Sync."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, status

from app.schemas.agents import AgentRunCreateRequest
from app.schemas.resources import (
    ImportLocalWorkspaceFileRequest,
    ResourceCreateRequest,
    ResourceFileUploadRequest,
    ResourceLinkRequest,
    ResourceResponse,
    ResourceSuggestionResponse,
    ResourceSuggestionReviewRequest,
    ResourceUpdateRequest,
    SyncAllWorkspacesResponse,
    WorkspaceSyncReportResponse,
    WorkspaceSyncRequest,
)
from app.services import resources_service

router = APIRouter(tags=["resources"])


@router.get("/resources", response_model=list[ResourceResponse])
def list_resources_endpoint(
    request: Request,
    company_id: int | None = Query(default=None, ge=1),
    job_id: int | None = Query(default=None, ge=1),
    skill_id: int | None = Query(default=None, ge=1),
    certification_id: int | None = Query(default=None, ge=1),
    resource_type: str | None = Query(default=None),
    cost_classification: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str | None = Query(default=None),
    include_archived: bool = False,
) -> list[ResourceResponse]:
    """List global resources filterable by company, job, skill, certification, type & cost tier."""
    return resources_service.list_resources(
        request.app.state.db,
        company_id=company_id,
        job_id=job_id,
        skill_id=skill_id,
        certification_id=certification_id,
        resource_type=resource_type,
        cost_classification=cost_classification,
        status=status_filter,
        q=q,
        include_archived=include_archived,
    )


@router.post("/resources", response_model=ResourceResponse, status_code=status.HTTP_201_CREATED)
def create_resource_endpoint(
    payload: ResourceCreateRequest, request: Request
) -> ResourceResponse:
    """Create a resource (deduplicating canonical URLs cleanly across multi-entity links)."""
    return resources_service.create_resource(request.app.state.db, payload)


@router.post("/resources/upload", response_model=ResourceResponse, status_code=status.HTTP_201_CREATED)
def upload_resource_file_endpoint(
    payload: ResourceFileUploadRequest, request: Request
) -> ResourceResponse:
    """Safely validate & store a local study/prep file inside JOBOS_DATA_DIR with SHA-256 tracking."""
    return resources_service.upload_resource_file(
        request.app.state.db, request.app.state.vault, payload
    )


@router.patch("/resources/{resource_id}", response_model=ResourceResponse)
def update_resource_endpoint(
    resource_id: int, payload: ResourceUpdateRequest, request: Request
) -> ResourceResponse:
    """Update resource metadata, cost classification, notes, or status."""
    return resources_service.update_resource(request.app.state.db, resource_id, payload)


@router.post("/resources/{resource_id}/link", response_model=ResourceResponse)
def link_resource_endpoint(
    resource_id: int, payload: ResourceLinkRequest, request: Request
) -> ResourceResponse:
    """Link an existing resource to additional companies, jobs, skills, or certifications."""
    return resources_service.link_resource_entities(request.app.state.db, resource_id, payload)


@router.delete("/resources/{resource_id}")
def delete_resource_endpoint(resource_id: int, request: Request) -> dict:
    """Remove resource from SQLite index without ever deleting real files from disk."""
    return resources_service.delete_resource_db_only(request.app.state.db, resource_id)


@router.post("/companies/sync-all", response_model=SyncAllWorkspacesResponse)
def sync_all_workspaces_endpoint(
    payload: WorkspaceSyncRequest, request: Request
) -> SyncAllWorkspacesResponse:
    """Synchronize 06_Resources/ across all registered company workspaces safely."""
    return resources_service.sync_all_company_workspaces(
        request.app.state.db,
        request.app.state.vault,
        mode=payload.mode,
        conflict_policy=payload.conflict_policy,
    )


@router.post("/companies/{company_id}/resources/collect-suggestions", response_model=list[ResourceSuggestionResponse])
def collect_company_resource_suggestions_endpoint(
    company_id: int, request: Request
) -> list[ResourceSuggestionResponse]:
    """Collect discovered links from company research into a pending review queue via orchestrator."""
    orch = request.app.state.orchestrator
    orch.submit_run(
        AgentRunCreateRequest(
            task_id="resource_manager.suggest_resources",
            payload={"company_id": company_id},
            execution_mode="sync",
        )
    )
    return resources_service.list_resource_suggestions(request.app.state.db, company_id)


@router.get("/companies/{company_id}/resources/suggestions", response_model=list[ResourceSuggestionResponse])
def list_company_resource_suggestions_endpoint(
    company_id: int, request: Request
) -> list[ResourceSuggestionResponse]:
    """List pending and reviewed research resource suggestions for a company."""
    return resources_service.list_resource_suggestions(request.app.state.db, company_id)


@router.post("/resources/suggestions/{suggestion_id}/review")
def review_resource_suggestion_endpoint(
    suggestion_id: int, payload: ResourceSuggestionReviewRequest, request: Request
) -> dict:
    """Approve or reject a staged company resource suggestion cleanly."""
    return resources_service.review_resource_suggestion(
        request.app.state.db, suggestion_id, payload
    )


@router.post("/companies/{company_id}/workspace-sync", response_model=WorkspaceSyncReportResponse)
def sync_company_workspace_endpoint(
    company_id: int, payload: WorkspaceSyncRequest, request: Request
) -> WorkspaceSyncReportResponse:
    """Preview or apply bidirectional SHA-256-guarded sync for a company's 06_Resources workspace."""
    if payload.mode == "apply":
        orch = request.app.state.orchestrator
        run_detail = orch.submit_run(
            AgentRunCreateRequest(
                task_id="resource_manager.sync_company_workspace",
                payload={"company_id": company_id, **payload.model_dump()},
                execution_mode="sync",
            )
        )
        if run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
            return WorkspaceSyncReportResponse(**run_detail.result_payload["data"])
    return resources_service.sync_company_workspace(
        request.app.state.db,
        request.app.state.vault,
        company_id,
        mode=payload.mode,
        conflict_policy=payload.conflict_policy,
    )


@router.post("/companies/{company_id}/workspace-sync/import-file", response_model=ResourceResponse)
def import_local_workspace_file_endpoint(
    company_id: int, payload: ImportLocalWorkspaceFileRequest, request: Request
) -> ResourceResponse:
    """Import an untracked user file discovered inside Companies/<Slug>/06_Resources/ into SQLite."""
    return resources_service.import_local_workspace_file(
        request.app.state.db, request.app.state.vault, company_id, payload
    )
