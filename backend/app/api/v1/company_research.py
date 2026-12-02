"""API endpoints for P6.03 Prompt-Injection-Quarantined Public Company Research Intelligence."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.agents import AgentRunCreateRequest
from app.schemas.company_research import (
    CompanyResearchDossierResponse,
    CompanyResearchRunRequest,
    ManualResearchSourceCreateRequest,
    ResearchClaimResponse,
    ResearchClaimUpdateRequest,
    ResearchCompanyOverviewItem,
    ResearchRunSummaryResponse,
)
from app.services.company_research_service import (
    add_manual_research_source,
    get_company_research_dossier,
    get_research_overview_across_companies,
    refresh_company_research_sources,
    run_company_research,
    search_company_research_claims,
    update_research_claim,
)

router = APIRouter(tags=["company_research"])


@router.get("/research/companies", response_model=list[ResearchCompanyOverviewItem])
def list_company_research_overview(request: Request) -> list[ResearchCompanyOverviewItem]:
    """Summarize source counts, confidence distribution & injection flags across companies."""
    return get_research_overview_across_companies(request.app.state.db)


@router.get("/companies/{company_id}/research", response_model=CompanyResearchDossierResponse)
def get_company_research_dossier_endpoint(
    company_id: int, request: Request
) -> CompanyResearchDossierResponse:
    """Fetch complete cited sources, quarantined claims, confidence counts & history for a company."""
    return get_company_research_dossier(request.app.state.db, company_id)


@router.post("/companies/{company_id}/research/run", response_model=ResearchRunSummaryResponse)
def trigger_company_research_run(
    company_id: int,
    payload: CompanyResearchRunRequest,
    request: Request,
) -> ResearchRunSummaryResponse:
    """Run public company research through the Central Agent Orchestrator cleanly."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="company_research.gather_public_brief",
            payload={"company_id": company_id, **payload.model_dump()},
            execution_mode="sync",
        )
    )
    if (
        run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return ResearchRunSummaryResponse(**run_detail.result_payload["data"])
    return run_company_research(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        company_id,
        payload,
        agent_run_id=run_detail.id,
        web_transport=orch.web_transport,
        ollama_transport=orch.router.ollama_transport,
        gemini_transport=orch.router.gemini_transport,
    )


@router.post("/companies/{company_id}/research/refresh", response_model=ResearchRunSummaryResponse)
def refresh_company_research_endpoint(
    company_id: int, request: Request
) -> ResearchRunSummaryResponse:
    """Refresh all non-archived public web sources for a company cleanly."""
    orch = request.app.state.orchestrator
    run_detail = orch.submit_run(
        AgentRunCreateRequest(
            task_id="company_research.refresh_sources",
            payload={"company_id": company_id},
            execution_mode="sync",
        )
    )
    if (
        run_detail.result_payload
        and isinstance(run_detail.result_payload.get("data"), dict)
    ):
        return ResearchRunSummaryResponse(**run_detail.result_payload["data"])
    return refresh_company_research_sources(
        request.app.state.db,
        request.app.state.vault,
        request.app.state.settings,
        company_id,
        web_transport=orch.web_transport,
    )


@router.post("/companies/{company_id}/research/sources", response_model=CompanyResearchDossierResponse)
def add_company_research_source_endpoint(
    company_id: int,
    payload: ManualResearchSourceCreateRequest,
    request: Request,
) -> CompanyResearchDossierResponse:
    """Manually attach a cited public source URL & optional public factual quote."""
    return add_manual_research_source(
        request.app.state.db,
        request.app.state.vault,
        company_id,
        payload,
        web_transport=request.app.state.orchestrator.web_transport,
    )


@router.patch("/companies/{company_id}/research/claims/{claim_id}", response_model=ResearchClaimResponse)
def update_company_research_claim_endpoint(
    company_id: int,
    claim_id: int,
    payload: ResearchClaimUpdateRequest,
    request: Request,
) -> ResearchClaimResponse:
    """Verify, edit, update confidence or archive a specific company claim."""
    return update_research_claim(
        request.app.state.db,
        request.app.state.vault,
        company_id,
        claim_id,
        payload,
    )


@router.get("/companies/{company_id}/research/search", response_model=list[ResearchClaimResponse])
def search_company_research_claims_endpoint(
    company_id: int,
    request: Request,
    q: str = Query(..., min_length=1, max_length=120),
) -> list[ResearchClaimResponse]:
    """Search quarantined company research claims via FTS5."""
    return search_company_research_claims(request.app.state.db, company_id, q)
