"""API endpoints for P5.01 Original Resume Vault (PDF + LaTeX), previews & fact review."""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from fastapi.responses import FileResponse

from app.schemas.resumes import (
    ResumeAssociateRequest,
    ResumeExtractedFactResponse,
    ResumeFactReviewRequest,
    ResumePairDetailResponse,
    ResumePairResponse,
    ResumeUploadRequest,
)
from app.services import resume_vault_service

router = APIRouter(prefix="/resumes", tags=["resumes"])


@router.get("/pairs", response_model=list[ResumePairResponse])
def list_resume_versions_endpoint(request: Request) -> list[ResumePairResponse]:
    """List all versioned original PDF/LaTeX pairs in the Resume Vault."""
    return resume_vault_service.list_resume_pairs(request.app.state.db, request.app.state.vault)


@router.post(
    "/upload",
    response_model=ResumePairDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def upload_original_resume_endpoint(
    payload: ResumeUploadRequest, request: Request
) -> ResumePairDetailResponse:
    """Upload and statically inspect an original PDF or .tex resume (never modifying source)."""
    return resume_vault_service.upload_original_resume(
        request.app.state.db, request.app.state.vault, payload
    )


@router.post(
    "/pairs/associate",
    response_model=ResumePairDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def associate_resume_pair_endpoint(
    payload: ResumeAssociateRequest, request: Request
) -> ResumePairDetailResponse:
    """Associate uploaded PDF and LaTeX source files into a versioned pair and compare consistency."""
    return resume_vault_service.associate_resume_documents(
        request.app.state.db, request.app.state.vault, payload
    )


@router.get("/pairs/{pair_id}", response_model=ResumePairDetailResponse)
def get_resume_pair_detail_endpoint(
    pair_id: int, request: Request
) -> ResumePairDetailResponse:
    """Retrieve full metadata, PDF vs TEX comparison, and extracted facts for one version."""
    return resume_vault_service.get_resume_pair_detail(
        request.app.state.db, request.app.state.vault, pair_id
    )


@router.post("/facts/{fact_id}/review", response_model=ResumeExtractedFactResponse)
def review_extracted_fact_endpoint(
    fact_id: int, payload: ResumeFactReviewRequest, request: Request
) -> ResumeExtractedFactResponse:
    """Approve, edit+approve, or reject an extracted resume fact without altering verified claims silently."""
    return resume_vault_service.review_extracted_fact(request.app.state.db, fact_id, payload)


@router.get("/documents/{doc_id}/download")
def download_original_resume_endpoint(doc_id: int, request: Request) -> FileResponse:
    """Download the immutable original uploaded PDF or .tex file."""
    path, filename, media_type = resume_vault_service.get_resume_document_file(
        request.app.state.db, request.app.state.vault, doc_id
    )
    return FileResponse(path=str(path), filename=filename, media_type=media_type)


@router.get("/documents/{doc_id}/preview/{page_number}")
def get_resume_preview_image_endpoint(
    doc_id: int, page_number: int, request: Request
) -> FileResponse:
    """Serve rendered PNG preview page for an uploaded PDF."""
    path = resume_vault_service.get_resume_preview_image(
        request.app.state.db, request.app.state.vault, doc_id, page_number
    )
    return FileResponse(path=str(path), media_type="image/png")
