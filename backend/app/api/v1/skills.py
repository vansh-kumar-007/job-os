"""Skills Matrix (L0-L5) and Verified Evidence endpoints under /api/v1/skills."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request, Response, status

from app.db import DatabaseManager
from app.schemas.skills import (
    ProficiencyLevel,
    SkillCreate,
    SkillDetailResponse,
    SkillEvidenceCreate,
    SkillEvidenceUpdate,
    SkillsMatrixResponse,
    SkillUpdate,
    VerificationStatus,
)
from app.services.skills_service import (
    add_skill_evidence,
    create_skill,
    delete_skill,
    delete_skill_evidence,
    get_skill_detail,
    list_skills,
    update_skill,
    update_skill_evidence,
)

router = APIRouter(prefix="/skills", tags=["skills"])


@router.get("", response_model=SkillsMatrixResponse)
def read_skills_matrix(
    request: Request,
    category: str | None = Query(default=None),
    proficiency_level: ProficiencyLevel | None = Query(default=None),
    verification_state: VerificationStatus | None = Query(default=None),
    core_only: bool = Query(default=False),
    q: str | None = Query(default=None),
) -> SkillsMatrixResponse:
    """List skills with optional filtering and summary counts."""
    db: DatabaseManager = request.app.state.db
    return list_skills(
        db,
        category=category,
        proficiency_level=proficiency_level,
        verification_state=verification_state,
        core_only=core_only,
        query=q,
    )


@router.post("", response_model=SkillDetailResponse, status_code=status.HTTP_201_CREATED)
def add_skill(payload: SkillCreate, request: Request) -> SkillDetailResponse:
    """Create a skill in the candidate's Skills Matrix."""
    db: DatabaseManager = request.app.state.db
    return create_skill(db, payload)


@router.get("/{skill_id}", response_model=SkillDetailResponse)
def read_skill_detail(skill_id: int, request: Request) -> SkillDetailResponse:
    """Retrieve a skill with linked evidence and proficiency audit history."""
    db: DatabaseManager = request.app.state.db
    return get_skill_detail(db, skill_id)


@router.patch("/{skill_id}", response_model=SkillDetailResponse)
def edit_skill(
    skill_id: int, payload: SkillUpdate, request: Request
) -> SkillDetailResponse:
    """Update a skill entry and record proficiency changes."""
    db: DatabaseManager = request.app.state.db
    return update_skill(db, skill_id, payload)


@router.delete("/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_skill(skill_id: int, request: Request) -> Response:
    """Delete a skill and its linked evidence."""
    db: DatabaseManager = request.app.state.db
    delete_skill(db, skill_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{skill_id}/evidence",
    response_model=SkillDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_evidence_item(
    skill_id: int, payload: SkillEvidenceCreate, request: Request
) -> SkillDetailResponse:
    """Attach a concrete evidence item to a skill."""
    db: DatabaseManager = request.app.state.db
    return add_skill_evidence(db, skill_id, payload)


@router.patch("/{skill_id}/evidence/{evidence_id}", response_model=SkillDetailResponse)
def edit_evidence_item(
    skill_id: int,
    evidence_id: int,
    payload: SkillEvidenceUpdate,
    request: Request,
) -> SkillDetailResponse:
    """Update a skill evidence item."""
    db: DatabaseManager = request.app.state.db
    return update_skill_evidence(db, skill_id, evidence_id, payload)


@router.delete("/{skill_id}/evidence/{evidence_id}", response_model=SkillDetailResponse)
def remove_evidence_item(
    skill_id: int, evidence_id: int, request: Request
) -> SkillDetailResponse:
    """Delete a skill evidence item."""
    db: DatabaseManager = request.app.state.db
    return delete_skill_evidence(db, skill_id, evidence_id)
