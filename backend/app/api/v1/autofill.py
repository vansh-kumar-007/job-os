"""FastAPI endpoints for P11.02 Approval-Gated Playwright Autofill Runner."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.autofill import (
    AutofillPrepareRequest,
    AutofillSessionDetailResponse,
    AutofillWorkspaceResponse,
    BatchFieldApprovalRequest,
    DocumentApprovalRequest,
    SessionApproveRequest,
    SessionApproveResponse,
    SessionCancelRequest,
    SessionExecuteRequest,
    SessionPauseRequest,
    SessionResumeRequest,
)
from app.services import autofill_service

router = APIRouter(
    prefix="/automation/autofill",
    tags=["Application Autofill Runner (Approval-Gated)"],
)


@router.get("/workspace", response_model=AutofillWorkspaceResponse)
def get_autofill_workspace_endpoint(
    request: Request,
    application_id: int = Query(..., ge=1),
) -> AutofillWorkspaceResponse:
    """Load eligible verified documents, historical autofill sessions, and active session review state."""
    return autofill_service.get_autofill_workspace(
        request.app.state.db,
        request.app.state.settings,
        application_id=application_id,
    )


@router.post("/sessions/prepare", response_model=AutofillSessionDetailResponse)
def prepare_autofill_session_endpoint(
    payload: AutofillPrepareRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Prepare a per-application reviewable autofill session bound to a non-stale P11.01 snapshot."""
    return autofill_service.prepare_autofill_session(
        request.app.state.db,
        request.app.state.settings,
        payload,
    )


@router.get("/sessions/{session_id}", response_model=AutofillSessionDetailResponse)
def get_autofill_session_endpoint(
    session_id: int,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Fetch one autofill session with field approvals, verified document hashes, and append-only events."""
    return autofill_service.get_autofill_session(request.app.state.db, session_id)


@router.patch("/sessions/{session_id}/fields", response_model=AutofillSessionDetailResponse)
def update_field_approvals_endpoint(
    session_id: int,
    payload: BatchFieldApprovalRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Approve, edit, reject, mark manual-only, or leave blank individual fields cleanly."""
    return autofill_service.update_field_approvals(request.app.state.db, session_id, payload)


@router.patch("/sessions/{session_id}/documents", response_model=AutofillSessionDetailResponse)
def select_approved_document_endpoint(
    session_id: int,
    payload: DocumentApprovalRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Verify P7.04 QA + P7.05 status + disk SHA-256 and approve an exact upload document for a file field."""
    return autofill_service.select_approved_document(
        request.app.state.db, request.app.state.settings, session_id, payload
    )


@router.post("/sessions/{session_id}/approve", response_model=SessionApproveResponse)
def approve_autofill_session_endpoint(
    session_id: int,
    payload: SessionApproveRequest,
    request: Request,
) -> SessionApproveResponse:
    """Issue a one-time short-lived application-bound authorization token (never returned again)."""
    return autofill_service.approve_autofill_session(
        request.app.state.db, request.app.state.settings, session_id, payload
    )


@router.post("/sessions/{session_id}/execute", response_model=AutofillSessionDetailResponse)
def execute_autofill_session_endpoint(
    session_id: int,
    payload: SessionExecuteRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Consume the one-time token, revalidate schema/data/files, and populate approved fields (stops before Submit)."""
    return autofill_service.execute_autofill_session(
        request.app.state.db, request.app.state.settings, session_id, payload
    )


@router.post("/sessions/{session_id}/pause", response_model=AutofillSessionDetailResponse)
def pause_autofill_session_endpoint(
    session_id: int,
    payload: SessionPauseRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Pause an active autofill session cleanly while leaving the visible browser open for human takeover."""
    return autofill_service.pause_autofill_session(request.app.state.db, session_id, payload)


@router.post("/sessions/{session_id}/resume", response_model=AutofillSessionDetailResponse)
def resume_autofill_session_endpoint(
    session_id: int,
    payload: SessionResumeRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Resume remaining approved fields strictly after explicit human intervention confirmation."""
    return autofill_service.resume_autofill_session(
        request.app.state.db, request.app.state.settings, session_id, payload
    )


@router.post("/sessions/{session_id}/cancel", response_model=AutofillSessionDetailResponse)
def cancel_autofill_session_endpoint(
    session_id: int,
    payload: SessionCancelRequest,
    request: Request,
) -> AutofillSessionDetailResponse:
    """Cancel an autofill session, invalidate any active token, and close the isolated Playwright context."""
    return autofill_service.cancel_autofill_session(request.app.state.db, session_id, payload)
