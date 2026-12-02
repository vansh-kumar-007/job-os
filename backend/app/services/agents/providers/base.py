"""Abstract AIProvider interface and canonical request/response contracts (Part 4)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from app.core.exceptions import JobOSError
from app.schemas.agents import ProviderId, ProviderModelInfo, ProviderStatusResponse


class AIGenerationRequest(BaseModel):
    """Unified execution request passed into AIProvider implementations."""

    task_id: str
    system_instruction: str = ""
    prompt: str = ""
    model_name: str | None = None
    max_output_tokens: int = Field(default=1024, ge=32, le=8192)
    temperature: float = Field(default=0.2, ge=0.0, le=1.0)
    timeout_seconds: int = Field(default=45, ge=1, le=300)
    payload: dict[str, Any] = Field(default_factory=dict)


class AIGenerationResponse(BaseModel):
    """Unified response returned by providers."""

    provider_id: ProviderId
    model_name: str
    text_output: str | None = None
    structured_output: dict[str, Any] | None = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0
    is_ai_generated: bool = True


class ProviderExecutionError(JobOSError):
    """Typed provider failure preserving exact safe error category."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "provider_unavailable",
        status_code: int = 503,
        run_status: str = "failed",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, code=error_code.upper(), status_code=status_code, details=details)
        self.error_code = error_code
        self.run_status = run_status


class AIProvider(ABC):
    """Abstract interface shared by Deterministic Python, Local Ollama, and Gemini Free."""

    @abstractmethod
    def provider_id(self) -> ProviderId:
        """Return stable provider identifier."""

    @abstractmethod
    def health_check(self) -> ProviderStatusResponse:
        """Inspect provider reachability, installed/allowed models, limits & safety posture."""

    @abstractmethod
    def list_available_models(self) -> list[ProviderModelInfo]:
        """List locally installed or permitted free-tier models."""

    @abstractmethod
    def generate_text(self, request: AIGenerationRequest) -> AIGenerationResponse:
        """Generate plain text (or raise capability_unsupported on deterministic rule engine)."""

    @abstractmethod
    def generate_structured(
        self,
        request: AIGenerationRequest,
        schema: type[BaseModel],
    ) -> AIGenerationResponse:
        """Generate structured JSON validated against `schema`."""

    @abstractmethod
    def supports_streaming(self) -> bool:
        """Return whether provider supports streaming chunk output."""
