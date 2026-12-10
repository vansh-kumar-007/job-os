"""API endpoints for P7.02 Resume Intelligence & P7.03 Format-Preserving LaTeX Tailoring."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import FileResponse

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.resume_intelligence import (
    AnalyzeResumeIntelligenceRequest,
    EvidenceMapResponse,
    ManualEvidenceMappingCreateRequest,
    ResumeEvidenceDossierResponse,
    UpdateEvidenceMappingRequest,
)
from app.schemas.resume_tailoring import (
    CompileTailoredVersionRequest,
    GenerateTailorDraftRequest,
    ResumeTailorRunResponse,
    ResumeTailoredVersionResponse,
    ResumeTailoringWorkspaceResponse,
    ResumeVersionApprovalEventResponse,
    ResumeVersionComparisonResponse,
    ResumeVersionDetailResponse,
    ResumeVersionDiffSummary,
    ResumeVersionTransitionRequest,
    ReviewTailorChangeRequest,
)
from app.services import latex_tailoring_service, resume_intelligence_service, resume_version_service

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


# --- P7.03 Format-Preserving LaTeX Tailoring Endpoints ---


@router.get(
    "/{job_id}/resume-tailoring",
    response_model=ResumeTailoringWorkspaceResponse,
)
def get_job_resume_tailoring_workspace_endpoint(
    job_id: int, request: Request
) -> ResumeTailoringWorkspaceResponse:
    """Return baseline status, latest tailor run & change plan, and version history for a job."""
    return latex_tailoring_service.get_job_tailoring_workspace(
        request.app.state.db, request.app.state.vault, job_id
    )


@router.post(
    "/{job_id}/resume-tailoring/draft",
    response_model=ResumeTailorRunResponse,
)
def generate_resume_tailor_draft_endpoint(
    job_id: int,
    request: Request,
    payload: GenerateTailorDraftRequest | None = Body(default=None),
) -> ResumeTailorRunResponse:
    """Generate a format-preserving, evidence-backed LaTeX Change Plan via AgentOrchestrator."""
    req = payload or GenerateTailorDraftRequest()
    # Validate job exists with crisp 404 before dispatching run
    latex_tailoring_service.get_job_tailoring_workspace(
        request.app.state.db, request.app.state.vault, job_id
    )
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="resume_intelligence.tailor_latex_resume",
            payload={
                "job_id": job_id,
                "use_local_ollama": req.use_local_ollama,
                "max_changes": req.max_changes,
            },
            execution_mode="sync",
        )
    )
    if run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
        return ResumeTailorRunResponse(**run_detail.result_payload["data"])
    return latex_tailoring_service.generate_tailor_draft(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        job_id,
        req,
        agent_run_id=run_detail.id,
        ollama_transport=orch.router.ollama_transport,
    )


@router.post(
    "/{job_id}/resume-tailoring/runs/{run_id}/changes/{change_id}/review",
    response_model=ResumeTailorRunResponse,
)
def review_tailor_change_endpoint(
    job_id: int,
    run_id: int,
    change_id: int,
    payload: ReviewTailorChangeRequest,
    request: Request,
) -> ResumeTailorRunResponse:
    """Approve, edit-and-approve, or reject an individual proposed LaTeX edit."""
    return latex_tailoring_service.review_tailor_change(
        request.app.state.db,
        request.app.state.vault,
        job_id,
        run_id,
        change_id,
        payload,
    )


@router.post(
    "/{job_id}/resume-tailoring/runs/{run_id}/compile",
    response_model=ResumeTailoredVersionResponse,
    status_code=201,
)
def compile_tailored_version_endpoint(
    job_id: int,
    run_id: int,
    request: Request,
    payload: CompileTailoredVersionRequest | None = Body(default=None),
) -> ResumeTailoredVersionResponse:
    """Write immutable versioned tailored artifacts into Companies/<Slug>/02_Resume/ and compile via E: Tectonic."""
    return latex_tailoring_service.compile_approved_tailored_version(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        job_id,
        run_id,
        payload,
    )


@router.get("/resume-tailoring/versions/{version_id}/files/{kind}")
def get_tailored_version_file_endpoint(
    version_id: int,
    kind: Literal["tex", "pdf", "diff", "preview", "summary"],
    request: Request,
    page: int = Query(default=1, ge=1, le=50),
) -> FileResponse:
    """Download/serve tailored .tex, compiled .pdf, diff.patch, diff_summary.md, or preview PNG safely."""
    path, filename, media_type = latex_tailoring_service.get_tailored_version_artifact(
        request.app.state.db,
        request.app.state.vault,
        version_id,
        kind,
        page_number=page,
    )
    if kind == "preview":
        return FileResponse(path=str(path), media_type=media_type)
    return FileResponse(path=str(path), filename=filename, media_type=media_type)


# --- P7.05A Version Traceability, Readable Diff Summary & Formal Approval Workflow ---


@router.get(
    "/{job_id}/resume-tailoring/versions/{version_id}",
    response_model=ResumeVersionDetailResponse,
)
def get_resume_version_detail_endpoint(
    job_id: int, version_id: int, request: Request
) -> ResumeVersionDetailResponse:
    """Return version metadata, live PDF hash check, human-readable diff summary & immutable event log."""
    return resume_version_service.get_version_detail(
        request.app.state.db, request.app.state.vault, job_id, version_id
    )


@router.get(
    "/{job_id}/resume-tailoring/versions/{version_id}/events",
    response_model=list[ResumeVersionApprovalEventResponse],
)
def list_resume_version_events_endpoint(
    job_id: int, version_id: int, request: Request
) -> list[ResumeVersionApprovalEventResponse]:
    """Return append-only approval and release event history for a tailored resume version."""
    return resume_version_service.list_version_events(
        request.app.state.db, request.app.state.vault, job_id, version_id
    )


@router.post(
    "/{job_id}/resume-tailoring/versions/{version_id}/diff-summary",
    response_model=ResumeVersionDiffSummary,
)
def regenerate_version_diff_summary_endpoint(
    job_id: int, version_id: int, request: Request
) -> ResumeVersionDiffSummary:
    """Regenerate and persist human-readable diff summary & evidence traceability manifest."""
    resume_version_service.get_version_detail(
        request.app.state.db, request.app.state.vault, job_id, version_id
    )
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="resume_versions.generate_diff_summary",
            payload={"job_id": job_id, "version_id": version_id},
            execution_mode="sync",
        )
    )
    if run_detail.status == "succeeded" and run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
        return ResumeVersionDiffSummary(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary or f"Diff summary generation failed ({run_detail.status})."
    )


@router.post(
    "/{job_id}/resume-tailoring/versions/{version_id}/transition",
    response_model=ResumeVersionDetailResponse,
)
def transition_resume_version_endpoint(
    job_id: int,
    version_id: int,
    payload: ResumeVersionTransitionRequest,
    request: Request,
) -> ResumeVersionDetailResponse:
    """Validate release gates and advance/reject/supersede a tailored resume version cleanly."""
    resume_version_service.get_version_detail(
        request.app.state.db, request.app.state.vault, job_id, version_id
    )
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="resume_versions.approve_version",
            payload={
                "job_id": job_id,
                "version_id": version_id,
                **payload.model_dump(),
            },
            execution_mode="sync",
        )
    )
    if run_detail.status == "succeeded" and run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
        return ResumeVersionDetailResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary or f"Resume version transition blocked ({run_detail.status})."
    )


@router.get(
    "/{job_id}/resume-tailoring/compare",
    response_model=ResumeVersionComparisonResponse,
)
def compare_resume_versions_endpoint(
    job_id: int,
    request: Request,
    version_a_id: int = Query(..., ge=1),
    version_b_id: int = Query(..., ge=1),
) -> ResumeVersionComparisonResponse:
    """Compare any two tailored resume versions side-by-side cleanly without mutating history."""
    return resume_version_service.compare_tailored_versions(
        request.app.state.db, request.app.state.vault, job_id, version_a_id, version_b_id
    )
