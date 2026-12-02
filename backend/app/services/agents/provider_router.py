"""AI Provider Router and non-secret preference management (Part 9 & Part 10)."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import time
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.db import DatabaseManager
from app.schemas.agents import (
    AIProviderPreferences,
    AIProviderPreferencesUpdate,
    ExecutionPolicy,
    ProviderId,
    ProviderStatusResponse,
    ProviderTestResponse,
)
from app.services.agents.execution_policy import (
    POLICY_CLOUD_WITH_APPROVAL,
    POLICY_DETERMINISTIC_ONLY,
    POLICY_LOCAL_FIRST,
)
from app.services.agents.providers.base import AIProvider
from app.services.agents.providers.deterministic import DeterministicProvider
from app.services.agents.providers.gemini import GeminiFreeProvider, validate_free_gemini_model
from app.services.agents.providers.ollama import OllamaProvider
from app.services.agents.task_definition import TaskDefinition

_AI_PREFS_DB_KEY = "ai_provider_preferences"


def load_ai_preferences(db: DatabaseManager, settings: Settings) -> AIProviderPreferences:
    """Read persisted non-secret AI provider preferences cleanly from SQLite settings."""
    defaults = AIProviderPreferences(
        default_provider=settings.jobos_ai_default_provider,
        default_policy=(
            POLICY_DETERMINISTIC_ONLY
            if settings.jobos_ai_default_provider == "deterministic"
            else POLICY_LOCAL_FIRST
        ),
        preferred_ollama_model=(settings.ollama_default_model or None) or None,
        preferred_gemini_model=settings.gemini_default_model or "gemini-3.5-flash-lite",
        allow_cloud_gemini=False,  # Safe privacy default until explicitly opted in
    )
    with db.connection() as conn:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE key = ?;", (_AI_PREFS_DB_KEY,)
        ).fetchone()
    if row is None:
        return defaults
    try:
        parsed = json.loads(row["value_json"])
        if isinstance(parsed, dict):
            return AIProviderPreferences(**{**defaults.model_dump(), **parsed})
    except (json.JSONDecodeError, ValueError):
        pass
    return defaults


def save_ai_preferences(
    db: DatabaseManager,
    settings: Settings,
    patch: AIProviderPreferencesUpdate,
) -> AIProviderPreferences:
    """Validate and persist non-secret AI provider preferences (forbids paid models/unsafe settings)."""
    current = load_ai_preferences(db, settings)
    merged = current.model_dump()
    for field_name, value in patch.model_dump(exclude_none=True).items():
        if field_name == "preferred_gemini_model":
            value = validate_free_gemini_model(str(value))
        if field_name == "allowed_providers_by_category":
            # Never store raw arbitrary strings outside valid ProviderId set (enforced by Pydantic Literal already)
            pass
        merged[field_name] = value

    updated = AIProviderPreferences(**merged)
    # Also enforce preferred_gemini_model remains Free Tier verified
    validate_free_gemini_model(updated.preferred_gemini_model)

    now_iso = datetime.now(timezone.utc).isoformat()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at;
            """,
            (_AI_PREFS_DB_KEY, updated.model_dump_json(), now_iso),
        )
    return updated


