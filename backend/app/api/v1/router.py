"""Root v1 API router aggregating domain endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.agents import router as agents_router
from app.api.v1.analytics import router as analytics_router
from app.api.v1.career_analytics import router as career_analytics_router
from app.api.v1.readiness import router as readiness_router
from app.api.v1.system_hardening import router as system_hardening_router
from app.api.v1.applications import router as applications_router
from app.api.v1.ats import router as ats_router
from app.api.v1.autofill import router as autofill_router
from app.api.v1.submissions import router as submissions_router
from app.api.v1.benchmarks import router as benchmarks_router
from app.api.v1.certifications import router as certifications_router
from app.api.v1.companies import router as companies_router
from app.api.v1.company_research import router as company_research_router
from app.api.v1.contacts import router as contacts_router
from app.api.v1.cover_letters import router as cover_letters_router
from app.api.v1.csv_import import router as csv_import_router
from app.api.v1.dedup import router as dedup_router
from app.api.v1.eligibility import router as eligibility_router
from app.api.v1.feeds import router as feeds_router
from app.api.v1.followups import router as followups_router
from app.api.v1.form_analyzer import router as form_analyzer_router
from app.api.v1.github import router as github_router
from app.api.v1.health import router as health_router
from app.api.v1.insights import router as insights_router
from app.api.v1.interviews import router as interviews_router
from app.api.v1.jobs import router as jobs_router
from app.api.v1.latex import router as latex_router
from app.api.v1.learning import router as learning_router
from app.api.v1.outreach import router as outreach_router
from app.api.v1.profile import router as profile_router
from app.api.v1.project_analysis import router as project_analysis_router
from app.api.v1.project_ranking import router as project_ranking_router
from app.api.v1.requirements import router as requirements_router
from app.api.v1.resources import router as resources_router
from app.api.v1.resume_intelligence import router as resume_intelligence_router
from app.api.v1.resume_qa import router as resume_qa_router
from app.api.v1.resumes import router as resumes_router
from app.api.v1.scoring import router as scoring_router
from app.api.v1.search import router as search_router
from app.api.v1.settings import router as settings_router
from app.api.v1.skills import router as skills_router

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health_router)
api_v1_router.include_router(settings_router)
api_v1_router.include_router(learning_router)
api_v1_router.include_router(career_analytics_router)
api_v1_router.include_router(readiness_router)
api_v1_router.include_router(system_hardening_router)
api_v1_router.include_router(analytics_router)
api_v1_router.include_router(insights_router)
api_v1_router.include_router(search_router)
api_v1_router.include_router(profile_router)
api_v1_router.include_router(skills_router)
api_v1_router.include_router(csv_import_router)
api_v1_router.include_router(jobs_router)
api_v1_router.include_router(requirements_router)
api_v1_router.include_router(eligibility_router)
api_v1_router.include_router(scoring_router)
api_v1_router.include_router(applications_router)
api_v1_router.include_router(followups_router)
api_v1_router.include_router(resources_router)
api_v1_router.include_router(companies_router)
api_v1_router.include_router(company_research_router)
api_v1_router.include_router(ats_router)
api_v1_router.include_router(feeds_router)
api_v1_router.include_router(dedup_router)
api_v1_router.include_router(latex_router)
api_v1_router.include_router(resume_qa_router)
api_v1_router.include_router(resumes_router)
api_v1_router.include_router(resume_intelligence_router)
api_v1_router.include_router(cover_letters_router)
api_v1_router.include_router(certifications_router)
api_v1_router.include_router(github_router)
api_v1_router.include_router(project_analysis_router)
api_v1_router.include_router(project_ranking_router)
api_v1_router.include_router(interviews_router)
api_v1_router.include_router(contacts_router)
api_v1_router.include_router(outreach_router)
api_v1_router.include_router(form_analyzer_router)
api_v1_router.include_router(autofill_router)
api_v1_router.include_router(submissions_router)
api_v1_router.include_router(agents_router)
api_v1_router.include_router(benchmarks_router)
