"""Pydantic schemas for Candidate Profile and Education management."""

from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator, model_validator

RelocationChoice = Literal["open", "flexible", "no", "unspecified"]
EducationStatusChoice = Literal["current", "completed", "dropped"]
ScoreTypeChoice = Literal["cgpa", "percentage", "none"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _clean_str_list(values: list[str] | None) -> list[str]:
    if not values:
        return []
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        item = raw.strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            cleaned.append(item)
    return cleaned


def _validate_http_url(value: str | None, field_name: str) -> str | None:
    cleaned = _clean_optional_str(value)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be a valid http:// or https:// URL.")
    return cleaned


class CandidateProfileUpsert(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=150)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    linkedin_url: str | None = Field(default=None, max_length=500)
    github_url: str | None = Field(default=None, max_length=500)
    portfolio_url: str | None = Field(default=None, max_length=500)
    current_city: str | None = Field(default=None, max_length=120)
    preferred_locations: list[str] = Field(default_factory=list)
    relocation_preference: RelocationChoice = "unspecified"

    target_roles: list[str] = Field(default_factory=list)
    career_interests: list[str] = Field(default_factory=list)
    preferred_employment_types: list[str] = Field(default_factory=list)
    availability: str | None = Field(default=None, max_length=120)
    career_summary: str | None = Field(default=None, max_length=2000)
    preferred_industries: list[str] = Field(default_factory=list)

    graduation_year: int | None = Field(default=None, ge=1980, le=2040)
    degree: str | None = Field(default=None, max_length=150)
    branch: str | None = Field(default=None, max_length=150)
    university: str | None = Field(default=None, max_length=200)
    cgpa: float | None = Field(default=None, ge=0.0, le=100.0)
    cgpa_scale: float = Field(default=10.0, gt=0.0, le=100.0)
    active_backlogs: int | None = Field(default=None, ge=0, le=50)
    work_authorization: str | None = Field(default=None, max_length=200)

    @field_validator("full_name")
    @classmethod
    def _clean_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("full_name cannot be blank.")
        return cleaned

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str | None) -> str | None:
        cleaned = _clean_optional_str(value)
        if cleaned is not None and not _EMAIL_RE.match(cleaned):
            raise ValueError("email must be a valid email address.")
        return cleaned

    @field_validator("phone", "current_city", "availability", "career_summary", "degree", "branch", "university", "work_authorization")
    @classmethod
    def _trim_optional_strings(cls, value: str | None) -> str | None:
        return _clean_optional_str(value)

    @field_validator("linkedin_url", "github_url", "portfolio_url")
    @classmethod
    def _validate_urls(cls, value: str | None, info) -> str | None:
        return _validate_http_url(value, info.field_name)

    @field_validator(
        "preferred_locations",
        "target_roles",
        "career_interests",
        "preferred_employment_types",
        "preferred_industries",
    )
    @classmethod
    def _clean_lists(cls, value: list[str]) -> list[str]:
        return _clean_str_list(value)

    @model_validator(mode="after")
    def _validate_cgpa_within_scale(self) -> "CandidateProfileUpsert":
        if self.cgpa is not None and self.cgpa > self.cgpa_scale:
            raise ValueError("cgpa cannot exceed cgpa_scale.")
        return self


class CandidateProfileResponse(BaseModel):
    is_initialized: bool = False
    full_name: str = ""
    email: str | None = None
    phone: str | None = None
    linkedin_url: str | None = None
    github_url: str | None = None
    portfolio_url: str | None = None
    current_city: str | None = None
    preferred_locations: list[str] = Field(default_factory=list)
    relocation_preference: RelocationChoice = "unspecified"
    target_roles: list[str] = Field(default_factory=list)
    career_interests: list[str] = Field(default_factory=list)
    preferred_employment_types: list[str] = Field(default_factory=list)
    availability: str | None = None
    career_summary: str | None = None
    preferred_industries: list[str] = Field(default_factory=list)
    graduation_year: int | None = None
    degree: str | None = None
    branch: str | None = None
    university: str | None = None
    cgpa: float | None = None
    cgpa_scale: float = 10.0
    active_backlogs: int | None = None
    work_authorization: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class EducationCreate(BaseModel):
    institution: str = Field(..., min_length=1, max_length=200)
    degree: str = Field(..., min_length=1, max_length=150)
    branch: str | None = Field(default=None, max_length=150)
    start_year: int = Field(..., ge=1980, le=2040)
    end_year: int | None = Field(default=None, ge=1980, le=2045)
    status: EducationStatusChoice = "current"
    score_type: ScoreTypeChoice = "cgpa"
    score_value: float | None = Field(default=None, ge=0.0, le=100.0)
    score_scale: float | None = Field(default=None, gt=0.0, le=100.0)
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("institution", "degree")
    @classmethod
    def _clean_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("branch", "notes")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return _clean_optional_str(value)

    @model_validator(mode="after")
    def _validate_dates_and_score(self) -> "EducationCreate":
        if self.end_year is not None and self.end_year < self.start_year:
            raise ValueError("end_year cannot be earlier than start_year.")
        if self.score_type == "none":
            self.score_value = None
            self.score_scale = None
        elif self.score_type == "percentage":
            self.score_scale = 100.0
            if self.score_value is not None and self.score_value > 100.0:
                raise ValueError("Percentage score cannot exceed 100.")
        elif self.score_type == "cgpa":
            scale = self.score_scale if self.score_scale is not None else 10.0
            self.score_scale = scale
            if self.score_value is not None and self.score_value > scale:
                raise ValueError("CGPA score cannot exceed score_scale.")
        return self


class EducationUpdate(EducationCreate):
    pass


class EducationResponse(BaseModel):
    id: int
    profile_id: int
    institution: str
    degree: str
    branch: str | None = None
    start_year: int
    end_year: int | None = None
    status: EducationStatusChoice
    score_type: ScoreTypeChoice
    score_value: float | None = None
    score_scale: float | None = None
    notes: str | None = None
    created_at: str
    updated_at: str


class ProfileBundleResponse(BaseModel):
    profile: CandidateProfileResponse
    education: list[EducationResponse]
