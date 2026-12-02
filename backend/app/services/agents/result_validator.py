"""Strict schema & DB-grounding output validator for orchestrator task executions."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.exceptions import JobOSError
from app.db import DatabaseManager


class OutputValidationError(JobOSError):
    """Raised when an AI or handler output violates its expected Pydantic schema or grounding rules."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="OUTPUT_VALIDATION_ERROR", status_code=422, details=details)


def validate_task_output(
    raw_output: dict[str, Any] | str,
    schema_cls: type[BaseModel],
    *,
    db: DatabaseManager | None = None,
) -> dict[str, Any]:
    """Parse raw dict or JSON text into `schema_cls` and verify referenced entity IDs when present."""
    parsed: Any = raw_output
    if isinstance(raw_output, str):
        text = raw_output.strip()
        # Strip accidental markdown code fences
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise OutputValidationError(
                f"Provider returned malformed JSON output: {exc.msg}",
                details={"position": exc.pos},
            ) from exc

    if not isinstance(parsed, dict):
        raise OutputValidationError("Validated task output must be a JSON object.")

    try:
        validated = schema_cls(**parsed)
    except ValidationError as exc:
        raise OutputValidationError(
            "Task output failed Pydantic schema validation.",
            details={"errors": exc.errors()},
        ) from exc

    data = validated.model_dump()
    if db is not None:
        _verify_referenced_ids(db, data)
    return data


def _verify_referenced_ids(db: DatabaseManager, data: dict[str, Any]) -> None:
    """Reject outputs claiming non-existent DB IDs when grounding ID fields are present."""
    checks = (
        ("referenced_job_ids", "jobs"),
        ("referenced_skill_ids", "skills"),
        ("referenced_repository_ids", "github_repositories"),
    )
    with db.connection() as conn:
        for field_name, table_name in checks:
            ids = data.get(field_name)
            if not ids or not isinstance(ids, list):
                continue
            for item_id in ids:
                if not isinstance(item_id, int):
                    raise OutputValidationError(
                        f"Field '{field_name}' contains non-integer reference ID."
                    )
                exists = conn.execute(
                    f"SELECT 1 FROM {table_name} WHERE id = ?;", (item_id,)
                ).fetchone()
                if exists is None:
                    raise OutputValidationError(
                        f"Ungrounded claim rejected: {table_name} ID {item_id} does not exist in database."
                    )
