"""Pydantic schemas for P5.04 Deterministic Project-to-Job Relevance Ranking."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

RankingStatus = Literal[
    "ranked",
    "no_strong_match",
    "unavailable_no_analyzed_projects",
]
RankingTier = Literal[
    "strong_match",
    "moderate_match",
    "weak_match",
    "low_relevance",
]


class ProjectRankingRequest(BaseModel):
    top_n: int = Field(default=5, ge=1, le=20)
    include_archived: bool = False


class ProjectRankingFactorResponse(BaseModel):
    factor_key: str
    factor_label: str
    max_weight: float
    earned_points: float
    evidence_items: list[str] = Field(default_factory=list)
    missing_items: list[str] = Field(default_factory=list)
    explanation: str


class RankedProjectItemResponse(BaseModel):
    id: int | None = None
    repository_id: int
    snapshot_id: int
    full_name: str
    repo_name: str
    html_url: str
    category: str
    primary_architecture: str | None = None
    rank_position: int
    relevance_score: float
    tier: RankingTier
    recommended_for_resume: bool
    matched_requirements: list[str] = Field(default_factory=list)
    partial_matches: list[str] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    verified_talking_points: list[str] = Field(default_factory=list)
    caution_notes: list[str] = Field(default_factory=list)
    explanation_summary: str
    factors: list[ProjectRankingFactorResponse] = Field(default_factory=list)


class PortfolioSkillGapItem(BaseModel):
    canonical_name: str
    display_label: str
    classification: str


class JobProjectRankingReportResponse(BaseModel):
    run_id: int | None = None
    job_id: int
    job_title: str
    company_name: str
    formula_version: str
    ranking_status: RankingStatus
    status_message: str
    analyzed_repos_considered: int
    top_recommended_count: int
    evaluated_at: str | None = None
    rankings: list[RankedProjectItemResponse] = Field(default_factory=list)
    portfolio_skill_gaps: list[PortfolioSkillGapItem] = Field(default_factory=list)
    tailoring_brief: dict[str, Any] = Field(default_factory=dict)
