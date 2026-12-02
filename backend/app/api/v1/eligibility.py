"""Deterministic Eligibility Checker endpoints under /api/v1/jobs/{job_id}/eligibility."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.db import DatabaseManager
from app.schemas.eligibility import (
    EligibilityAssessmentResponse,
    EligibilityBundleResponse,
)
from app.services.eligibility_service import evaluate_job_eligibility, get_eligibility_bundle

router = APIRouter(prefix="/jobs/{job_id}/eligibility", tags=["eligibility"])


@router.get("", response_model=EligibilityBundleResponse)
def read_job_eligibility(job_id: int, request: Request) -> EligibilityBundleResponse:
    """Return latest eligibility evaluation and immutable assessment history."""
    db: DatabaseManager = request.app.state.db
    return get_eligibility_bundle(db, job_id)


@router.post("/evaluate", response_model=EligibilityAssessmentResponse)
def run_job_eligibility_check(
    job_id: int, request: Request
) -> EligibilityAssessmentResponse:
    """Run deterministic eligibility evaluation and store a new assessment snapshot."""
    db: DatabaseManager = request.app.state.db
    return evaluate_job_eligibility(db, job_id)
