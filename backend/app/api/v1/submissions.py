"""FastAPI endpoints for P11.03 Human Submission Handoff, Verification & Screenshot Proof."""

from __future__ import annotations

import base64
import binascii

from fastapi import APIRouter, Query, Request, Response

from app.core.exceptions import BadRequestError
from app.schemas.submission import (
    BrowserVerifyRequest,
    ConfirmationIdUpdateRequest,
    ManualProofUploadRequest,
    ManualVerificationRequest,
    PreSubmitReviewRequest,
    PreSubmitReviewSummary,
    ProofApprovalRequest,
    SubmissionHandoffRequest,
    SubmissionVerificationResponse,
    SubmissionWorkspaceResponse,
)
from app.services import submission_verification_service

router = APIRouter(
    prefix="/automation/submissions",
    tags=["Application Submission Verification & Proof"],
)


@router.get("/workspace", response_model=SubmissionWorkspaceResponse)
def get_submission_workspace_endpoint(
    request: Request,
    application_id: int = Query(..., ge=1),
) -> SubmissionWorkspaceResponse:
    """Inspect existing verification history, duplicate/unknown warnings, and proof artifacts."""
    return submission_verification_service.get_submission_workspace(
        request.app.state.db, application_id=application_id
    )


@router.post("/pre-submit-review", response_model=PreSubmitReviewSummary)
def preview_pre_submit_review_endpoint(
    payload: PreSubmitReviewRequest,
    request: Request,
) -> PreSubmitReviewSummary:
    """Build exact pre-submission checklist with duplicate-submission guardrails."""
    return submission_verification_service.preview_pre_submit_review(
        request.app.state.db, payload
    )


@router.post("/handoff", response_model=SubmissionVerificationResponse)
def authorize_handoff_endpoint(
    payload: SubmissionHandoffRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Confirm pre-submission review and authorize human handoff cleanly (zero Submit clicks)."""
    return submission_verification_service.authorize_manual_submission_handoff(
        request.app.state.db, payload
    )


@router.post(
    "/{verification_id}/verify-browser",
    response_model=SubmissionVerificationResponse,
)
def verify_browser_submission_endpoint(
    verification_id: int,
    payload: BrowserVerifyRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Inspect current Playwright page post-Submit cleanly and stage targeted screenshot preview."""
    return submission_verification_service.verify_browser_submission(
        request.app.state.db,
        request.app.state.settings,
        verification_id,
        payload,
    )


@router.post(
    "/{verification_id}/manual-outcome",
    response_model=SubmissionVerificationResponse,
)
def record_manual_outcome_endpoint(
    verification_id: int,
    payload: ManualVerificationRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Record explicit user-verified portal/email outcome when browser verification is unknown/unavailable."""
    return submission_verification_service.record_manual_submission_outcome(
        request.app.state.db, verification_id, payload
    )


@router.patch(
    "/{verification_id}/confirmation-id",
    response_model=SubmissionVerificationResponse,
)
def update_confirmation_id_endpoint(
    verification_id: int,
    payload: ConfirmationIdUpdateRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Save candidate-supplied Confirmation ID with explicit 'user_entered' provenance."""
    return submission_verification_service.update_confirmation_id_manually(
        request.app.state.db, verification_id, payload
    )


@router.post("/proofs/{proof_id}/approve", response_model=SubmissionVerificationResponse)
def review_proof_endpoint(
    proof_id: int,
    payload: ProofApprovalRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Explicitly approve archiving preview screenshot to Vault or reject & delete preview."""
    return submission_verification_service.review_screenshot_proof(
        request.app.state.db, request.app.state.settings, proof_id, payload
    )


@router.post(
    "/{verification_id}/proofs/manual-upload",
    response_model=SubmissionVerificationResponse,
)
def upload_manual_proof_endpoint(
    verification_id: int,
    payload: ManualProofUploadRequest,
    request: Request,
) -> SubmissionVerificationResponse:
    """Manually attach a candidate-reviewed screenshot/PDF confirmation proof into the local Vault."""
    raw_b64 = payload.content_base64.split(",", 1)[-1].strip()
    try:
        content = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequestError(f"Invalid base64 proof content: {exc}") from exc
    return submission_verification_service.save_manual_uploaded_proof(
        request.app.state.db,
        request.app.state.settings,
        verification_id,
        filename=payload.filename,
        content=content,
        note=payload.note,
    )


@router.get("/proofs/{proof_id}/image")
def get_proof_image_endpoint(
    proof_id: int,
    request: Request,
) -> Response:
    """Serve preview or saved screenshot proof bytes strictly confined within JOBOS_DATA_DIR."""
    data, mime = submission_verification_service.get_proof_image_bytes(
        request.app.state.db, request.app.state.settings, proof_id
    )
    return Response(content=data, media_type=mime)
