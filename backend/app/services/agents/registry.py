"""Central Task Registry coordinating implemented deterministic handlers & registered AI tasks."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.exceptions import NotFoundError
from app.schemas.assessments_planner import (
    AssessmentAttemptSubmitRequest,
    StudyPlanGenerateRequest,
    StudyPlanReplanRequest,
)
from app.schemas.benchmarks import BenchmarkRunCreateRequest
from app.schemas.company_research import CompanyResearchRunRequest
from app.schemas.learning_tracks import GenerateStarterTrackRequest
from app.schemas.project_deep_dives import ProjectDeepDiveGenerateRequest
from app.schemas.project_ranking import ProjectRankingRequest
from app.schemas.resume_qa import PdfQaRunRequest
from app.services import (
    assessments_service,
    company_research_service,
    cover_letter_service,
    dedup_service,
    eligibility_service,
    learning_tracks_service,
    project_analysis_service,
    project_deep_dive_service,
    latex_tailoring_service,
    project_ranking_service,
    requirements_service,
    resources_service,
    resume_intelligence_service,
    resume_qa_service,
    resume_version_service,
    scoring_service,
    skill_gap_service,
    search_service,
    study_planner_service,
)
from app.services.agents import benchmark_service
from app.services.agents.execution_context import ExecutionContext
from app.services.agents.execution_policy import (
    POLICY_CLOUD_WITH_APPROVAL,
    POLICY_DETERMINISTIC_ONLY,
    POLICY_LOCAL_FIRST,
)
from app.services.agents.task_definition import TaskDefinition


# --- Input / Output Schemas for Built-In Orchestrated Tasks ---


class JobIdTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)


class RepoIdTaskInput(BaseModel):
    repository_id: int = Field(..., ge=1)


class CompanyResearchTaskInput(BaseModel):
    company_id: int = Field(..., ge=1)
    urls: list[str] = Field(default_factory=list)
    execution_mode: str = "deterministic"
    discover_subpages: bool = False
    max_sources: int = Field(default=6, ge=1, le=10)
    approval_token: str | None = None


class CompanyIdTaskInput(BaseModel):
    company_id: int = Field(..., ge=1)


class WorkspaceSyncTaskInput(BaseModel):
    company_id: int = Field(..., ge=1)
    mode: str = "apply"
    conflict_policy: str = "preserve_local"


class ExtractRequirementsTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)
    replace_unconfirmed: bool = True


class SearchTaskInput(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit_per_group: int = Field(default=6, ge=1, le=20)


class BenchmarkRunTaskInput(BaseModel):
    models: list[str] = Field(default_factory=list)
    categories: list[str] = Field(
        default_factory=lambda: [
            "basic_reasoning",
            "structured_json",
            "jd_understanding",
            "summarization",
            "technical_explanation",
        ]
    )
    repetitions: int = Field(default=2, ge=1, le=5)
    warmup_enabled: bool = True
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    min_free_ram_gb: float = Field(default=0.75, ge=0.1, le=16.0)
    min_free_disk_gb: float = Field(default=0.25, ge=0.05, le=50.0)


class TailorResumeTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)
    use_local_ollama: bool = False
    max_changes: int = Field(default=6, ge=1, le=20)


class VersionDiffSummaryTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)
    version_id: int = Field(..., ge=1)


class VersionTransitionTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)
    version_id: int = Field(..., ge=1)
    action: str
    actor: str = "user"
    reason: str | None = None
    acknowledge_warnings: bool = False
    acknowledged_warnings: list[str] = Field(default_factory=list)
    application_id: int | None = None
    supersede_prior_approved: bool = True
    superseded_by_version_id: int | None = None


class CoverLetterGenerateTaskInput(BaseModel):
    job_id: int = Field(..., ge=1)
    tailored_version_id: int | None = None
    tone: str = "professional_direct"
    user_motivation: str | None = None
    include_likely_company_claims: bool = True
    exclude_unverified_company_claims: bool = True
    use_local_ollama: bool = False


class SkillGapAggregateTaskInput(BaseModel):
    job_scope: str = "active"
    selected_job_ids: list[int] = Field(default_factory=list)
    exclude_statuses: list[str] = Field(
        default_factory=lambda: ["rejected", "withdrawn", "job_closed"]
    )
    include_non_extracted_jobs: bool = True


class GenerateStarterTrackTaskInput(GenerateStarterTrackRequest):
    pass


class AssessmentEvaluateTaskInput(BaseModel):
    assessment_id: int = Field(..., ge=1)
    answers: list[dict[str, Any]] = Field(..., min_length=1)


class OllamaDraftQuestionsTaskInput(BaseModel):
    assessment_id: int = Field(..., ge=1)
    subtopic: str | None = Field(default=None, max_length=120)
    count: int = Field(default=3, ge=1, le=5)


class StudyPlanGenerateTaskInput(StudyPlanGenerateRequest):
    pass


class StudyPlanReplanTaskInput(StudyPlanReplanRequest):
    pass


class ProjectDeepDiveGenerateTaskInput(ProjectDeepDiveGenerateRequest):
    pass


class DedupScanTaskInput(BaseModel):
    min_score: float = Field(default=55.0, ge=0.0, le=100.0)
    include_similar: bool = False


class PublicSummaryTaskInput(BaseModel):
    topic: str = Field(..., min_length=2, max_length=200)
    public_text: str = Field(..., min_length=10, max_length=8000)


class CareerDraftTaskInput(BaseModel):
    prompt_goal: str = Field(..., min_length=3, max_length=500)
    candidate_context: dict[str, Any] = Field(default_factory=dict)


class GenericStructuredResult(BaseModel):
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    referenced_job_ids: list[int] = Field(default_factory=list)
    referenced_repository_ids: list[int] = Field(default_factory=list)
    referenced_skill_ids: list[int] = Field(default_factory=list)


class MockInterviewEvaluateTaskInput(BaseModel):
    session_id: int
    session_question_id: int
    category: str
    topic: str
    difficulty: str
    question_text: str
    expected_answer_format: str
    key_concepts: list[str] = Field(default_factory=list)
    rubric_dimensions: list[dict[str, Any]] = Field(default_factory=list)
    submitted_answer: str = Field(..., min_length=1, max_length=20000)


class MockEvalDimensionOutput(BaseModel):
    dimension_key: str
    score_0_to_5: float = Field(ge=0.0, le=5.0)
    rationale: str = ""


class MockInterviewEvaluateOutput(BaseModel):
    summary: str = "Mock interview evaluation completed."
    dimension_scores: list[MockEvalDimensionOutput] = Field(default_factory=list)
    strengths: list[str] = Field(default_factory=list)
    missing_concepts: list[str] = Field(default_factory=list)
    misconceptions: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    better_structure_hint: str | None = None
    follow_up_questions: list[str] = Field(default_factory=list)


class OutreachDraftTaskInput(BaseModel):
    purpose: str
    channel: str
    tone: str
    length_preference: str
    contact_name: str | None = None
    contact_email: str | None = None
    contact_role_summary: str = ""
    company_name: str | None = None
    job_title: str | None = None
    candidate_name: str | None = None
    email: str | None = None
    university: str | None = None
    has_confirmed_prior_interaction: bool = False
    prior_interaction_summary: str | None = None
    verified_facts: list[str] = Field(default_factory=list)
    verified_company_claims: list[str] = Field(default_factory=list)
    user_talking_points: str | None = None
    drafting_rules: list[str] = Field(default_factory=list)


class OutreachDraftLlmOutput(BaseModel):
    summary: str = "Outreach draft generated."
    subject: str | None = None
    body: str = Field(..., min_length=5, max_length=12000)
    used_fact_keys: list[str] = Field(default_factory=list)
    placeholders_used: list[str] = Field(default_factory=list)


class FuturePlaceholderInput(BaseModel):
    target_id: int | None = None
    notes: str | None = None


class TextSummaryOutput(BaseModel):
    summary: str
    key_points: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


# --- Deterministic Domain Service Adapters (Never duplicate business logic!) ---


def _handle_eligibility(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    res = eligibility_service.evaluate_job_eligibility(ctx.db, job_id)
    return {
        "summary": f"Eligibility evaluated: {res.overall_status} ({len(res.items)} criteria checked).",
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_fit_score(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    res = scoring_service.evaluate_job_fit(ctx.db, job_id)
    return {
        "summary": f"Job fit score computed: {res.fit_score}/100 ({res.priority_recommendation}).",
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_extract_requirements(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    replace_unconfirmed = bool(payload.get("replace_unconfirmed", True))
    res = requirements_service.extract_job_requirements(
        ctx.db, job_id, replace_unconfirmed=replace_unconfirmed
    )
    return {
        "summary": f"Extracted {len(res.requirements)} structured job requirements.",
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_rank_projects(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    res = project_ranking_service.rank_projects_for_job(
        ctx.db, job_id, payload=ProjectRankingRequest()
    )
    return {
        "summary": res.status_message,
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
        "referenced_repository_ids": [r.repository_id for r in res.rankings],
    }


def _handle_analyze_repo(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    if ctx.vault is None:
        raise ValueError("WorkspaceVaultManager is required for static repository analysis.")
    repo_id = int(payload["repository_id"])
    res = project_analysis_service.analyze_repository(ctx.db, ctx.vault, repo_id)
    return {
        "summary": res.snapshot.summary_text if res.snapshot else f"Analyzed {res.full_name}",
        "data": res.model_dump(),
        "referenced_repository_ids": [repo_id],
    }


def _handle_dedup_scan(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    res = dedup_service.scan_duplicate_candidates(
        ctx.db,
        min_score=float(payload.get("min_score", 55.0)),
        include_similar=bool(payload.get("include_similar", False)),
    )
    return {
        "summary": f"Evaluated {res.pairs_evaluated} pairs ({res.candidates_created} new, {res.candidates_updated} updated).",
        "data": res.model_dump(),
    }


def _handle_extract_jd_intelligence(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    replace_unconfirmed = bool(payload.get("replace_unconfirmed", True))
    res = resume_intelligence_service.analyze_job_resume_intelligence(
        ctx.db,
        job_id,
        replace_unconfirmed=replace_unconfirmed,
        agent_run_id=ctx.run_id,
    )
    return {
        "summary": (
            f"Resume intelligence analyzed job #{job_id}: {len(res.items)} requirements, "
            f"{res.coverage.coverage_estimate_pct}% internal evidence coverage."
        ),
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_tailor_latex_resume(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    from app.schemas.resume_tailoring import GenerateTailorDraftRequest

    job_id = int(payload["job_id"])
    req = GenerateTailorDraftRequest(
        use_local_ollama=bool(payload.get("use_local_ollama", False)),
        max_changes=int(payload.get("max_changes", 6)),
    )
    res = latex_tailoring_service.generate_tailor_draft(
        ctx.db,
        ctx.vault,
        ctx.settings,
        job_id,
        req,
        agent_run_id=ctx.run_id,
        ollama_transport=ctx.ollama_transport,
    )
    return {
        "summary": (
            f"Generated format-preserving LaTeX tailor draft #{res.id} for job #{job_id}: "
            f"{len(res.changes)} proposed change(s), status={res.status}."
        ),
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_pdf_qa(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    req = PdfQaRunRequest(**payload)
    res = resume_qa_service.run_pdf_qa(
        ctx.db,
        ctx.vault,
        ctx.settings,
        req,
        agent_run_id=ctx.run_id,
        http_transport=ctx.web_transport,
    )
    ref_jobs = [res.job_id] if res.job_id is not None else []
    return {
        "summary": res.summary_text,
        "data": res.model_dump(),
        "referenced_job_ids": ref_jobs,
    }


def _handle_version_diff_summary(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    version_id = int(payload["version_id"])
    summary = resume_version_service.regenerate_version_diff_summary(
        ctx.db, ctx.vault, job_id, version_id
    )
    return {
        "summary": f"Generated readable diff summary for tailored resume v{summary.version_number} (job #{job_id}).",
        "data": summary.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_version_transition(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    from app.schemas.resume_tailoring import ResumeVersionTransitionRequest

    job_id = int(payload["job_id"])
    version_id = int(payload["version_id"])
    req = ResumeVersionTransitionRequest(
        action=payload["action"],
        actor=str(payload.get("actor") or "user"),
        reason=payload.get("reason"),
        acknowledge_warnings=bool(payload.get("acknowledge_warnings", False)),
        acknowledged_warnings=list(payload.get("acknowledged_warnings") or []),
        application_id=payload.get("application_id"),
        supersede_prior_approved=bool(payload.get("supersede_prior_approved", True)),
        superseded_by_version_id=payload.get("superseded_by_version_id"),
    )
    res = resume_version_service.transition_version_status(
        ctx.db, ctx.vault, job_id, version_id, req
    )
    return {
        "summary": f"Transitioned tailored resume v{res.version.version_number} (job #{job_id}) to '{res.version.version_status}'.",
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_generate_cover_letter(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    from app.schemas.cover_letters import CoverLetterGenerateRequest

    job_id = int(payload["job_id"])
    req = CoverLetterGenerateRequest(
        tailored_version_id=payload.get("tailored_version_id"),
        tone=str(payload.get("tone") or "professional_direct"),
        user_motivation=payload.get("user_motivation"),
        include_likely_company_claims=bool(payload.get("include_likely_company_claims", True)),
        exclude_unverified_company_claims=bool(payload.get("exclude_unverified_company_claims", True)),
        use_local_ollama=bool(payload.get("use_local_ollama", False)),
    )
    res = cover_letter_service.generate_cover_letter(
        ctx.db,
        ctx.vault,
        ctx.settings,
        job_id,
        req,
        agent_run_id=ctx.run_id,
        ollama_transport=ctx.ollama_transport,
    )
    return {
        "summary": (
            f"Generated cover letter v{res.version_number} for job #{job_id} "
            f"({res.provider}, {len(res.evidence_manifest)} evidence item(s), {len(res.ungrounded_sentences)} flagged)."
        ),
        "data": res.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_review_cover_letter_evidence(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    job_id = int(payload["job_id"])
    ws = cover_letter_service.get_cover_letter_workspace(ctx.db, job_id)
    return {
        "summary": (
            f"Inspected cover letter grounding for job #{job_id}: {len(ws.cover_letters)} draft(s), "
            f"{ws.verified_claims_available} Verified / {ws.likely_claims_available} Likely / {ws.unverified_claims_excluded} excluded Unverified claims."
        ),
        "data": ws.model_dump(),
        "referenced_job_ids": [job_id],
    }


def _handle_aggregate_skill_gaps(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    from app.schemas.skill_gaps import SkillGapAggregateRequest

    req = SkillGapAggregateRequest(**payload)
    res = skill_gap_service.aggregate_cross_job_skill_gaps(
        ctx.db, req, agent_run_id=ctx.run_id
    )
    return {
        "summary": (
            f"Aggregated {res.summary.total_skills} normalized skill(s) across "
            f"{res.eligible_jobs_count}/{res.total_jobs_considered} jobs "
            f"({res.summary.critical_or_high} critical/high priority gaps)."
        ),
        "data": res.model_dump(),
        "referenced_job_ids": [
            j.job_id for it in res.items for j in it.contributing_jobs
        ][:50],
    }


def _handle_generate_starter_track(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    req = GenerateStarterTrackRequest(**payload)
    res = learning_tracks_service.create_or_get_shared_track(ctx.db, req)
    action = "Reused" if res.reused_existing_track else "Created"
    return {
        "summary": (
            f"{action} shared track #{res.id} for {res.title} "
            f"({len(res.linked_jobs)} linked job(s), target {res.target_level})."
        ),
        "data": res.model_dump(),
        "referenced_job_ids": [jl.job_id for jl in res.linked_jobs[:50]],
        "referenced_skill_ids": [res.skill_id] if res.skill_id is not None else [],
    }


def _handle_evaluate_assessment_attempt(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    assessment_id = int(payload["assessment_id"])
    req = AssessmentAttemptSubmitRequest(answers=payload["answers"])
    res = assessments_service.evaluate_assessment_attempt(
        ctx.db, assessment_id, req, agent_run_id=ctx.run_id
    )
    return {
        "summary": (
            f"Graded assessment #{assessment_id} ({res.canonical_key}): "
            f"{res.objective_score_pct if res.objective_score_pct is not None else 'N/A'}% "
            f"({'PASS' if res.passed_threshold else 'REVIEW'}), zero auto-promotion."
        ),
        "data": res.model_dump(),
        "referenced_skill_ids": [res.skill_id] if res.skill_id is not None else [],
    }


def _handle_draft_questions_ollama(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    from app.schemas.assessments_planner import OllamaDraftQuestionsRequest

    assessment_id = int(payload["assessment_id"])
    req = OllamaDraftQuestionsRequest(
        subtopic=payload.get("subtopic"),
        count=int(payload.get("count", 3)),
    )
    res = assessments_service.draft_questions_with_ollama(
        ctx.db,
        ctx.settings,
        assessment_id,
        req,
        ollama_transport=ctx.ollama_transport,
    )
    return {
        "summary": f"Saved unreviewed local Ollama draft questions on assessment #{assessment_id} ({res.unreviewed_ai_count} awaiting user review).",
        "data": res.model_dump(),
        "referenced_skill_ids": [res.skill_id] if res.skill_id is not None else [],
    }


def _handle_generate_study_plan(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    req = StudyPlanGenerateRequest(**payload)
    res = study_planner_service.generate_study_plan(ctx.db, req)
    return {
        "summary": (
            f"Generated {res.planned_sessions_created} study session(s) "
            f"({res.total_scheduled_minutes} min across {res.start_date}..{res.end_date}, tz={res.timezone_name})."
        ),
        "data": res.model_dump(),
    }


def _handle_replan_study_schedule(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    req = StudyPlanReplanRequest(**payload)
    res = study_planner_service.replan_study_schedule(ctx.db, req)
    mode = "Previewed" if res.preview_only else "Applied"
    return {
        "summary": (
            f"{mode} adaptive study replan: {res.planned_sessions_created} session(s), "
            f"{res.missed_sessions_rescheduled} missed shifted, "
            f"{res.preserved_completed_sessions} completed & {res.preserved_manual_sessions} manual preserved."
        ),
        "data": res.model_dump(),
    }


def _handle_generate_project_deep_dive(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    req = ProjectDeepDiveGenerateRequest(**payload)
    res = project_deep_dive_service.generate_project_deep_dive(
        ctx.db,
        ctx.settings,
        req,
        agent_run_id=ctx.run_id,
        ollama_transport=ctx.ollama_transport,
    )
    return {
        "summary": (
            f"Generated evidence-backed project deep-dive v{res.version_number} for {res.repository_full_name} "
            f"({res.generation_mode}, {len(res.claims)} traced claim(s), {len(res.warnings)} notice(s))."
        ),
        "data": res.model_dump(),
        "referenced_repository_ids": [res.repository_id],
        "referenced_job_ids": [res.job_id] if res.job_id is not None else [],
    }


def _handle_evaluate_mock_interview(
    ctx: ExecutionContext, payload: dict[str, Any]
) -> dict[str, Any]:
    from app.services import interview_evaluation_service

    sq_id = int(payload["session_question_id"])
    with ctx.db.connection() as conn:
        sq_row = conn.execute(
            "SELECT * FROM mock_interview_session_questions WHERE id = ?;", (sq_id,)
        ).fetchone()
        if sq_row is None:
            raise ValueError(f"Session question {sq_id} not found.")
        res = interview_evaluation_service.evaluate_answer_deterministic(
            sq_row, str(payload["submitted_answer"])
        )
    return {
        "summary": f"Deterministic rubric evaluation ({res['overall_score_pct']}%).",
        "dimension_scores": [
            {
                "dimension_key": d.dimension_key,
                "score_0_to_5": d.score_0_to_5,
                "rationale": d.rationale,
            }
            for d in res["dimension_scores"]
        ],
        "strengths": res["strengths"],
        "missing_concepts": res["missing_concepts"],
        "misconceptions": res["misconceptions"],
        "improvements": res["improvements"],
        "better_structure_hint": res["better_structure_hint"],
        "follow_up_questions": res["follow_up_questions"],
    }


def _handle_global_search(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    res = search_service.global_search(
        ctx.db,
        query=str(payload["query"]),
        limit_per_group=int(payload.get("limit_per_group", 6)),
    )
    return {
        "summary": f"Search '{res.query}' matched {res.total_count} records.",
        "data": res.model_dump(),
    }


def _handle_ollama_benchmark(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    req = BenchmarkRunCreateRequest(**payload)
    res = benchmark_service.run_ollama_benchmark(
        ctx.db,
        ctx.vault,
        ctx.settings,
        req,
        agent_run_id=ctx.run_id,
        ollama_transport=ctx.ollama_transport,
    )
    return {
        "summary": (
            f"Ollama benchmark run #{res.id}: {res.status} "
            f"({len(res.comparison)} model(s) measured)"
            + (f" — {res.safe_error_summary}" if res.safe_error_summary else ".")
        ),
        "data": res.model_dump(),
    }


def _handle_company_research(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    company_id = int(payload["company_id"])
    req = CompanyResearchRunRequest(
        urls=list(payload.get("urls") or []),
        execution_mode=str(payload.get("execution_mode") or "deterministic"),  # type: ignore[arg-type]
        discover_subpages=bool(payload.get("discover_subpages", False)),
        max_sources=int(payload.get("max_sources", 6)),
        approval_token=payload.get("approval_token"),
    )
    res = company_research_service.run_company_research(
        ctx.db,
        ctx.vault,
        ctx.settings,
        company_id,
        req,
        agent_run_id=ctx.run_id,
        web_transport=ctx.web_transport,
        ollama_transport=ctx.ollama_transport,
        gemini_transport=ctx.gemini_transport,
    )
    return {
        "summary": res.summary_text or f"Company research run #{res.id} completed ({res.status}).",
        "data": res.model_dump(),
    }


def _handle_refresh_company_sources(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    company_id = int(payload["company_id"])
    res = company_research_service.refresh_company_research_sources(
        ctx.db,
        ctx.vault,
        ctx.settings,
        company_id,
        web_transport=ctx.web_transport,
    )
    return {
        "summary": res.summary_text or f"Refreshed sources for company #{company_id} ({res.status}).",
        "data": res.model_dump(),
    }


def _handle_suggest_resources(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    company_id = int(payload["company_id"])
    items = resources_service.collect_resource_suggestions_from_research(ctx.db, company_id)
    pending = sum(1 for item in items if item.status == "pending")
    return {
        "summary": f"Collected {len(items)} research resource suggestion(s) ({pending} pending review).",
        "data": {"company_id": company_id, "suggestions": [i.model_dump() for i in items]},
    }


def _handle_sync_company_workspace(ctx: ExecutionContext, payload: dict[str, Any]) -> dict[str, Any]:
    company_id = int(payload["company_id"])
    res = resources_service.sync_company_workspace(
        ctx.db,
        ctx.vault,
        company_id,
        mode=str(payload.get("mode") or "apply"),  # type: ignore[arg-type]
        conflict_policy=str(payload.get("conflict_policy") or "preserve_local"),  # type: ignore[arg-type]
        agent_run_id=ctx.run_id,
    )
    return {
        "summary": (
            f"Workspace sync for {res.company_name} ({res.sync_mode}): {res.status} — "
            f"{res.files_created} created, {res.files_updated} updated, "
            f"{res.conflicts_detected} conflicts, {res.orphaned_files_detected} local untracked."
        ),
        "data": res.model_dump(),
    }


class TaskRegistry:
    """Centralized registry of orchestrated deterministic & AI-backed tasks."""

    def __init__(self) -> None:
        self._tasks: dict[str, TaskDefinition] = {}
        self._register_builtin_tasks()

    def register(self, task: TaskDefinition) -> None:
        self._tasks[task.task_id] = task

    def get(self, task_id: str) -> TaskDefinition:
        task = self._tasks.get(task_id)
        if task is None:
            raise NotFoundError(
                f"Unknown orchestrated task '{task_id}'.",
                details={"task_id": task_id},
            )
        return task

    def list_tasks(self, *, category: str | None = None) -> list[TaskDefinition]:
        items = list(self._tasks.values())
        if category:
            items = [t for t in items if t.category == category]
        return sorted(items, key=lambda t: (not t.implemented, t.category, t.task_id))

    def _register_builtin_tasks(self) -> None:
        # 1. Implemented Deterministic Domain Tasks
        for task in (
            TaskDefinition(
                task_id="job_evaluation.check_eligibility",
                agent_name="EligibilityEvaluator",
                display_name="Evaluate Job Eligibility",
                description="Runs deterministic rule checks for degree, branch, graduation year, CGPA, backlogs, and experience.",
                category="job_evaluation",
                input_schema=JobIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:jobs", "write:job_assessments"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_eligibility,
            ),
            TaskDefinition(
                task_id="job_evaluation.score_fit",
                agent_name="FitScorer",
                display_name="Compute Explainable Job-Fit Score",
                description="Computes deterministic fit_v1.0 factor breakdown for a saved job.",
                category="job_evaluation",
                input_schema=JobIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:skills", "read:jobs", "write:job_assessments"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_fit_score,
            ),
            TaskDefinition(
                task_id="jd_analysis.extract_requirements",
                agent_name="RequirementsExtractor",
                display_name="Extract Structured JD Requirements",
                description="Parses raw JD lines into categorized requirements preserving user confirmations.",
                category="jd_analysis",
                input_schema=ExtractRequirementsTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "read:skills", "write:job_assessments"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_extract_requirements,
            ),
            TaskDefinition(
                task_id="project_ranking.rank_for_job",
                agent_name="ProjectRanker",
                display_name="Rank GitHub Projects for Job",
                description="Computes proj_rank_v1.0 relevance scores comparing static repo evidence with job requirements.",
                category="project_ranking",
                input_schema=JobIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="CONFIDENTIAL",
                required_permissions=("read:jobs", "read:projects", "write:project_rankings"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_rank_projects,
            ),
            TaskDefinition(
                task_id="github_analysis.analyze_static_repo",
                agent_name="GitHubStaticAnalyst",
                display_name="Run Static Code & README Analysis",
                description="Pure static non-executing AST/manifest/README verification on a shallow clone.",
                category="github_analysis",
                input_schema=RepoIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="CONFIDENTIAL",
                required_permissions=("read:projects", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_analyze_repo,
            ),
            TaskDefinition(
                task_id="job_evaluation.scan_duplicates",
                agent_name="JobHunterDedup",
                display_name="Scan Multi-Signal Job Duplicates",
                description="Runs deterministic multi-signal deduplication comparison across saved jobs.",
                category="job_evaluation",
                input_schema=DedupScanTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "write:job_assessments"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_dedup_scan,
            ),
            TaskDefinition(
                task_id="system.search_jobs",
                agent_name="SystemSearch",
                display_name="Global FTS5 Workspace Search",
                description="Searches jobs, companies, applications, skills, and follow-ups via parameterized FTS5.",
                category="career_recommendation",
                input_schema=SearchTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:jobs", "read:skills"),
                requires_approval=False,
                max_execution_seconds=15,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=False,
                implemented=True,
                deterministic_handler=_handle_global_search,
            ),
            TaskDefinition(
                task_id="ollama_benchmark.run_model_benchmark",
                agent_name="OllamaBenchmarker",
                display_name="Run Local Ollama Hardware Benchmark",
                description="Measures actual local Ollama speeds, VRAM/RAM usage, and JSON reliability using synthetic non-sensitive prompts.",
                category="ollama_benchmark",
                input_schema=BenchmarkRunTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:system_health", "llm:local_generate", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=300,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_ollama_benchmark,
            ),
            # 2. P6.01 AI Inference & Privacy Gate Verification Tasks (Local Ollama / Explicit Cloud Approval)
            TaskDefinition(
                task_id="assistant.public_summary",
                agent_name="CentralOrchestrator",
                display_name="Summarize Public Content (AI Task)",
                description="Summarizes untrusted PUBLIC text using Local Ollama first or explicitly consented Gemini Free.",
                category="company_research",
                input_schema=PublicSummaryTaskInput,
                output_schema=TextSummaryOutput,
                allowed_providers=("ollama", "gemini_free"),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="PUBLIC",
                required_permissions=("llm:local_generate", "llm:cloud_approved_generate"),
                requires_approval=False,
                max_execution_seconds=45,
                max_retries=1,
                max_output_tokens=800,
                idempotent_by_key=True,
                modifies_app_data=False,
                implemented=True,
            ),
            TaskDefinition(
                task_id="assistant.career_draft",
                agent_name="CentralOrchestrator",
                display_name="Draft Career Reflection (Privacy-Gated)",
                description="Processes PERSONAL/CONFIDENTIAL candidate context locally via Ollama, or blocks for explicit redacted approval before Gemini Free.",
                category="career_recommendation",
                input_schema=CareerDraftTaskInput,
                output_schema=TextSummaryOutput,
                allowed_providers=("ollama", "gemini_free"),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "llm:local_generate", "llm:cloud_approved_generate"),
                requires_approval=True,
                max_execution_seconds=45,
                max_retries=1,
                max_output_tokens=900,
                idempotent_by_key=True,
                modifies_app_data=False,
                implemented=True,
            ),
            # 3. Implemented P6.03 Company Research & Future Phase Roadmap Task Specifications
            TaskDefinition(
                task_id="company_research.gather_public_brief",
                agent_name="CompanyResearcher",
                display_name="Gather Quarantined Public Company Brief",
                description="Fetches allowed public company pages with SSRF/robots/prompt-injection quarantine and stores cited claims.",
                category="company_research",
                input_schema=CompanyResearchTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "llm:local_generate", "llm:cloud_approved_generate", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=60,
                max_retries=0,
                max_output_tokens=900,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_company_research,
            ),
            TaskDefinition(
                task_id="company_research.refresh_sources",
                agent_name="CompanyResearcher",
                display_name="Refresh Public Company Research Sources",
                description="Re-fetches active public sources for a company, tracking freshness while preserving user-verified edits.",
                category="company_research",
                input_schema=CompanyIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=60,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_refresh_company_sources,
            ),
            TaskDefinition(
                task_id="resource_manager.suggest_resources",
                agent_name="ResourceManager",
                display_name="Collect Resource Suggestions from Research",
                description="Stages discovered public documentation, blog, and GitHub links into a review queue without auto-saving.",
                category="resource_management",
                input_schema=CompanyIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_suggest_resources,
            ),
            TaskDefinition(
                task_id="resource_manager.sync_company_workspace",
                agent_name="WorkspaceSyncer",
                display_name="Synchronize Company 06_Resources Workspace",
                description="Controlled bidirectional SHA-256 sync between SQLite resources and Companies/<Slug>/06_Resources/.",
                category="resource_management",
                input_schema=WorkspaceSyncTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_sync_company_workspace,
            ),
            TaskDefinition(
                task_id="resume_intelligence.extract_jd_requirements",
                agent_name="ResumeIntelligence",
                display_name="Extract JD Requirements (Sanitized & Enriched)",
                description="Extracts normalized multi-word concepts, skills, and requirements from sanitized JD text without altering raw JD.",
                category="resume_intelligence",
                input_schema=ExtractRequirementsTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:jobs", "write:job_assessments", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_extract_jd_intelligence,
            ),
            TaskDefinition(
                task_id="resume_intelligence.map_candidate_evidence",
                agent_name="ResumeIntelligence",
                display_name="Map Candidate Evidence to JD Requirements",
                description="Maps verified Skills, Certifications, Code Evidence, and Approved Resume Facts honestly with transferable/gap classification.",
                category="resume_intelligence",
                input_schema=ExtractRequirementsTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:jobs", "read:skills", "read:projects", "read:resumes", "read:profile", "write:job_assessments", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_extract_jd_intelligence,
            ),
            TaskDefinition(
                task_id="resume_intelligence.tailor_latex_resume",
                agent_name="ResumeIntelligence",
                display_name="Generate Format-Preserving LaTeX Tailor Draft",
                description="Generates evidence-backed Change Plan drafts within safe editable .tex spans while locking preamble & layout macros.",
                category="resume_intelligence",
                input_schema=TailorResumeTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:resumes", "read:skills", "read:projects", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_tailor_latex_resume,
            ),
            TaskDefinition(
                task_id="resume_qa.run_pdf_quality_checks",
                agent_name="ResumeQA",
                display_name="Run Offline PDF Quality Assurance Suite",
                description="Validates PDF integrity, readable text layer, hyperlinks, length policy & offline spelling cleanly without modifying source PDF.",
                category="resume_intelligence",
                input_schema=PdfQaRunRequest,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:resumes", "read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_pdf_qa,
            ),
            TaskDefinition(
                task_id="resume_qa.generate_keyword_coverage_report",
                agent_name="ResumeQA",
                display_name="Run PDF QA & Non-ATS JD Keyword Coverage Report",
                description="Measures literal/synonym requirement presence in extracted PDF text alongside P7.02 verified evidence gaps without emitting ATS scores.",
                category="resume_intelligence",
                input_schema=PdfQaRunRequest,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:resumes", "read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_pdf_qa,
            ),
            TaskDefinition(
                task_id="resume_versions.generate_diff_summary",
                agent_name="ResumeVersionControl",
                display_name="Generate Human-Readable Version Diff Summary",
                description="Generates structured section/bullet/skill diff summaries and evidence traceability manifests for tailored versions.",
                category="resume_intelligence",
                input_schema=VersionDiffSummaryTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:resumes", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_version_diff_summary,
            ),
            TaskDefinition(
                task_id="resume_versions.approve_version",
                agent_name="ResumeVersionControl",
                display_name="Approve or Release Tailored Resume Version",
                description="Enforces change review, PDF SHA-256 integrity, and QA release gates before recording immutable approval transitions.",
                category="resume_intelligence",
                input_schema=VersionTransitionTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:resumes", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_version_transition,
            ),
            TaskDefinition(
                task_id="cover_letters.generate_draft",
                agent_name="CoverLetterAuthor",
                display_name="Generate Evidence-Backed Cover Letter",
                description="Generates job-specific cover letter strictly from verified candidate evidence, approved tailored versions, and source-attributed company claims.",
                category="resume_intelligence",
                input_schema=CoverLetterGenerateTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:skills", "read:projects", "read:resumes", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=700,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_generate_cover_letter,
            ),
            TaskDefinition(
                task_id="cover_letters.review_evidence",
                agent_name="CoverLetterAuthor",
                display_name="Review Cover Letter Evidence & Grounding",
                description="Inspects available verified evidence, formally approved resume versions, and Verified/Likely/Unverified company claims.",
                category="resume_intelligence",
                input_schema=JobIdTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:jobs", "read:resumes"),
                requires_approval=False,
                max_execution_seconds=15,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=True,
                modifies_app_data=False,
                implemented=True,
                deterministic_handler=_handle_review_cover_letter_evidence,
            ),
            TaskDefinition(
                task_id="skills.aggregate_cross_job_gaps",
                agent_name="SkillGapAggregator",
                display_name="Aggregate Cross-Job Recurring Skill Gaps",
                description="Normalizes and aggregates recurring technical skill demands across selected jobs against L0-L5 Skills Matrix & verified evidence.",
                category="learning_plan",
                input_schema=SkillGapAggregateTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:jobs", "read:skills", "read:projects", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_aggregate_skill_gaps,
            ),
            TaskDefinition(
                task_id="learning_tracks.generate_starter_track",
                agent_name="LearningCoach",
                display_name="Create or Reuse Shared Skill Learning Track",
                description="Creates or reuses one deduplicated canonical skill learning track linked to all matching jobs.",
                category="learning_plan",
                input_schema=GenerateStarterTrackTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_generate_starter_track,
            ),
            TaskDefinition(
                task_id="assessments.evaluate_attempt",
                agent_name="AssessmentEvaluator",
                display_name="Evaluate Deterministic Skill Assessment Attempt",
                description="Grades objective assessment questions, isolates self-checks, freezes question snapshots, and flags weak subtopics without auto-promoting Skills Matrix levels.",
                category="learning_plan",
                input_schema=AssessmentEvaluateTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:skills", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_evaluate_assessment_attempt,
            ),
            TaskDefinition(
                task_id="assessments.draft_questions_ollama",
                agent_name="AssessmentAuthor",
                display_name="Draft Practice Questions via Local Ollama (Optional)",
                description="Optionally uses local Ollama ONLY on public technical topics (zero PII) and flags drafts as unreviewed.",
                category="learning_plan",
                input_schema=OllamaDraftQuestionsTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PUBLIC",
                required_permissions=("read:skills", "llm:local_generate", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=60,
                max_retries=0,
                max_output_tokens=900,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_draft_questions_ollama,
            ),
            TaskDefinition(
                task_id="study_planner.generate_plan",
                agent_name="StudyPlanner",
                display_name="Generate Time-Budgeted Daily/Weekly Study Plan",
                description="Deterministically schedules track modules and weak-topic revisions inside daily/weekly caps and configured timezone.",
                category="learning_plan",
                input_schema=StudyPlanGenerateTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_generate_study_plan,
            ),
            TaskDefinition(
                task_id="study_planner.rebalance_plan",
                agent_name="StudyPlanner",
                display_name="Preview or Apply Adaptive Study Schedule Replan",
                description="Adaptively shifts missed sessions and weak subtopics while preserving completed and manually edited sessions.",
                category="learning_plan",
                input_schema=StudyPlanReplanTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=20,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_replan_study_schedule,
            ),
            TaskDefinition(
                task_id="project_deep_dive.generate",
                agent_name="ProjectDeepDiveAuthor",
                display_name="Generate Evidence-Backed Project Deep-Dive",
                description="Builds 30s/2m spoken pitches, verified architecture walkthrough + Mermaid, technical trade-offs, and Q&As grounded strictly in repo snapshots & contributions.",
                category="interview_prep",
                input_schema=ProjectDeepDiveGenerateTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:projects", "read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=900,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_generate_project_deep_dive,
            ),
            TaskDefinition(
                task_id="resume_intelligence.tailor_tex",
                agent_name="ResumeIntelligence",
                display_name="Tailor LaTeX Resume Copy (Planned Phase 7)",
                description="Planned Phase 7 workflow: tailored .tex copy & PDF QA preserving original resume format.",
                category="resume_intelligence",
                input_schema=FuturePlaceholderInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("ollama",),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="CONFIDENTIAL",
                required_permissions=("read:resumes", "read:projects", "read:jobs", "llm:local_generate"),
                requires_approval=True,
                modifies_app_data=False,
                implemented=False,
            ),
            TaskDefinition(
                task_id="interview_prep.evaluate_answer",
                agent_name="InterviewCoach",
                display_name="Evaluate Mock Interview Answer via Category Rubric",
                description="Scores a submitted interview answer via local Ollama or user-consented Gemini category rubrics.",
                category="interview_prep",
                input_schema=MockInterviewEvaluateTaskInput,
                output_schema=MockInterviewEvaluateOutput,
                allowed_providers=("ollama", "gemini_free"),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:projects", "llm:local_generate"),
                requires_approval=True,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=800,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
            ),
            TaskDefinition(
                task_id="interview_prep.mock_session",
                agent_name="InterviewCoach",
                display_name="Mock Interview Coaching Session",
                description="Active Phase 9 workflow: 1-question-at-a-time technical, DSA/Python/SQL/ML, HR & project mock interview evaluation.",
                category="interview_prep",
                input_schema=MockInterviewEvaluateTaskInput,
                output_schema=MockInterviewEvaluateOutput,
                allowed_providers=("deterministic", "ollama", "gemini_free"),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:projects", "llm:local_generate"),
                requires_approval=True,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=800,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_evaluate_mock_interview,
            ),
            TaskDefinition(
                task_id="learning_plan.generate_shared_track",
                agent_name="LearningCoach",
                display_name="Shared Learning Plan Generator",
                description="Generates or reuses deduplicated cross-job shared skill study plans.",
                category="learning_plan",
                input_schema=GenerateStarterTrackTaskInput,
                output_schema=GenericStructuredResult,
                allowed_providers=("deterministic",),
                preferred_provider="deterministic",
                default_policy=POLICY_DETERMINISTIC_ONLY,
                data_classification="PERSONAL",
                required_permissions=("read:skills", "read:jobs", "write:agent_outputs"),
                requires_approval=False,
                max_execution_seconds=30,
                max_retries=0,
                max_output_tokens=512,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
                deterministic_handler=_handle_generate_starter_track,
            ),
            TaskDefinition(
                task_id="outreach.draft_message",
                agent_name="OutreachDrafter",
                display_name="Draft Truthful Personalized Outreach Message",
                description="Generates evidence-grounded, honest outreach or follow-up drafts via local Ollama or user-consented Gemini without fabricating facts or relationships.",
                category="outreach",
                input_schema=OutreachDraftTaskInput,
                output_schema=OutreachDraftLlmOutput,
                allowed_providers=("ollama", "gemini_free"),
                preferred_provider="ollama",
                default_policy=POLICY_LOCAL_FIRST,
                data_classification="PERSONAL",
                required_permissions=("read:profile", "read:skills", "read:projects", "read:jobs", "llm:local_generate"),
                requires_approval=True,
                max_execution_seconds=45,
                max_retries=0,
                max_output_tokens=700,
                idempotent_by_key=False,
                modifies_app_data=True,
                implemented=True,
            ),
        ):
            self.register(task)
