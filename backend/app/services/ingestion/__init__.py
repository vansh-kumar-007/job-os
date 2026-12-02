"""Shared normalized job ingestion models and persistence utilities."""

from app.services.ingestion.models import NormalizedJobCandidate
from app.services.ingestion.normalizer import (
    build_normalized_candidate,
    detect_seniority,
    evaluate_india_remote_eligibility,
    map_employment_type_value,
    map_work_mode_value,
    parse_flexible_date,
    parse_raw_salary_text,
)
from app.services.ingestion.persistence import (
    CandidateDbClassification,
    classify_candidate_against_db,
    upsert_normalized_candidate,
)

__all__ = [
    "CandidateDbClassification",
    "NormalizedJobCandidate",
    "build_normalized_candidate",
    "classify_candidate_against_db",
    "detect_seniority",
    "evaluate_india_remote_eligibility",
    "map_employment_type_value",
    "map_work_mode_value",
    "parse_flexible_date",
    "parse_raw_salary_text",
    "upsert_normalized_candidate",
]
