"""Per-task permission enforcement and prompt-injection safety validation."""

from __future__ import annotations

from typing import Any

from app.core.exceptions import JobOSError
from app.services.agents.execution_context import detect_prompt_injection_signals
from app.services.agents.task_definition import TaskDefinition

ALLOWED_PERMISSION_SCOPES: frozenset[str] = frozenset(
    {
        "read:profile",
        "read:skills",
        "read:jobs",
        "read:projects",
        "read:resumes",
        "write:job_assessments",
        "write:project_rankings",
        "write:agent_outputs",
        "read:system_health",
        "llm:local_generate",
        "llm:cloud_approved_generate",
    }
)

FORBIDDEN_PERMISSIONS: frozenset[str] = frozenset(
    {
        "shell:exec",
        "sql:arbitrary",
        "fs:unrestricted",
        "billing:enable",
    }
)


class PermissionDeniedError(JobOSError):
    """Raised when a task requests disallowed scopes or violates read/write boundaries."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="PERMISSION_DENIED", status_code=403, details=details)


def validate_task_permissions(
    task: TaskDefinition,
    *,
    requested_provider: str | None = None,
    payload: dict[str, Any] | None = None,
) -> list[str]:
    """Verify task permission declarations and scan external payload fields for injection markers."""
    for perm in task.required_permissions:
        if perm in FORBIDDEN_PERMISSIONS or perm not in ALLOWED_PERMISSION_SCOPES:
            raise PermissionDeniedError(
                f"Task '{task.task_id}' declares invalid or prohibited permission '{perm}'.",
                details={"task_id": task.task_id, "permission": perm},
            )
        if perm.startswith("write:") and not task.modifies_app_data:
            raise PermissionDeniedError(
                f"Read-only task '{task.task_id}' cannot request write permission '{perm}'.",
                details={"task_id": task.task_id, "permission": perm},
            )

    if requested_provider and requested_provider not in task.allowed_providers:
        raise PermissionDeniedError(
            f"Provider '{requested_provider}' is not permitted for task '{task.task_id}'.",
            details={
                "task_id": task.task_id,
                "requested_provider": requested_provider,
                "allowed_providers": list(task.allowed_providers),
            },
        )

    warnings: list[str] = []
    if payload:
        for k, v in payload.items():
            if isinstance(v, str):
                hits = detect_prompt_injection_signals(v)
                for h in hits:
                    warnings.append(f"Untrusted field '{k}' contains ignored directive pattern: {h}")
    return warnings
