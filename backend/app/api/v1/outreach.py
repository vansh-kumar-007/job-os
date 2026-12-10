"""FastAPI endpoints for P10.02 Truthful Personalized Outreach & Follow-Up Message Drafter."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import Response

from app.schemas.outreach import (
    OutreachCloudApproveRequest,
    OutreachConfirmSentRequest,
    OutreachConfirmSentResponse,
    OutreachDraftActionResponse,
    OutreachDraftDetailResponse,
    OutreachDraftEditRequest,
    OutreachDraftGenerateRequest,
    OutreachDraftSummaryResponse,
    OutreachRecommendationResponse,
)
from app.schemas.search import PaginatedResponse
from app.services import outreach_service

router = APIRouter(prefix="/outreach", tags=["Outreach Drafter"])


@router.get("/recommendations/{contact_id}", response_model=OutreachRecommendationResponse)
def get_outreach_recommendations_endpoint(
    contact_id: int, request: Request
) -> OutreachRecommendationResponse:
    """Recommend message purpose, channel & cadence warnings from verified timeline state."""
    return outreach_service.get_outreach_recommendations(request.app.state.db, contact_id)


@router.get("/drafts", response_model=PaginatedResponse[OutreachDraftSummaryResponse])
def list_outreach_drafts_endpoint(
    request: Request,
    contact_id: int | None = Query(default=None, ge=1),
    company_id: int | None = Query(default=None, ge=1),
    job_id: int | None = Query(default=None, ge=1),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> PaginatedResponse[OutreachDraftSummaryResponse]:
    """List saved outreach drafts with filters & pagination (distinct from sent interactions)."""
    return outreach_service.list_outreach_drafts(
        request.app.state.db,
        contact_id=contact_id,
        company_id=company_id,
        job_id=job_id,
        status=status,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.post("/drafts", response_model=OutreachDraftActionResponse)
def generate_outreach_draft_endpoint(
    payload: OutreachDraftGenerateRequest,
    request: Request,
) -> OutreachDraftActionResponse:
    """Draft grounded outreach/follow-up offline (default) or via P6.01 Privacy-Gated AI."""
    return outreach_service.generate_outreach_draft(
        request.app.state.db,
        payload,
        orchestrator=getattr(request.app.state, "orchestrator", None),
    )


@router.post("/drafts/approve-cloud/{run_id}", response_model=OutreachDraftActionResponse)
def approve_cloud_outreach_draft_endpoint(
    run_id: int,
    payload: OutreachCloudApproveRequest,
    request: Request,
) -> OutreachDraftActionResponse:
    """Grant or reject explicit cloud AI consent and persist verified outreach draft if approved."""
    return outreach_service.approve_cloud_outreach_draft(
        request.app.state.db,
        run_id=run_id,
        payload=payload,
        orchestrator=getattr(request.app.state, "orchestrator", None),
    )


@router.get("/drafts/{draft_id}", response_model=OutreachDraftDetailResponse)
def get_outreach_draft_endpoint(
    draft_id: int,
    request: Request,
) -> OutreachDraftDetailResponse:
    """Retrieve one outreach draft with original vs edited snapshots, citations, warnings & versions."""
    return outreach_service.get_outreach_draft(request.app.state.db, draft_id)


@router.patch("/drafts/{draft_id}", response_model=OutreachDraftDetailResponse)
def update_outreach_draft_endpoint(
    draft_id: int,
    payload: OutreachDraftEditRequest,
    request: Request,
) -> OutreachDraftDetailResponse:
    """Save candidate edits cleanly while preserving original draft (never logs sent interaction)."""
    return outreach_service.update_outreach_draft(request.app.state.db, draft_id, payload)


@router.get("/drafts/{draft_id}/export/{fmt}")
def export_outreach_draft_endpoint(
    draft_id: int,
    fmt: Literal["md", "txt"],
    request: Request,
) -> Response:
    """Download copy/send-ready .md or .txt version of an outreach draft."""
    filename, media_type, content = outreach_service.export_outreach_draft(
        request.app.state.db, draft_id, fmt
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/drafts/{draft_id}/confirm-sent", response_model=OutreachConfirmSentResponse)
def confirm_outreach_draft_sent_endpoint(
    draft_id: int,
    payload: OutreachConfirmSentRequest,
    request: Request,
) -> OutreachConfirmSentResponse:
    """Explicitly confirm manual send and record a linked outgoing contact_interaction."""
    draft, contact = outreach_service.confirm_outreach_draft_sent(
        request.app.state.db, draft_id, payload
    )
    return OutreachConfirmSentResponse(draft=draft, contact=contact)
