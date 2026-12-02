"""Explainable Job-Fit Scoring endpoints under /api/v1/jobs/{job_id}/fit."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.db import DatabaseManager
from app.schemas.scoring import FitAssessmentResponse, FitBundleResponse
from app.services.scoring_service import evaluate_job_fit, get_fit_bundle

router = APIRouter(prefix="/jobs/{job_id}/fit", tags=["scoring"])


@router.get("", response_model=FitBundleResponse)
def read_job_fit_score(job_id: int, request: Request) -> FitBundleResponse:
    """Return latest explainable Job Fit assessment and snapshot history."""
    db: DatabaseManager = request.app.state.db
    return get_fit_bundle(db, job_id)


@router.post("/evaluate", response_model=FitAssessmentResponse)
def run_job_fit_scoring(job_id: int, request: Request) -> FitAssessmentResponse:
    """Compute reproducible deterministic fit_v1.0 breakdown and store snapshot."""
    db: DatabaseManager = request.app.state.db
    return evaluate_job_fit(db, job_id)
