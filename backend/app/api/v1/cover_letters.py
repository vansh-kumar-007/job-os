"""API endpoints for P7.05B Evidence-Backed Job-Specific Cover Letter Generator."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Body, Request
from fastapi.responses import FileResponse

from app.core.exceptions import BadRequestError
from app.schemas.agents import AgentRunCreateRequest
from app.schemas.cover_letters import (
    CoverLetterApproveRequest,
    CoverLetterEditRequest,
    CoverLetterGenerateRequest,
    CoverLetterResponse,
    CoverLetterWorkspaceResponse,
)
from app.services import cover_letter_service

router = APIRouter(prefix="/jobs", tags=["cover_letters"])


@router.get("/{job_id}/cover-letters", response_model=CoverLetterWorkspaceResponse)
def get_job_cover_letters_endpoint(
    job_id: int, request: Request
) -> CoverLetterWorkspaceResponse:
    """List cover letter drafts/versions, verified claim counts & audit history for a job."""
    return cover_letter_service.get_cover_letter_workspace(request.app.state.db, job_id)


@router.post("/{job_id}/cover-letters/generate", response_model=CoverLetterResponse, status_code=201)
def generate_job_cover_letter_endpoint(
    job_id: int,
    request: Request,
    payload: CoverLetterGenerateRequest | None = Body(default=None),
) -> CoverLetterResponse:
    """Generate a traceable, evidence-backed cover letter version via AgentOrchestrator (no auto-send)."""
    req = payload or CoverLetterGenerateRequest()
    cover_letter_service.get_cover_letter_workspace(request.app.state.db, job_id)

    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="cover_letters.generate_draft",
            payload={
                "job_id": job_id,
                **req.model_dump(),
            },
            execution_mode="sync",
        )
    )
    if run_detail.status == "succeeded" and run_detail.result_payload and isinstance(
        run_detail.result_payload.get("data"), dict
    ):
        return CoverLetterResponse(**run_detail.result_payload["data"])
    raise BadRequestError(
        run_detail.safe_error_summary
        or f"Cover letter generation blocked ({run_detail.status})."
    )


@router.patch("/{job_id}/cover-letters/{cover_letter_id}", response_model=CoverLetterResponse)
def edit_job_cover_letter_endpoint(
    job_id: int,
    cover_letter_id: int,
    payload: CoverLetterEditRequest,
    request: Request,
) -> CoverLetterResponse:
    """Save candidate edits cleanly while keeping original generated draft & re-running grounding checks."""
    return cover_letter_service.edit_cover_letter(
        request.app.state.db, request.app.state.vault, job_id, cover_letter_id, payload
    )


@router.post("/{job_id}/cover-letters/{cover_letter_id}/approve", response_model=CoverLetterResponse)
def approve_job_cover_letter_endpoint(
    job_id: int,
    cover_letter_id: int,
    payload: CoverLetterApproveRequest,
    request: Request,
) -> CoverLetterResponse:
    """Formally approve or reject a cover letter cleanly (never sends automatically)."""
    return cover_letter_service.approve_cover_letter(
        request.app.state.db, job_id, cover_letter_id, payload
    )


@router.get("/cover-letters/{cover_letter_id}/files/{fmt}")
def download_cover_letter_file_endpoint(
    cover_letter_id: int,
    fmt: Literal["md", "txt", "manifest"],
    request: Request,
) -> FileResponse:
    """Download clean Markdown (.md), plain-text (.txt), or evidence_manifest.json inside Companies/<Slug>/03_Cover_Letter/."""
    path, filename, media_type = cover_letter_service.get_cover_letter_artifact(
        request.app.state.db, request.app.state.vault, cover_letter_id, fmt
    )
    return FileResponse(path=str(path), filename=filename, media_type=media_type)
