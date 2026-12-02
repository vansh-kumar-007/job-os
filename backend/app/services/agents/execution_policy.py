"""Execution policies and validated run-status state transitions for the Agent Orchestrator."""

from __future__ import annotations

from app.schemas.agents import DataClassification, ExecutionPolicy, RunStatus

POLICY_DETERMINISTIC_ONLY: ExecutionPolicy = "DETERMINISTIC_ONLY"
POLICY_LOCAL_FIRST: ExecutionPolicy = "LOCAL_FIRST"
POLICY_CLOUD_WITH_APPROVAL: ExecutionPolicy = "CLOUD_WITH_EXPLICIT_APPROVAL"

TERMINAL_RUN_STATUSES: frozenset[RunStatus] = frozenset(
    {
        "succeeded",
        "failed",
        "cancelled",
        "interrupted",
        "blocked_by_privacy",
        "provider_unavailable",
        "quota_exhausted",
    }
)

ACTIVE_RUN_STATUSES: frozenset[RunStatus] = frozenset({"queued", "running", "awaiting_approval"})

# Centralized strict state-machine transition map
VALID_RUN_TRANSITIONS: dict[RunStatus | None, frozenset[RunStatus]] = {
    None: frozenset({"queued", "running", "awaiting_approval", "blocked_by_privacy"}),
    "queued": frozenset(
        {
            "running",
            "awaiting_approval",
            "cancelled",
            "interrupted",
            "blocked_by_privacy",
            "provider_unavailable",
            "quota_exhausted",
            "failed",
        }
    ),
    "running": frozenset(
        {
            "succeeded",
            "failed",
            "cancelled",
            "interrupted",
            "awaiting_approval",
            "blocked_by_privacy",
            "provider_unavailable",
            "quota_exhausted",
        }
    ),
    "awaiting_approval": frozenset(
        {
            "queued",
            "running",
            "cancelled",
            "blocked_by_privacy",
            "failed",
        }
    ),
    # Terminal states cannot transition silently to active/other outcomes!
    "succeeded": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
    "interrupted": frozenset(),
    "blocked_by_privacy": frozenset(),
    "provider_unavailable": frozenset(),
    "quota_exhausted": frozenset(),
}

SENSITIVE_CLASSIFICATIONS: frozenset[DataClassification] = frozenset(
    {"PERSONAL", "CONFIDENTIAL", "SECRET"}
)


def is_valid_transition(previous: RunStatus | None, new: RunStatus) -> bool:
    """Return True if transitioning run status from `previous` -> `new` is legal."""
    return new in VALID_RUN_TRANSITIONS.get(previous, frozenset())
