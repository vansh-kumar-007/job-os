"""API routes for P4.04 multi-signal deduplication review, merge & audit logs."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.db import DatabaseManager
from app.schemas.dedup import (
    DedupCandidateResponse,
    DedupDecisionLogResponse,
    DedupDirectMergeRequest,
    DedupMergeResponse,
    DedupResolveRequest,
    DedupScanRequest,
    DedupScanResponse,
)
from app.services import dedup_service

router = APIRouter(prefix="/dedup", tags=["dedup"])


@router.post("/scan", response_model=DedupScanResponse)
def scan_duplicates_endpoint(
    request: Request,
    payload: DedupScanRequest | None = None,
) -> DedupScanResponse:
    """Scan saved jobs deterministically and populate the deduplication review queue."""
    db: DatabaseManager = request.app.state.db
    req = payload or DedupScanRequest()
    return dedup_service.scan_duplicate_candidates(
        db, min_score=req.min_score, include_similar=req.include_similar
    )


@router.get("/candidates", response_model=list[DedupCandidateResponse])
def list_candidates_endpoint(
    request: Request,
    status: str = Query(
        default="pending_review",
        pattern=r"^(pending_review|merged|kept_separate|similar_distinct|dismissed|all)$",
    ),
) -> list[DedupCandidateResponse]:
    """List deduplication candidate pairs ordered by confidence score."""
    db: DatabaseManager = request.app.state.db
    return dedup_service.list_dedup_candidates(db, status=status)


@router.get("/candidates/{candidate_id}", response_model=DedupCandidateResponse)
def get_candidate_detail_endpoint(
    candidate_id: int, request: Request
) -> DedupCandidateResponse:
    """Inspect detailed side-by-side comparison and signal scores for one pair."""
    db: DatabaseManager = request.app.state.db
    return dedup_service.get_dedup_candidate_detail(db, candidate_id)


@router.post("/candidates/{candidate_id}/resolve", response_model=DedupMergeResponse)
def resolve_candidate_endpoint(
    candidate_id: int,
    payload: DedupResolveRequest,
    request: Request,
) -> DedupMergeResponse:
    """Merge duplicate, keep separate, mark similar distinct, or dismiss candidate pair."""
    db: DatabaseManager = request.app.state.db
    return dedup_service.resolve_dedup_candidate(db, candidate_id, payload)


@router.post("/merge", response_model=DedupMergeResponse)
def merge_jobs_direct_endpoint(
    payload: DedupDirectMergeRequest,
    request: Request,
) -> DedupMergeResponse:
    """Directly merge a duplicate job into its canonical job with audit logging."""
    db: DatabaseManager = request.app.state.db
    return dedup_service.merge_jobs_directly(
        db,
        canonical_job_id=payload.canonical_job_id,
        duplicate_job_id=payload.duplicate_job_id,
        note=payload.note,
    )


@router.get("/decisions", response_model=list[DedupDecisionLogResponse])
def list_decisions_endpoint(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
) -> list[DedupDecisionLogResponse]:
    """Return recent deduplication merge and keep-separate audit history."""
    db: DatabaseManager = request.app.state.db
    return dedup_service.list_dedup_decisions(db, limit=limit)
