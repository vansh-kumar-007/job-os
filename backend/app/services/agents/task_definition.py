"""Centralized task specification contract for the Agent Orchestrator Registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel

from app.schemas.agents import (
    DataClassification,
    ExecutionPolicy,
    ProviderId,
    TaskCategory,
    TaskDefinitionResponse,
)

DeterministicHandler = Callable[[Any, dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class TaskDefinition:
    """Immutable specification of a task coordinated by the central orchestrator."""

    task_id: str
    agent_name: str
    display_name: str
    description: str
    category: TaskCategory
    input_schema: type[BaseModel]
    output_schema: type[BaseModel]
    allowed_providers: tuple[ProviderId, ...]
    preferred_provider: ProviderId
    default_policy: ExecutionPolicy
    data_classification: DataClassification
    required_permissions: tuple[str, ...]
    requires_approval: bool = False
    max_execution_seconds: int = 30
    max_retries: int = 1
    max_output_tokens: int = 1024
    idempotent_by_key: bool = True
    modifies_app_data: bool = False
    implemented: bool = False
    deterministic_handler: DeterministicHandler | None = field(default=None, repr=False, compare=False)

    def to_response(self) -> TaskDefinitionResponse:
        return TaskDefinitionResponse(
            task_id=self.task_id,
            agent_name=self.agent_name,
            display_name=self.display_name,
            description=self.description,
            category=self.category,
            implemented=self.implemented,
            allowed_providers=list(self.allowed_providers),
            preferred_provider=self.preferred_provider,
            default_policy=self.default_policy,
            data_classification=self.data_classification,
            required_permissions=list(self.required_permissions),
            requires_approval=self.requires_approval,
            max_execution_seconds=self.max_execution_seconds,
            max_retries=self.max_retries,
            max_output_tokens=self.max_output_tokens,
            idempotent_by_key=self.idempotent_by_key,
            modifies_app_data=self.modifies_app_data,
            input_schema_name=self.input_schema.__name__,
            output_schema_name=self.output_schema.__name__,
        )
