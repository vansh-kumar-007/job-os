"""Pydantic v2 schemas for P7.04 PDF Quality Assurance, Links, Spelling & JD Coverage."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


PageLimitPolicy = Literal[
    "exact_one_page",
    "max_one_page",
    "max_two_pages",
    "no_strict_limit",
]

QACheckStatus = Literal["passed", "warning", "failed", "blocked", "not_applicable"]
QAOverallStatus = Literal["passed", "passed_with_warnings", "failed", "blocked", "not_run"]
LinkValidationStatus = Literal[
    "valid_syntax",
    "insecure_http",
    "malformed",
    "duplicate",
    "internal_dest",
    "reachable",
    "broken_not_found",
    "unverified",
    "ssrf_blocked",
]


class QACheckResult(BaseModel):
    check_key: str
    title: str
    status: QACheckStatus
    blocking: bool = False
    summary: str
    details: list[str] = Field(default_factory=list)


class PDFHyperlinkFinding(BaseModel):
    page_number: int
    display_text: str | None = None
    destination_url: str
    link_type: str
    validation_status: LinkValidationStatus
    failure_reason: str | None = None
    external_http_status: int | None = None


class SpellingFinding(BaseModel):
    word: str
    page_number: int
    kind: Literal["likely_spelling_error", "unknown_word"]
    context_excerpt: str
    suggestions: list[str] = Field(default_factory=list)


class JDKeywordMatchItem(BaseModel):
    requirement_id: int
    display_label: str
    classification: str
    category_group: str
    match_status: Literal[
        "exact_match",
        "normalized_or_synonym_match",
        "missing_from_pdf",
    ]
    found_pages: list[int] = Field(default_factory=list)
    matched_phrase: str | None = None
    evidence_classification: str | None = None
    in_pdf_without_verified_evidence: bool = False
    evidenced_but_missing_from_pdf: bool = False


class JDKnowledgeCoverageReport(BaseModel):
    job_id: int
    job_title: str
    is_ats_score: Literal[False] = False
    disclaimer: str = (
        "PDF keyword coverage checks textual occurrence against extracted JD requirements ONLY. "
        "This is NOT an employer ATS score, and keyword stuffing without real evidence is harmful."
    )
    formula_description: str = "Matched requirements (exact + normalized/synonym) / Total JD requirements"
    total_requirements: int = 0
    matched_count: int = 0
    missing_count: int = 0
    coverage_pct: float = 0.0
    items: list[JDKeywordMatchItem] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    evidenced_but_missing_from_pdf: list[str] = Field(default_factory=list)
    in_pdf_without_verified_evidence: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class PdfQaRunRequest(BaseModel):
    target_kind: Literal["tailored_version", "resume_document"]
    tailored_version_id: int | None = Field(default=None, ge=1)
    resume_document_id: int | None = Field(default=None, ge=1)
    job_id: int | None = Field(default=None, ge=1)
    page_limit_policy: PageLimitPolicy = "max_one_page"
    strict_page_limit: bool = False
    check_external_links: bool = False
    max_external_checks: int = Field(default=8, ge=1, le=20)


class PdfQaRunResponse(BaseModel):
    id: int
    target_kind: Literal["tailored_version", "resume_document"]
    tailored_version_id: int | None = None
    resume_document_id: int | None = None
    job_id: int | None = None
    agent_run_id: int | None = None
    pdf_rel_path: str
    pdf_sha256: str
    is_stale_hash: bool = False
    qa_policy_version: str
    page_limit_policy: PageLimitPolicy
    strict_page_limit: bool
    check_external_links: bool
    overall_status: QAOverallStatus
    page_count: int | None = None
    text_char_count: int
    extracted_text_preview: str = ""
    extracted_text_rel_path: str | None = None
    json_report_rel_path: str | None = None
    markdown_report_rel_path: str | None = None
    checks: list[QACheckResult] = Field(default_factory=list)
    hyperlinks: list[PDFHyperlinkFinding] = Field(default_factory=list)
    spelling_findings: list[SpellingFinding] = Field(default_factory=list)
    coverage_report: JDKnowledgeCoverageReport | None = None
    warnings: list[str] = Field(default_factory=list)
    blocking_errors: list[str] = Field(default_factory=list)
    summary_text: str
    created_at: str


class CustomDictionaryTermCreate(BaseModel):
    term: str = Field(..., min_length=1, max_length=80)
    category: Literal["user_custom", "technical", "company", "name"] = "user_custom"
    notes: str | None = Field(default=None, max_length=300)


class CustomDictionaryTermResponse(BaseModel):
    id: int
    term: str
    normalized_term: str
    category: str
    notes: str | None = None
    created_at: str


class PdfQaHistoryResponse(BaseModel):
    target_kind: Literal["tailored_version", "resume_document"]
    target_id: int
    current_pdf_sha256: str | None = None
    latest_run: PdfQaRunResponse | None = None
    latest_passed_run: PdfQaRunResponse | None = None
    history: list[PdfQaRunResponse] = Field(default_factory=list)
