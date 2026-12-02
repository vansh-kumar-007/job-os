"""Official/Public ATS Board Connector endpoints under /api/v1/ats."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.db import DatabaseManager
from app.schemas.ats import (
    ATSIdentifierExtractRequest,
    ATSIdentifierExtractResponse,
    ATSPreviewResponse,
    ATSProviderChoice,
    ATSSourceCreate,
    ATSSourceResponse,
    ATSSourceUpdate,
    ATSSyncExecutionResponse,
    ATSSyncRequest,
    ATSSyncRunResponse,
    ATSTestConnectionRequest,
    ATSTestConnectionResponse,
)
from app.services.ats_service import (
    create_ats_source,
    delete_ats_source,
    extract_identifier_preview,
    list_ats_sources,
    list_ats_sync_runs,
    preview_ats_source,
    sync_ats_source,
    test_ats_connection,
    update_ats_source,
)

router = APIRouter(prefix="/ats", tags=["ats"])


@router.post("/extract-identifier", response_model=ATSIdentifierExtractResponse)
def extract_ats_identifier(
    payload: ATSIdentifierExtractRequest, request: Request
) -> ATSIdentifierExtractResponse:
    """Parse a pasted Greenhouse, Lever, or Ashby board URL or identifier."""
    db: DatabaseManager = request.app.state.db
    return extract_identifier_preview(db, payload)


@router.post("/test-connection", response_model=ATSTestConnectionResponse)
def test_ats_board_connection(
    payload: ATSTestConnectionRequest, request: Request
) -> ATSTestConnectionResponse:
    """Validate live connectivity and count public job postings on a board."""
    db: DatabaseManager = request.app.state.db
    return test_ats_connection(db, payload)


@router.get("/sources", response_model=list[ATSSourceResponse])
def read_ats_sources(
    request: Request,
    company_id: int | None = Query(default=None, ge=1),
    provider: ATSProviderChoice | None = Query(default=None),
    enabled: bool | None = Query(default=None),
) -> list[ATSSourceResponse]:
    """List registered ATS job board sources."""
    db: DatabaseManager = request.app.state.db
    return list_ats_sources(db, company_id=company_id, provider=provider, enabled=enabled)


@router.post("/sources", response_model=ATSSourceResponse, status_code=status.HTTP_201_CREATED)
def register_ats_source(payload: ATSSourceCreate, request: Request) -> ATSSourceResponse:
    """Register an official public ATS board attached to a company workspace."""
    db: DatabaseManager = request.app.state.db
    vault = getattr(request.app.state, "vault", None)
    return create_ats_source(db, vault, payload)


@router.patch("/sources/{source_id}", response_model=ATSSourceResponse)
def edit_ats_source(
    source_id: int, payload: ATSSourceUpdate, request: Request
) -> ATSSourceResponse:
    """Enable/disable or update metadata on a registered ATS board source."""
    db: DatabaseManager = request.app.state.db
    return update_ats_source(db, source_id, payload)


@router.delete("/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_ats_source(source_id: int, request: Request) -> Response:
    """Remove an ATS board registration without deleting imported jobs or workspace files."""
    db: DatabaseManager = request.app.state.db
    delete_ats_source(db, source_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sources/{source_id}/preview", response_model=ATSPreviewResponse)
def preview_ats_board_jobs(source_id: int, request: Request) -> ATSPreviewResponse:
    """Fetch public ATS jobs live and classify New / Updated / Duplicate before importing."""
    db: DatabaseManager = request.app.state.db
    return preview_ats_source(db, source_id)


@router.post("/sources/{source_id}/sync", response_model=ATSSyncExecutionResponse)
def sync_ats_board_jobs(
    source_id: int, payload: ATSSyncRequest, request: Request
) -> ATSSyncExecutionResponse:
    """Explicitly import or re-sync selected/all public ATS postings idempotently."""
    db: DatabaseManager = request.app.state.db
    vault = getattr(request.app.state, "vault", None)
    return sync_ats_source(db, vault, source_id, payload)


@router.get("/sources/{source_id}/runs", response_model=list[ATSSyncRunResponse])
def read_ats_sync_runs(
    source_id: int,
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
) -> list[ATSSyncRunResponse]:
    """Retrieve historical ATS test/preview/sync run audit logs."""
    db: DatabaseManager = request.app.state.db
    return list_ats_sync_runs(db, source_id, limit=limit)
