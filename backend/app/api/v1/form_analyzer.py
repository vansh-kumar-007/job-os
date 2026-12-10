"""FastAPI endpoints for P11.01 Strictly Read-Only Playwright ATS Form Analyzer."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.form_analyzer import (
    BrowserAvailabilityResponse,
    FormAnalysisSnapshotDetailResponse,
    FormAnalyzeActionResponse,
    FormAnalyzeRequest,
    FormAnalyzeTargetPreviewResponse,
    FormAnalyzerWorkspaceResponse,
    FormFieldMappingUpdateRequest,
    FormSnapshotReviewRequest,
)
from app.services import form_analyzer_service

router = APIRouter(
    prefix="/automation/form-analyzer",
    tags=["Application Form Analyzer (Read-Only)"],
)


@router.get("/browser-status", response_model=BrowserAvailabilityResponse)
def get_browser_availability_endpoint(request: Request) -> BrowserAvailabilityResponse:
    """Report Playwright library + local Chrome/Edge/cached Chromium readiness cleanly."""
    return form_analyzer_service._browser_availability_resp(request.app.state.settings)


@router.get("/preview-target", response_model=FormAnalyzeTargetPreviewResponse)
def preview_target_urls_endpoint(
    request: Request,
    job_id: int | None = Query(default=None, ge=1),
    application_id: int | None = Query(default=None, ge=1),
) -> FormAnalyzeTargetPreviewResponse:
    """Inspect existing job/application/ATS URLs prior to any external browser launch."""
    return form_analyzer_service.preview_target_urls(
        request.app.state.db,
        request.app.state.settings,
        job_id=job_id,
        application_id=application_id,
    )


@router.get("/workspace", response_model=FormAnalyzerWorkspaceResponse)
def get_analyzer_workspace_endpoint(
    request: Request,
    job_id: int | None = Query(default=None, ge=1),
    application_id: int | None = Query(default=None, ge=1),
) -> FormAnalyzerWorkspaceResponse:
    """Load target URLs, historical runs, versioned schema snapshots & candidate mapping options."""
    return form_analyzer_service.get_analyzer_workspace(
        request.app.state.db,
        request.app.state.settings,
        job_id=job_id,
        application_id=application_id,
    )


@router.post("/analyze", response_model=FormAnalyzeActionResponse)
def analyze_application_form_endpoint(
    payload: FormAnalyzeRequest,
    request: Request,
) -> FormAnalyzeActionResponse:
    """Launch isolated read-only Playwright inspection on a confirmed HTTPS ATS URL."""
    return form_analyzer_service.analyze_application_form(
        request.app.state.db,
        request.app.state.settings,
        payload,
    )


@router.get("/snapshots/{snapshot_id}", response_model=FormAnalysisSnapshotDetailResponse)
def get_snapshot_detail_endpoint(
    snapshot_id: int,
    request: Request,
) -> FormAnalysisSnapshotDetailResponse:
    """Retrieve one persisted form schema snapshot with field groupings, mappings & diff."""
    return form_analyzer_service.get_snapshot_detail(request.app.state.db, snapshot_id)


@router.patch(
    "/snapshots/{snapshot_id}/fields/{field_id}/mapping",
    response_model=FormAnalysisSnapshotDetailResponse,
)
def update_field_mapping_endpoint(
    snapshot_id: int,
    field_id: int,
    payload: FormFieldMappingUpdateRequest,
    request: Request,
) -> FormAnalysisSnapshotDetailResponse:
    """Confirm, correct, reject, or flag one field's candidate-data mapping manually."""
    return form_analyzer_service.update_field_mapping(
        request.app.state.db, snapshot_id, field_id, payload
    )


@router.post(
    "/snapshots/{snapshot_id}/review",
    response_model=FormAnalysisSnapshotDetailResponse,
)
def mark_snapshot_reviewed_endpoint(
    snapshot_id: int,
    payload: FormSnapshotReviewRequest,
    request: Request,
) -> FormAnalysisSnapshotDetailResponse:
    """Mark a form schema & mapping snapshot reviewed by the user (zero auto-fill)."""
    return form_analyzer_service.mark_snapshot_reviewed(
        request.app.state.db, snapshot_id, payload
    )
