"""Structured Job Requirements Management endpoints under /api/v1/jobs/{job_id}/requirements."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.db import DatabaseManager
from app.schemas.requirements import (
    CategoryGroup,
    JobRequirementsBundleResponse,
    RequirementClassification,
    RequirementCreate,
    RequirementExtractRequest,
    RequirementResponse,
    RequirementUpdate,
)
from app.services.requirements_service import (
    create_requirement,
    delete_requirement,
    extract_job_requirements,
    list_job_requirements,
    update_requirement,
)

router = APIRouter(prefix="/jobs/{job_id}/requirements", tags=["requirements"])


@router.get("", response_model=JobRequirementsBundleResponse)
def read_job_requirements(
    job_id: int,
    request: Request,
    classification: RequirementClassification | None = Query(default=None),
    category_group: CategoryGroup | None = Query(default=None),
) -> JobRequirementsBundleResponse:
    """List structured requirements and summary counts for a saved job."""
    db: DatabaseManager = request.app.state.db
    return list_job_requirements(
        db,
        job_id,
        classification=classification,
        category_group=category_group,
    )


@router.post("/extract", response_model=JobRequirementsBundleResponse)
def trigger_requirement_extraction(
    job_id: int,
    request: Request,
    payload: RequirementExtractRequest = RequirementExtractRequest(),
) -> JobRequirementsBundleResponse:
    """Deterministically extract requirements from the job's raw JD."""
    db: DatabaseManager = request.app.state.db
    return extract_job_requirements(
        db, job_id, replace_unconfirmed=payload.replace_unconfirmed
    )


@router.post("", response_model=RequirementResponse, status_code=status.HTTP_201_CREATED)
def add_requirement(
    job_id: int, payload: RequirementCreate, request: Request
) -> RequirementResponse:
    """Manually add a requirement to a saved job."""
    db: DatabaseManager = request.app.state.db
    return create_requirement(db, job_id, payload)


@router.patch("/{req_id}", response_model=RequirementResponse)
def edit_requirement(
    job_id: int, req_id: int, payload: RequirementUpdate, request: Request
) -> RequirementResponse:
    """Edit, reclassify, or confirm an existing job requirement."""
    db: DatabaseManager = request.app.state.db
    return update_requirement(db, job_id, req_id, payload)


@router.delete("/{req_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_requirement(job_id: int, req_id: int, request: Request) -> Response:
    """Delete an incorrect or obsolete requirement."""
    db: DatabaseManager = request.app.state.db
    delete_requirement(db, job_id, req_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
