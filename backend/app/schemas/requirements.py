"""Pydantic schemas for Structured Job Requirements Storage and Traceability."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.helpers import clean_optional_str, normalize_canonical_name

CategoryGroup = Literal["technical", "educational", "experience", "other"]
RequirementClassification = Literal["mandatory", "preferred", "optional", "needs_review"]
ExtractionConfidence = Literal["high", "medium", "low", "manual"]

TechnicalSubcategory = Literal[
    "language",
    "framework",
    "library",
    "database",
    "ai_ml",
    "llm",
    "tool",
    "cloud",
    "backend",
    "frontend",
    "cs_fundamental",
    "other_technical",
]
EducationalSubcategory = Literal[
    "degree",
    "branch",
    "university",
    "graduation_year",
    "min_cgpa",
    "cgpa_scale",
    "backlog_policy",
    "other_academic",
]
ExperienceSubcategory = Literal[
    "min_yoe",
    "max_yoe",
    "internship",
    "work_experience",
    "fresher_eligibility",
    "project_experience",
]
OtherSubcategory = Literal[
    "location",
    "relocation",
    "work_authorization",
    "employment_type",
    "communication",
    "availability",
    "other_condition",
]
RequirementSubcategory = (
    TechnicalSubcategory | EducationalSubcategory | ExperienceSubcategory | OtherSubcategory
)

SUBCATEGORY_TO_GROUP: dict[str, CategoryGroup] = {
    "language": "technical",
    "framework": "technical",
    "library": "technical",
    "database": "technical",
    "ai_ml": "technical",
    "llm": "technical",
    "tool": "technical",
    "cloud": "technical",
    "backend": "technical",
    "frontend": "technical",
    "cs_fundamental": "technical",
    "other_technical": "technical",
    "degree": "educational",
    "branch": "educational",
    "university": "educational",
    "graduation_year": "educational",
    "min_cgpa": "educational",
    "cgpa_scale": "educational",
    "backlog_policy": "educational",
    "other_academic": "educational",
    "min_yoe": "experience",
    "max_yoe": "experience",
    "internship": "experience",
    "work_experience": "experience",
    "fresher_eligibility": "experience",
    "project_experience": "experience",
    "location": "other",
    "relocation": "other",
    "work_authorization": "other",
    "employment_type": "other",
    "communication": "other",
    "availability": "other",
    "other_condition": "other",
}


class RequirementCreate(BaseModel):
    """Manual creation payload for a structured job requirement."""

    category_group: CategoryGroup
    subcategory: RequirementSubcategory
    classification: RequirementClassification = "needs_review"
    display_label: str = Field(..., min_length=1, max_length=200)
    normalized_key: str | None = Field(default=None, max_length=120)
    value_text: str | None = Field(default=None, max_length=300)
    value_numeric: float | None = None
    value_unit_or_scale: str | None = Field(default=None, max_length=64)
    source_excerpt: str | None = Field(default=None, max_length=1000)
    source_section: str = Field(default="manual_entry", max_length=64)
    extraction_confidence: ExtractionConfidence = "manual"
    user_confirmed: bool = True
    matched_skill_id: int | None = Field(default=None, ge=1)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("display_label")
    @classmethod
    def _validate_label(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("display_label is required.")
        return cleaned

    @field_validator(
        "normalized_key",
        "value_text",
        "value_unit_or_scale",
        "source_excerpt",
        "notes",
    )
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @model_validator(mode="after")
    def _validate_group_pair(self) -> RequirementCreate:
        expected_group = SUBCATEGORY_TO_GROUP.get(self.subcategory)
        if expected_group != self.category_group:
            raise ValueError(
                f"Subcategory '{self.subcategory}' belongs to group '{expected_group}', not '{self.category_group}'."
            )
        if not self.normalized_key:
            self.normalized_key = normalize_canonical_name(self.display_label)
        else:
            self.normalized_key = normalize_canonical_name(self.normalized_key)
        return self


class RequirementUpdate(BaseModel):
    """Partial update payload for editing, reclassifying, or confirming a requirement."""

    category_group: CategoryGroup | None = None
    subcategory: RequirementSubcategory | None = None
    classification: RequirementClassification | None = None
    display_label: str | None = Field(default=None, min_length=1, max_length=200)
    normalized_key: str | None = Field(default=None, max_length=120)
    value_text: str | None = Field(default=None, max_length=300)
    value_numeric: float | None = None
    value_unit_or_scale: str | None = Field(default=None, max_length=64)
    source_excerpt: str | None = Field(default=None, max_length=1000)
    source_section: str | None = Field(default=None, max_length=64)
    extraction_confidence: ExtractionConfidence | None = None
    user_confirmed: bool | None = None
    matched_skill_id: int | None = Field(default=None, ge=1)
    unlink_skill: bool = False
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("display_label")
    @classmethod
    def _validate_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_optional_str(value)
        if cleaned is None:
            raise ValueError("display_label cannot be blank.")
        return cleaned

    @field_validator(
        "normalized_key",
        "value_text",
        "value_unit_or_scale",
        "source_excerpt",
        "notes",
    )
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)


class RequirementExtractRequest(BaseModel):
    """Trigger deterministic requirement extraction from saved job description."""

    replace_unconfirmed: bool = True


class RequirementResponse(BaseModel):
    """Returned structured requirement record with optional Skills Matrix link status."""

    id: int
    job_id: int
    category_group: CategoryGroup
    subcategory: RequirementSubcategory
    classification: RequirementClassification
    normalized_key: str
    display_label: str
    value_text: str | None = None
    value_numeric: float | None = None
    value_unit_or_scale: str | None = None
    source_excerpt: str | None = None
    source_section: str
    extraction_confidence: ExtractionConfidence
    user_confirmed: bool
    matched_skill_id: int | None = None
    matched_skill_name: str | None = None
    matched_skill_level: str | None = None
    notes: str | None = None
    extracted_at: str
    updated_at: str


class RequirementsSummary(BaseModel):
    """Counts per classification and category group for a job's requirements."""

    total: int
    mandatory: int
    preferred: int
    optional: int
    needs_review: int
    confirmed: int
    by_group: dict[str, int]


class JobRequirementsBundleResponse(BaseModel):
    """All structured requirements and summary metrics for a single job."""

    job_id: int
    requirements: list[RequirementResponse]
    summary: RequirementsSummary
