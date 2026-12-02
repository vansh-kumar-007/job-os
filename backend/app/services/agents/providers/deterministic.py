"""Tier 0 Deterministic Python Provider: 100% offline rule engine delegating to domain services."""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel

from app.schemas.agents import ProviderId, ProviderModelInfo, ProviderStatusResponse
from app.services.agents.execution_context import ExecutionContext
from app.services.agents.providers.base import (
    AIGenerationRequest,
    AIGenerationResponse,
    AIProvider,
    ProviderExecutionError,
)
from app.services.agents.task_definition import DeterministicHandler


class DeterministicProvider(AIProvider):
    """Offline rule-based execution backend (zero internet, zero LLMs, zero fabricated prose)."""

    def provider_id(self) -> ProviderId:
        return "deterministic"

    def health_check(self) -> ProviderStatusResponse:
        return ProviderStatusResponse(
            provider_id="deterministic",
            display_name="Deterministic Python Engine",
            status="available",
            enabled=True,
            configured=True,
            local_only=True,
            endpoint="local-in-process",
            executable_found=True,
            service_running=True,
            selected_model="rule-engine-v1",
            available_models=self.list_available_models(),
            candidate_recommendations=[],
            free_tier_verified=True,
            last_verified_date="2026-12-02",
            quota_status={"unlimited": True, "cost_inr": 0},
            privacy_warning=None,
            status_message="Always active offline. Executes exact rules, SQL queries, scoring, and parsers.",
            action_hint=None,
            credentials_present=False,
        )

    def list_available_models(self) -> list[ProviderModelInfo]:
        return [
            ProviderModelInfo(
                model_id="rule-engine-v1",
                display_name="JOB OS Deterministic Rule & Math Engine",
                installed=True,
                running=True,
                license_name="JOB OS Project Internal (Python 3.13)",
                free_tier_eligible=True,
                recommended_for_hardware=True,
                hardware_fit_note="Runs locally in CPU RAM with zero GPU/network cost.",
            )
        ]

    def generate_text(self, request: AIGenerationRequest) -> AIGenerationResponse:
        raise ProviderExecutionError(
            "Deterministic Python Engine is strictly rule-based and cannot generate freeform AI prose.",
            error_code="capability_unsupported",
            status_code=422,
            run_status="failed",
            details={"provider": "deterministic", "task_id": request.task_id},
        )

    def generate_structured(
        self,
        request: AIGenerationRequest,
        schema: type[BaseModel],
        *,
        handler: DeterministicHandler | None = None,
        ctx: ExecutionContext | None = None,
    ) -> AIGenerationResponse:
        if handler is None or ctx is None:
            raise ProviderExecutionError(
                f"Task '{request.task_id}' requires generative LLM reasoning; deterministic engine has no rule handler for it.",
                error_code="capability_unsupported",
                status_code=422,
                run_status="failed",
                details={"provider": "deterministic", "task_id": request.task_id},
            )
        t0 = time.perf_counter()
        raw_result: dict[str, Any] = handler(ctx, request.payload)
        validated = schema(**raw_result)
        duration_ms = max(0, int((time.perf_counter() - t0) * 1000))
        return AIGenerationResponse(
            provider_id="deterministic",
            model_name="rule-engine-v1",
            text_output=None,
            structured_output=validated.model_dump(),
            token_usage={"prompt_tokens": 0, "completion_tokens": 0, "cost_inr": 0},
            duration_ms=duration_ms,
            is_ai_generated=False,
        )

    def supports_streaming(self) -> bool:
        return False
