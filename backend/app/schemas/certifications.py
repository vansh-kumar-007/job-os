"""Pydantic schemas for P5.01 Certifications Manager & Skill Evidence Integration."""

from __future__ import annotations

from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.helpers import clean_optional_str, validate_iso_date

CertificationCategory = Literal[
    "professional_certification",
    "course_completion",
    "participation",
    "micro_credential",
]
CertificationCostType = Literal["free", "free_course_paid_exam", "paid"]
CertificationStatus = Literal[
    "planned",
    "in_progress",
    "completed",
    "verified",
    "expired",
    "inactive",
]
CertificationVerificationStatus = Literal["unverified", "user_declared", "verified"]


def _validate_http_url(value: str | None) -> str | None:
    cleaned = clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ValueError("credential_url must start with http:// or https:// and include a valid host.")
    return cleaned


class CertificationSkillLinkCreate(BaseModel):
    """Link an existing or newly declared skill to a certification."""

    skill_id: int | None = Field(default=None, ge=1)
    skill_name: str | None = Field(default=None, max_length=120)

    @field_validator("skill_name")
    @classmethod
    def _clean_skill_name(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @model_validator(mode="after")
    def _check_target(self) -> CertificationSkillLinkCreate:
        if self.skill_id is None and not self.skill_name:
            raise ValueError("Provide either skill_id or skill_name.")
        return self


class CertificationLinkedSkillResponse(BaseModel):
    id: int
    skill_id: int
    skill_name: str
    proficiency_level: str
    skill_evidence_id: int | None = None
    verification_status: CertificationVerificationStatus
    created_at: str


class CertificationCreate(BaseModel):
    """Create a certification, course completion, or participation credential."""

    name: str = Field(..., min_length=1, max_length=250)
    issuing_organization: str = Field(..., min_length=1, max_length=200)
    category: CertificationCategory = "professional_certification"
    credential_id: str | None = Field(default=None, max_length=180)
    credential_url: str | None = Field(default=None, max_length=1000)
    issue_date: str | None = Field(default=None, max_length=20)
    expiry_date: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=3000)
    cost_type: CertificationCostType = "free"
    cost_inr: float = Field(default=0.0, ge=0.0, le=1000000.0)
    status: CertificationStatus = "planned"
    notes: str | None = Field(default=None, max_length=2000)
    skill_ids: list[int] = Field(default_factory=list)
    skill_names: list[str] = Field(default_factory=list)
    confirm_verified: bool = False

    @field_validator("name", "issuing_organization")
    @classmethod
    def _clean_required(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("credential_id", "description", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("credential_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @field_validator("issue_date", "expiry_date")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")

    @model_validator(mode="after")
    def _validate_verification_and_dates(self) -> CertificationCreate:
        if self.issue_date and self.expiry_date and self.expiry_date < self.issue_date:
            raise ValueError("expiry_date cannot be earlier than issue_date.")
        if self.confirm_verified and not (self.credential_url or self.credential_id):
            raise ValueError(
                "Verified status requires a credential_url, credential_id, or uploaded certificate file."
            )
        if self.status == "verified" and not self.confirm_verified:
            raise ValueError(
                "Cannot set status='verified' directly without explicit confirm_verified=true and proof."
            )
        return self


class CertificationUpdate(BaseModel):
    """Partial update to an existing certification."""

    name: str | None = Field(default=None, min_length=1, max_length=250)
    issuing_organization: str | None = Field(default=None, min_length=1, max_length=200)
    category: CertificationCategory | None = None
    credential_id: str | None = Field(default=None, max_length=180)
    credential_url: str | None = Field(default=None, max_length=1000)
    issue_date: str | None = Field(default=None, max_length=20)
    expiry_date: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=3000)
    cost_type: CertificationCostType | None = None
    cost_inr: float | None = Field(default=None, ge=0.0, le=1000000.0)
    status: CertificationStatus | None = None
    confirm_verified: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("name", "issuing_organization", "credential_id", "description", "notes")
    @classmethod
    def _clean_opt(cls, value: str | None) -> str | None:
        return clean_optional_str(value)

    @field_validator("credential_url")
    @classmethod
    def _validate_url(cls, value: str | None) -> str | None:
        return _validate_http_url(value)

    @field_validator("issue_date", "expiry_date")
    @classmethod
    def _validate_dates(cls, value: str | None) -> str | None:
        return validate_iso_date(value, "date")


class CertificationDocumentUploadRequest(BaseModel):
    """JSON-safe base64 upload for a certificate PDF or image stored in Career_Vault/Certificates."""

    filename: str = Field(..., min_length=1, max_length=200)
    content_base64: str = Field(..., min_length=4)

    @field_validator("filename")
    @classmethod
    def _clean_fn(cls, value: str) -> str:
        cleaned = clean_optional_str(value)
        if not cleaned:
            raise ValueError("filename is required.")
        return cleaned


class CertificationResponse(BaseModel):
    """Serialized certification record including document proof and linked skills."""

    id: int
    name: str
    issuing_organization: str
    category: CertificationCategory
    credential_id: str | None = None
    credential_url: str | None = None
    issue_date: str | None = None
    expiry_date: str | None = None
    description: str | None = None
    cost_type: CertificationCostType
    cost_inr: float
    is_free: bool
    status: CertificationStatus
    verification_status: CertificationVerificationStatus
    verified_at: str | None = None
    certificate_rel_path: str | None = None
    certificate_original_filename: str | None = None
    certificate_mime_type: str | None = None
    certificate_size_bytes: int | None = None
    certificate_sha256: str | None = None
    certificate_download_url: str | None = None
    notes: str | None = None
    linked_skills: list[CertificationLinkedSkillResponse] = Field(default_factory=list)
    created_at: str
    updated_at: str