class AIProviderRouter:
    """Chooses safe execution backends honoring task capability, sensitivity, quota & user policy."""

    def __init__(
        self,
        db: DatabaseManager,
        settings: Settings,
        *,
        ollama_transport: httpx.BaseTransport | None = None,
        gemini_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.ollama_transport = ollama_transport
        self.gemini_transport = gemini_transport

    def build_providers(
        self, prefs: AIProviderPreferences | None = None
    ) -> dict[ProviderId, AIProvider]:
        resolved = prefs or load_ai_preferences(self.db, self.settings)
        return {
            "deterministic": DeterministicProvider(),
            "ollama": OllamaProvider(
                self.settings,
                preferred_model=resolved.preferred_ollama_model,
                transport=self.ollama_transport,
            ),
            "gemini_free": GeminiFreeProvider(
                self.settings,
                db=self.db,
                enabled=resolved.allow_cloud_gemini,
                selected_model=resolved.preferred_gemini_model,
                transport=self.gemini_transport,
            ),
        }

    def all_provider_statuses(self) -> list[ProviderStatusResponse]:
        providers = self.build_providers()
        return [
            providers["deterministic"].health_check(),
            providers["ollama"].health_check(),
            providers["gemini_free"].health_check(),
        ]

    def test_provider(self, provider_id: ProviderId) -> ProviderTestResponse:
        providers = self.build_providers()
        prov = providers.get(provider_id)
        if prov is None:
            raise BadRequestError(f"Unknown AI provider '{provider_id}'.")
        t0 = time.perf_counter()
        st = prov.health_check()
        latency = max(0, int((time.perf_counter() - t0) * 1000))
        success = st.status == "available"
        return ProviderTestResponse(
            provider_id=provider_id,
            success=success,
            status=st.status,
            latency_ms=latency,
            message=st.status_message,
            details={
                "selected_model": st.selected_model,
                "available_models_count": len(st.available_models),
                "free_tier_verified": st.free_tier_verified,
                "quota_status": st.quota_status,
                "action_hint": st.action_hint,
            },
        )

    def resolve_execution_candidates(
        self,
        *,
        task: TaskDefinition,
        policy: ExecutionPolicy,
        requested_provider: ProviderId | None,
        prefs: AIProviderPreferences,
    ) -> list[ProviderId]:
        """Determine ordered execution backends preserving strict privacy & policy guardrails."""
        cat_allowed = prefs.allowed_providers_by_category.get(task.category)
        effective_allowed = [
            p
            for p in task.allowed_providers
            if cat_allowed is None or p in cat_allowed
        ]

        if requested_provider is not None:
            if requested_provider not in task.allowed_providers:
                raise BadRequestError(
                    f"Provider '{requested_provider}' is not supported by task '{task.task_id}'."
                )
            if requested_provider not in effective_allowed:
                raise BadRequestError(
                    f"Provider '{requested_provider}' is disabled in user preferences for category '{task.category}'."
                )

        if policy == POLICY_DETERMINISTIC_ONLY:
            if "deterministic" in effective_allowed and task.deterministic_handler is not None:
                return ["deterministic"]
            raise BadRequestError(
                f"Task '{task.task_id}' cannot satisfy policy DETERMINISTIC_ONLY cleanly because it has no deterministic rule handler."
            )

        if policy == POLICY_LOCAL_FIRST:
            candidates: list[ProviderId] = []
            # Step 1: Deterministic rule engine first if task provides a deterministic handler
            if "deterministic" in effective_allowed and task.deterministic_handler is not None:
                candidates.append("deterministic")
            # Step 2: Local Ollama if requested/allowed — NEVER fall back automatically to Gemini Cloud!
            if requested_provider == "gemini_free":
                # Do NOT allow silent Gemini send under LOCAL_FIRST! Require CLOUD_WITH_EXPLICIT_APPROVAL.
                return []
            if "ollama" in effective_allowed:
                candidates.append("ollama")
            return candidates

        # POLICY_CLOUD_WITH_EXPLICIT_APPROVAL
        candidates_cloud: list[ProviderId] = []
        if requested_provider == "deterministic":
            if "deterministic" in effective_allowed and task.deterministic_handler is not None:
                return ["deterministic"]
            return []
        if requested_provider == "ollama":
            if "ollama" in effective_allowed:
                candidates_cloud.append("ollama")
            return candidates_cloud

        # User opted for cloud/default under explicit approval policy
        want_gemini = (requested_provider == "gemini_free") or (
            requested_provider is None and task.preferred_provider == "gemini_free"
        )
        if want_gemini:
            if "gemini_free" in effective_allowed and prefs.allow_cloud_gemini:
                candidates_cloud.append("gemini_free")
            # Safe fallback after Gemini fails/exhausted -> local Ollama or Deterministic ONLY (never another cloud!)
            if "ollama" in effective_allowed:
                candidates_cloud.append("ollama")
            if (
                prefs.allow_fallback_to_deterministic
                and "deterministic" in effective_allowed
                and task.deterministic_handler is not None
            ):
                candidates_cloud.append("deterministic")
            return candidates_cloud

        # Default preference in Policy C still prefers local first unless Gemini explicitly enabled & chosen
        if "ollama" in effective_allowed and prefs.prefer_local_inference:
            candidates_cloud.append("ollama")
        if "gemini_free" in effective_allowed and prefs.allow_cloud_gemini:
            candidates_cloud.append("gemini_free")
        if (
            prefs.allow_fallback_to_deterministic
            and "deterministic" in effective_allowed
            and task.deterministic_handler is not None
        ):
            candidates_cloud.append("deterministic")
        return candidates_cloud
