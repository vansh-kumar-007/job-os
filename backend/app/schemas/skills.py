"""Pydantic schemas for the L0-L5 Skills Matrix and Evidence Linking."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.helpers import (
    clean_optional_str,
    normalize_canonical_name,
    validate_http_url_or_relpath,
    validate_iso_date,
)

ProficiencyLevel = Literal["L0", "L1", "L2", "L3", "L4", "L5"]
VerificationStatus = Literal["verified", "user_declared", "unverified"]
EvidenceType = Literal[
    "project",
    "certification",
    "coursework",
    "internship",
    "assessment",
    "coding_practice",
    "resume_claim",
    "other",
]

BUILTIN_SKILL_CATEGORIES: tuple[str, ...] = (
    "language",
    "framework",
    "ml_ai",
    "database",
    "cloud_devops",
    "tool",
    "cs_fundamental",
    "soft_skill",
)


def _normalize_category(value: str) -> str:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        raise ValueError("category is required.")
    normalized = normalize_canonical_name(cleaned).replace(" ", "_")
    if len(normalized) > 64:
        raise ValueError("category cannot exceed 64 characters.")
    return normalized


class SkillCreate(BaseModel):
    """Create a skill entry in the candidate's Skills Matrix."""

    display_name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="language", min_length=1, max_length=64)
    proficiency_level: ProficiencyLevel = "L1"
    experience_months: int | None = Field(default=None, ge=0, le=600)
    last_practiced_at: str | None = Field(default=None, max_length=20)
    is_core_target_skill: bool = False
    notes: str | None = Field(default=None, max_length=2000)
    initial_reason: str | None = Field(default=None, max_length=300)

    @field_validator("display_name")
    @classmethod
    def _validate_display_name(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Skill name is required.")
        return cleaned

    @field_validator("category")
    @classmethod
    def _validate_category(cls, value: str) -> str:
        return _normalize_category(value)

    @field_validator("last_practiced_at")
    @classmethod
    def _validate_last_practiced(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "last_practiced_at")

    @field_validator("notes", "initial_reason")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class SkillUpdate(BaseModel):
    """Partial update payload for an existing skill."""

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, min_length=1, max_length=64)
    proficiency_level: ProficiencyLevel | None = None
    experience_months: int | None = Field(default=None, ge=0, le=600)
    last_practiced_at: str | None = Field(default=None, max_length=20)
    is_core_target_skill: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)
    change_reason: str | None = Field(default=None, max_length=300)

    @field_validator("display_name")
    @classmethod
    def _validate_display_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Skill name cannot be blank.")
        return cleaned

    @field_validator("category")
    @classmethod
    def _validate_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_category(value)

    @field_validator("last_practiced_at")
    @classmethod
    def _validate_last_practiced(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "last_practiced_at")

    @field_validator("notes", "change_reason")
    @classmethod
    def _clean_text(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class SkillEvidenceCreate(BaseModel):
    """Link concrete evidence to a skill."""

    evidence_type: EvidenceType
    title: str = Field(..., min_length=1, max_length=200)
    reference_url_or_path: str | None = Field(default=None, max_length=500)
    source_excerpt: str | None = Field(default=None, max_length=2000)
    verification_status: VerificationStatus = "user_declared"
    evidence_date: str | None = Field(default=None, max_length=20)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Evidence title is required.")
        return cleaned

    @field_validator("reference_url_or_path")
    @classmethod
    def _validate_reference(cls, value: str | None) -> str | None:
        return validate_http_url_or_relpath(value, "reference_url_or_path")

    @field_validator("source_excerpt")
    @classmethod
    def _clean_excerpt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("evidence_date")
    @classmethod
    def _validate_evidence_date(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "evidence_date")

    @model_validator(mode="after")
    def _validate_verified_backing(self) -> SkillEvidenceCreate:
        if self.verification_status == "verified" and not (
            self.reference_url_or_path or self.source_excerpt
        ):
            raise ValueError(
                "Verified evidence requires either reference_url_or_path or source_excerpt."
            )
        return self


class SkillEvidenceUpdate(BaseModel):
    """Update an existing skill evidence link."""

    evidence_type: EvidenceType | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    reference_url_or_path: str | None = Field(default=None, max_length=500)
    source_excerpt: str | None = Field(default=None, max_length=2000)
    verification_status: VerificationStatus | None = None
    evidence_date: str | None = Field(default=None, max_length=20)

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("Evidence title cannot be blank.")
        return cleaned

    @field_validator("reference_url_or_path")
    @classmethod
    def _validate_reference(cls, value: str | None) -> str | None:
        return validate_http_url_or_relpath(value, "reference_url_or_path")

    @field_validator("source_excerpt")
    @classmethod
    def _clean_excerpt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("evidence_date")
    @classmethod
    def _validate_evidence_date(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "evidence_date")


class SkillEvidenceResponse(BaseModel):
    """Returned evidence record for a skill."""

    id: int
    skill_id: int
    evidence_type: EvidenceType
    title: str
    reference_url_or_path: str | None = None
    source_excerpt: str | None = None
    verification_status: VerificationStatus
    evidence_date: str | None = None
    verified_at: str | None = None
    created_at: str
    updated_at: str


class SkillProficiencyHistoryResponse(BaseModel):
    """Proficiency transition audit entry."""

    id: int
    skill_id: int
    previous_level: ProficiencyLevel | None = None
    new_level: ProficiencyLevel
    change_reason: str | None = None
    changed_at: str


class SkillResponse(BaseModel):
    """Skill matrix row with computed evidence verification counts."""

    id: int
    canonical_name: str
    display_name: str
    category: str
    proficiency_level: ProficiencyLevel
    experience_months: int | None = None
    last_practiced_at: str | None = None
    is_core_target_skill: bool
    notes: str | None = None
    verification_state: VerificationStatus
    evidence_count: int
    verified_evidence_count: int
    user_declared_count: int
    unverified_count: int
    created_at: str
    updated_at: str


class SkillDetailResponse(SkillResponse):
    """Detailed skill view including linked evidence and proficiency audit history."""

    evidence: list[SkillEvidenceResponse] = Field(default_factory=list)
    history: list[SkillProficiencyHistoryResponse] = Field(default_factory=list)


class SkillsSummaryResponse(BaseModel):
    """Aggregate counts across the candidate's skill matrix."""

    total_skills: int
    verified_skills: int
    user_declared_skills: int
    unverified_skills: int
    core_skills: int
    categories: list[str]
    level_counts: dict[str, int]


class SkillsMatrixResponse(BaseModel):
    """Top-level response for GET /api/v1/skills."""

    skills: list[SkillResponse]
    summary: SkillsSummaryResponse
