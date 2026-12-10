"""API endpoints for P7.04 PDF Quality Assurance Suite, Links, Spelling & Custom Dictionary."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse

from app.schemas.agents import AgentRunCreateRequest
from app.schemas.resume_qa import (
    CustomDictionaryTermCreate,
    CustomDictionaryTermResponse,
    PdfQaHistoryResponse,
    PdfQaRunRequest,
    PdfQaRunResponse,
)
from app.services import resume_qa_service

router = APIRouter(prefix="/resumes/qa", tags=["resume_qa"])


@router.post("/run", response_model=PdfQaRunResponse)
def run_pdf_qa_endpoint(
    payload: PdfQaRunRequest,
    request: Request,
) -> PdfQaRunResponse:
    """Execute offline PDF QA checks (integrity, hyperlinks, length, spelling & JD coverage) cleanly via AgentOrchestrator."""
    # Validate target existence upfront for crisp 400/404 before orchestrator ledger entry
    with request.app.state.db.connection() as conn:
        resume_qa_service._load_target_pdf_info(conn, request.app.state.vault, payload)

    orch = request.app.state.orchestrator
    task_id = (
        "resume_qa.generate_keyword_coverage_report"
        if payload.job_id is not None
        else "resume_qa.run_pdf_quality_checks"
    )
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id=task_id,
            payload=payload.model_dump(),
            execution_mode="sync",
        )
    )
    if run_detail.result_payload and isinstance(run_detail.result_payload.get("data"), dict):
        return PdfQaRunResponse(**run_detail.result_payload["data"])
    return resume_qa_service.run_pdf_qa(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        payload,
        agent_run_id=run_detail.id,
        http_transport=orch.web_transport,
    )


@router.get("/history", response_model=PdfQaHistoryResponse)
def get_pdf_qa_history_endpoint(
    request: Request,
    target_kind: Literal["tailored_version", "resume_document"] = Query(...),
    target_id: int = Query(..., ge=1),
) -> PdfQaHistoryResponse:
    """List PDF QA run history and flag hash-stale runs cleanly."""
    return resume_qa_service.get_qa_history(
        request.app.state.db,
        request.app.state.vault,
        target_kind=target_kind,
        target_id=target_id,
    )


@router.get("/runs/{qa_run_id}/report/{fmt}")
def download_qa_report_endpoint(
    qa_run_id: int,
    fmt: Literal["json", "markdown"],
    request: Request,
) -> FileResponse:
    """Download downloadable JSON or Markdown QA report safely from vault."""
    path, filename, media_type = resume_qa_service.get_qa_report_file(
        request.app.state.db, request.app.state.vault, qa_run_id, fmt
    )
    return FileResponse(path=str(path), filename=filename, media_type=media_type)


@router.get("/dictionary", response_model=list[CustomDictionaryTermResponse])
def list_custom_dictionary_endpoint(
    request: Request,
) -> list[CustomDictionaryTermResponse]:
    """List candidate-approved custom spelling dictionary terms."""
    return resume_qa_service.list_custom_dictionary_terms(request.app.state.db)


@router.post(
    "/dictionary",
    response_model=CustomDictionaryTermResponse,
    status_code=201,
)
def add_custom_dictionary_endpoint(
    payload: CustomDictionaryTermCreate,
    request: Request,
) -> CustomDictionaryTermResponse:
    """Add an approved custom spelling token or proper noun."""
    return resume_qa_service.add_custom_dictionary_term(request.app.state.db, payload)


@router.delete("/dictionary/{term_id}")
def delete_custom_dictionary_endpoint(
    term_id: int, request: Request
) -> dict[str, int]:
    """Remove a custom dictionary entry by ID."""
    return resume_qa_service.delete_custom_dictionary_term(request.app.state.db, term_id)
