"""API endpoints for P7.02 Resume Intelligence (JD extraction & candidate evidence mapping)."""

from __future__ import annotations

from fastapi import APIRouter, Body, Request

from app.schemas.agents import AgentRunCreateRequest
from app.schemas.resume_intelligence import (
    AnalyzeResumeIntelligenceRequest,
    EvidenceMapResponse,
    ManualEvidenceMappingCreateRequest,
    ResumeEvidenceDossierResponse,
    UpdateEvidenceMappingRequest,
)
from app.services import resume_intelligence_service

router = APIRouter(prefix="/jobs", tags=["resume_intelligence"])


@router.get(
    "/{job_id}/resume-intelligence",
    response_model=ResumeEvidenceDossierResponse,
)
def get_job_resume_intelligence_endpoint(
    job_id: int, request: Request
) -> ResumeEvidenceDossierResponse:
    """Return stored sanitized JD requirements, annotations, candidate evidence mappings & coverage."""
    return resume_intelligence_service.get_job_resume_intelligence_dossier(
        request.app.state.db, job_id
    )


@router.post(
    "/{job_id}/resume-intelligence/analyze",
    response_model=ResumeEvidenceDossierResponse,
)
def analyze_job_resume_intelligence_endpoint(
    job_id: int,
    request: Request,
    payload: AnalyzeResumeIntelligenceRequest | None = Body(default=None),
) -> ResumeEvidenceDossierResponse:
    """Run deterministic sanitized JD extraction + evidence mapping via AgentOrchestrator."""
    req = payload or AnalyzeResumeIntelligenceRequest()
    # Raise crisp 404 immediately if job_id does not exist
    resume_intelligence_service.get_job_resume_intelligence_dossier(request.app.state.db, job_id)

    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="resume_intelligence.map_candidate_evidence",
            payload={
                "job_id": job_id,
                "replace_unconfirmed": req.replace_unconfirmed,
            },
            execution_mode="sync",
        )
    )
    if run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
        return ResumeEvidenceDossierResponse(**run_detail.result_payload["data"])
    return resume_intelligence_service.analyze_job_resume_intelligence(
        request.app.state.db,
        job_id,
        replace_unconfirmed=req.replace_unconfirmed,
        agent_run_id=run_detail.id,
    )


@router.patch(
    "/{job_id}/resume-intelligence/mappings/{mapping_id}",
    response_model=EvidenceMapResponse,
)
def update_evidence_mapping_endpoint(
    job_id: int,
    mapping_id: int,
    payload: UpdateEvidenceMappingRequest,
    request: Request,
) -> EvidenceMapResponse:
    """Confirm, edit, or reject an individual requirement-to-evidence mapping."""
    return resume_intelligence_service.update_evidence_mapping(
        request.app.state.db, job_id, mapping_id, payload
    )


@router.post(
    "/{job_id}/resume-intelligence/mappings",
    response_model=EvidenceMapResponse,
    status_code=201,
)
def create_manual_evidence_mapping_endpoint(
    job_id: int,
    payload: ManualEvidenceMappingCreateRequest,
    request: Request,
) -> EvidenceMapResponse:
    """Attach a manual candidate-verified evidence record to a requirement."""
    return resume_intelligence_service.create_manual_evidence_mapping(
        request.app.state.db, job_id, payload
    )
