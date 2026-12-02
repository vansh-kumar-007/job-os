"""Candidate Profile and Education CRUD endpoints under /api/v1/profile."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app.db import DatabaseManager
from app.schemas.profile import (
    CandidateProfileUpsert,
    EducationCreate,
    EducationResponse,
    EducationUpdate,
    ProfileBundleResponse,
)
from app.services.profile_service import (
    create_education,
    delete_education,
    get_profile_bundle,
    list_education,
    update_education,
    upsert_profile,
)

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("", response_model=ProfileBundleResponse)
def read_profile(request: Request) -> ProfileBundleResponse:
    """Retrieve candidate profile and associated education records."""
    db: DatabaseManager = request.app.state.db
    return get_profile_bundle(db)


@router.put("", response_model=ProfileBundleResponse)
def save_profile(payload: CandidateProfileUpsert, request: Request) -> ProfileBundleResponse:
    """Create or update candidate profile."""
    db: DatabaseManager = request.app.state.db
    return upsert_profile(db, payload)


@router.get("/education", response_model=list[EducationResponse])
def read_education_records(request: Request) -> list[EducationResponse]:
    """List candidate education records."""
    db: DatabaseManager = request.app.state.db
    return list_education(db)


@router.post(
    "/education",
    response_model=EducationResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_education_record(payload: EducationCreate, request: Request) -> EducationResponse:
    """Create a new education qualification record."""
    db: DatabaseManager = request.app.state.db
    return create_education(db, payload)


@router.put("/education/{education_id}", response_model=EducationResponse)
def edit_education_record(
    education_id: int,
    payload: EducationUpdate,
    request: Request,
) -> EducationResponse:
    """Update an existing education record."""
    db: DatabaseManager = request.app.state.db
    return update_education(db, education_id, payload)


@router.delete("/education/{education_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_education_record(education_id: int, request: Request) -> Response:
    """Delete an education record."""
    db: DatabaseManager = request.app.state.db
    delete_education(db, education_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
