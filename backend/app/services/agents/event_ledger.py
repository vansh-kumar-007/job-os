"""Append-only execution event ledger backed by agent_run_events table."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.core.config import Settings
from app.core.helpers import utc_now_iso
from app.core.logging import redact_sensitive_text
from app.schemas.agents import AgentRunEventResponse, RunStatus


def append_run_event(
    conn: sqlite3.Connection,
    *,
    run_id: int,
    event_type: str,
    previous_status: RunStatus | None,
    new_status: RunStatus,
    actor: str = "orchestrator",
    provider: str | None = None,
    model_name: str | None = None,
    safe_details: dict[str, Any] | None = None,
    error_code: str | None = None,
    safe_error_summary: str | None = None,
    settings: Settings | None = None,
) -> int:
    """Append an immutable audit event row to `agent_run_events` with secret scrubbing."""
    known_secrets = settings.known_secrets() if settings else ()
    clean_err = (
        redact_sensitive_text(safe_error_summary, known_secrets)[:800]
        if safe_error_summary
        else None
    )
    details_raw = json.dumps(safe_details or {}, ensure_ascii=False, default=str)
    clean_details = redact_sensitive_text(details_raw, known_secrets)

    cur = conn.execute(
        """
        INSERT INTO agent_run_events (
            run_id, event_type, previous_status, new_status, occurred_at,
            actor, provider, model_name, safe_details_json, error_code, safe_error_summary
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            run_id,
            event_type,
            previous_status,
            new_status,
            utc_now_iso(),
            actor,
            provider,
            model_name,
            clean_details,
            error_code,
            clean_err,
        ),
    )
    return int(cur.lastrowid)


def list_events_for_run(conn: sqlite3.Connection, run_id: int) -> list[AgentRunEventResponse]:
    """Fetch chronological immutable events for a run."""
    rows = conn.execute(
        "SELECT * FROM agent_run_events WHERE run_id = ? ORDER BY id ASC;",
        (run_id,),
    ).fetchall()
    out: list[AgentRunEventResponse] = []
    for r in rows:
        try:
            details = json.loads(r["safe_details_json"] or "{}")
            if not isinstance(details, dict):
                details = {}
        except json.JSONDecodeError:
            details = {}
        out.append(
            AgentRunEventResponse(
                id=r["id"],
                run_id=r["run_id"],
                event_type=r["event_type"],
                previous_status=r["previous_status"],
                new_status=r["new_status"],
                occurred_at=r["occurred_at"],
                actor=r["actor"],
                provider=r["provider"],
                model_name=r["model_name"],
                safe_details=details,
                error_code=r["error_code"],
                safe_error_summary=r["safe_error_summary"],
            )
        )
    return out
