"""API endpoints for P5.01 Certifications Manager & Skill Evidence Integration."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status
from fastapi.responses import FileResponse

from app.schemas.certifications import (
    CertificationCreate,
    CertificationDocumentUploadRequest,
    CertificationResponse,
    CertificationSkillLinkCreate,
    CertificationUpdate,
)
from app.services import certifications_service

router = APIRouter(prefix="/certifications", tags=["certifications"])


@router.get("", response_model=list[CertificationResponse])
def list_certifications_endpoint(
    request: Request, status_filter: str | None = Query(default=None, alias="status")
) -> list[CertificationResponse]:
    """List saved certifications ordered newest first."""
    return certifications_service.list_certifications(request.app.state.db, status=status_filter)


@router.post("", response_model=CertificationResponse, status_code=status.HTTP_201_CREATED)
def create_certification_endpoint(
    payload: CertificationCreate, request: Request
) -> CertificationResponse:
    """Create a certification/course credential record with free/paid cost distinction."""
    return certifications_service.create_certification(request.app.state.db, payload)


@router.get("/{cert_id}", response_model=CertificationResponse)
def get_certification_endpoint(cert_id: int, request: Request) -> CertificationResponse:
    """Get one certification and its linked skills."""
    return certifications_service.get_certification(request.app.state.db, cert_id)


@router.patch("/{cert_id}", response_model=CertificationResponse)
def update_certification_endpoint(
    cert_id: int, payload: CertificationUpdate, request: Request
) -> CertificationResponse:
    """Update certification fields or confirm user verification with proof."""
    return certifications_service.update_certification(request.app.state.db, cert_id, payload)


@router.post("/{cert_id}/document", response_model=CertificationResponse)
def upload_certification_document_endpoint(
    cert_id: int, payload: CertificationDocumentUploadRequest, request: Request
) -> CertificationResponse:
    """Upload certificate PDF or image safely inside Career_Vault/Certificates (without auto-verifying)."""
    return certifications_service.upload_certification_document(
        request.app.state.db, request.app.state.vault, cert_id, payload
    )


@router.get("/{cert_id}/document")
def download_certification_document_endpoint(cert_id: int, request: Request) -> FileResponse:
    """View or download uploaded certificate proof."""
    path, filename, media_type = certifications_service.get_certification_document_file(
        request.app.state.db, request.app.state.vault, cert_id
    )
    return FileResponse(path=str(path), filename=filename, media_type=media_type)


@router.post("/{cert_id}/skills", response_model=CertificationResponse)
def link_certification_skill_endpoint(
    cert_id: int, payload: CertificationSkillLinkCreate, request: Request
) -> CertificationResponse:
    """Link a skill and record certification evidence in Skills Matrix without inflating L4/L5."""
    return certifications_service.link_certification_skill(request.app.state.db, cert_id, payload)


@router.delete("/{cert_id}/skills/{skill_id}", response_model=CertificationResponse)
def unlink_certification_skill_endpoint(
    cert_id: int, skill_id: int, request: Request
) -> CertificationResponse:
    """Unlink a skill and clean up its generated certification evidence row."""
    return certifications_service.unlink_certification_skill(
        request.app.state.db, cert_id, skill_id
    )


@router.delete("/{cert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_certification_endpoint(cert_id: int, request: Request) -> Response:
    """Delete a certification, its evidence links, and its stored vault document."""
    certifications_service.delete_certification(
        request.app.state.db, request.app.state.vault, cert_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
