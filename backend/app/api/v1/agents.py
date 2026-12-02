"""API endpoints for P6.01 Central Agent Orchestrator, Providers, Privacy Gate & Ledger."""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.schemas.agents import (
    AIProviderPreferences,
    AIProviderPreferencesUpdate,
    AgentRunApprovalRequest,
    AgentRunCreateRequest,
    AgentRunDetailResponse,
    AgentRunEventResponse,
    AgentRunRejectRequest,
    AgentRunResponse,
    PrivacyPolicyRuleResponse,
    PrivacyPreviewRequest,
    PrivacyPreviewResponse,
    ProviderId,
    ProviderStatusResponse,
    ProviderTestResponse,
    TaskDefinitionResponse,
)
from app.services.agents.orchestrator import AgentOrchestrator
from app.services.agents.privacy_gate import list_privacy_policies
from app.services.agents.provider_router import load_ai_preferences, save_ai_preferences

router = APIRouter(prefix="/agents", tags=["agents"])


def _orch(request: Request) -> AgentOrchestrator:
    return request.app.state.orchestrator


@router.get("/providers", response_model=list[ProviderStatusResponse])
@router.get("/providers/status", response_model=list[ProviderStatusResponse])
def get_providers_status(request: Request) -> list[ProviderStatusResponse]:
    """Return non-secret health, installed/free-tier models, hardware fit & privacy status for all AI providers."""
    return _orch(request).router.all_provider_statuses()


@router.post("/providers/{provider}/test", response_model=ProviderTestResponse)
def test_provider_connection(provider: ProviderId, request: Request) -> ProviderTestResponse:
    """Safely check provider reachability and configuration without incurring any cost or sending user PII."""
    return _orch(request).router.test_provider(provider)


@router.get("/providers/preferences", response_model=AIProviderPreferences)
def get_ai_provider_preferences(request: Request) -> AIProviderPreferences:
    """Return validated non-secret AI routing and privacy preferences."""
    return load_ai_preferences(request.app.state.db, request.app.state.settings)


@router.patch("/providers/preferences", response_model=AIProviderPreferences)
def update_ai_provider_preferences(
    payload: AIProviderPreferencesUpdate, request: Request
) -> AIProviderPreferences:
    """Persist validated AI routing preferences (blocks paid Gemini models & secret persistence)."""
    return save_ai_preferences(request.app.state.db, request.app.state.settings, payload)


@router.get("/tasks", response_model=list[TaskDefinitionResponse])
def list_registered_tasks(
    request: Request,
    category: str | None = Query(default=None),
) -> list[TaskDefinitionResponse]:
    """List registered orchestrator tasks including honest implementation status."""
    return [t.to_response() for t in _orch(request).registry.list_tasks(category=category)]


@router.post("/privacy/preview", response_model=PrivacyPreviewResponse)
def preview_privacy_classification(
    payload: PrivacyPreviewRequest, request: Request
) -> PrivacyPreviewResponse:
    """Classify & sanitize payload, detect secrets/uncertainty, and issue single-use approval token when applicable."""
    return _orch(request).preview_privacy(payload)


@router.get("/privacy/policies", response_model=list[PrivacyPolicyRuleResponse])
def get_privacy_policies() -> list[PrivacyPolicyRuleResponse]:
    """Return canonical PUBLIC / PERSONAL / CONFIDENTIAL / SECRET privacy rules."""
    return list_privacy_policies()


@router.post("/runs", response_model=AgentRunDetailResponse)
def submit_agent_run(
    payload: AgentRunCreateRequest, request: Request
) -> AgentRunDetailResponse:
    """Submit a task to the central orchestrator enforcing schema, permissions, privacy gate & router."""
    return _orch(request).submit_run(payload)


@router.get("/runs", response_model=list[AgentRunResponse])
def list_agent_runs(
    request: Request,
    status: str | None = Query(default=None),
    agent_name: str | None = Query(default=None),
    task_id: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[AgentRunResponse]:
    """Search and filter the SQLite agent_runs execution ledger cleanly."""
    return _orch(request).run_manager.list_runs(
        status=status,
        agent_name=agent_name,
        task_id=task_id,
        provider=provider,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )


@router.get("/runs/{run_id}", response_model=AgentRunDetailResponse)
def get_agent_run_detail(run_id: int, request: Request) -> AgentRunDetailResponse:
    """Inspect full execution metadata, immutable event timeline & pending approval preview for a run."""
    return _orch(request).run_manager.get_run_detail(run_id)


@router.get("/runs/{run_id}/events", response_model=list[AgentRunEventResponse])
def get_agent_run_events(run_id: int, request: Request) -> list[AgentRunEventResponse]:
    """Return append-only historical events for an orchestrated run."""
    return _orch(request).run_manager.get_run_events(run_id)


@router.post("/runs/{run_id}/cancel", response_model=AgentRunDetailResponse)
def cancel_agent_run(run_id: int, request: Request) -> AgentRunDetailResponse:
    """Safely cancel an active or queued run."""
    return _orch(request).cancel_run(run_id)


@router.post("/runs/{run_id}/approve", response_model=AgentRunDetailResponse)
def approve_agent_run(
    run_id: int, payload: AgentRunApprovalRequest, request: Request
) -> AgentRunDetailResponse:
    """Grant one-time consent for a sanitized external request bound to its exact payload hash."""
    return _orch(request).approve_run(run_id, payload)


@router.post("/runs/{run_id}/reject", response_model=AgentRunDetailResponse)
def reject_agent_run(
    run_id: int, payload: AgentRunRejectRequest, request: Request
) -> AgentRunDetailResponse:
    """Reject and cancel an approval-gated external transmission."""
    return _orch(request).reject_run(run_id, payload)
