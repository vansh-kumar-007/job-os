"""SQLite-backed AgentRunManager handling lifecycle transitions, idempotency & crash recovery."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Any

from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.core.helpers import decode_json_list, utc_now_iso
from app.core.logging import redact_sensitive_text
from app.db import DatabaseManager
from app.schemas.agents import (
    AgentRunDetailResponse,
    AgentRunResponse,
    ApprovalRequestSummary,
    ApprovalStatus,
    DataClassification,
    ExecutionMode,
    ExecutionPolicy,
    PrivacyGateStatus,
    ProviderId,
    RunStatus,
)
from app.services.agents.event_ledger import append_run_event, list_events_for_run
from app.services.agents.execution_policy import TERMINAL_RUN_STATUSES, is_valid_transition


def _parse_dt_ms(start_iso: str | None, end_iso: str | None) -> int | None:
    if not start_iso or not end_iso:
        return None
    try:
        s = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
        e = datetime.fromisoformat(end_iso.replace("Z", "+00:00"))
        return max(0, int((e - s).total_seconds() * 1000))
    except Exception:
        return None


def _row_to_run(row: sqlite3.Row) -> AgentRunResponse:
    def _load_dict(raw: str | None) -> dict[str, Any]:
        if not raw:
            return {}
        try:
            obj = json.loads(raw)
            return obj if isinstance(obj, dict) else {}
        except json.JSONDecodeError:
            return {}

    return AgentRunResponse(
        id=row["id"],
        task_id=row["task_id"],
        agent_name=row["agent_name"],
        task_category=row["task_category"],
        requested_operation=row["requested_operation"],
        provider=row["provider"],
        model_name=row["model_name"],
        execution_policy=row["execution_policy"],
        execution_mode=row["execution_mode"],
        status=row["status"],
        priority=row["priority"],
        input_refs=_load_dict(row["input_refs_json"]),
        output_ref=row["output_ref"],
        redacted_input_summary=row["redacted_input_summary"],
        output_summary=row["output_summary"],
        result_payload=_load_dict(row["result_payload_json"]) if row["result_payload_json"] else None,
        data_classification=row["data_classification"],
        approval_status=row["approval_status"],
        privacy_gate_status=row["privacy_gate_status"],
        token_usage=_load_dict(row["token_usage_json"]),
        retry_count=row["retry_count"],
        error_code=row["error_code"],
        safe_error_summary=row["safe_error_summary"],
        parent_run_id=row["parent_run_id"],
        idempotency_key=row["idempotency_key"],
        created_at=row["created_at"],
        started_at=row["started_at"],
        completed_at=row["completed_at"],
        duration_ms=row["duration_ms"],
        updated_at=row["updated_at"],
    )


def _row_to_approval(row: sqlite3.Row) -> ApprovalRequestSummary:
    try:
        sanitized = json.loads(row["sanitized_payload_json"] or "{}")
    except json.JSONDecodeError:
        sanitized = {}
    return ApprovalRequestSummary(
        id=row["id"],
        run_id=row["run_id"],
        approval_token=row["approval_token"],
        task_id=row["task_id"],
        provider=row["provider"],
        model_name=row["model_name"],
        payload_sha256=row["payload_sha256"],
        original_data_classification=row["original_data_classification"],
        redacted_fields=decode_json_list(row["redacted_fields_json"]),
        excluded_fields=decode_json_list(row["excluded_fields_json"]),
        sanitized_payload=sanitized if isinstance(sanitized, dict) else {},
        provider_terms_notice=row["provider_terms_notice"],
        status=row["status"],
        created_at=row["created_at"],
        expires_at=row["expires_at"],
        decided_at=row["decided_at"],
        consumed_at=row["consumed_at"],
        decision_note=row["decision_note"],
    )


class AgentRunManager:
    """Manages SQLite persistence and validated transitions for agent_runs."""

    def __init__(self, db: DatabaseManager, settings: Settings | None = None) -> None:
        self.db = db
        self.settings = settings

    def _scrub(self, text: str | None) -> str | None:
        if not text:
            return text
        known = self.settings.known_secrets() if self.settings else ()
        return redact_sensitive_text(text, known)

    def find_by_idempotency_key(self, key: str) -> AgentRunResponse | None:
        if not key:
            return None
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM agent_runs WHERE idempotency_key = ?;", (key,)
            ).fetchone()
            return _row_to_run(row) if row is not None else None

    def create_run(
        self,
        *,
        task_id: str,
        agent_name: str,
        task_category: str,
        requested_operation: str,
        execution_policy: ExecutionPolicy,
        execution_mode: ExecutionMode,
        data_classification: DataClassification,
        priority: int = 5,
        provider: ProviderId | None = None,
        model_name: str | None = None,
        input_refs: dict[str, Any] | None = None,
        redacted_input_summary: str | None = None,
        parent_run_id: int | None = None,
        idempotency_key: str | None = None,
        initial_status: RunStatus = "queued",
        approval_status: ApprovalStatus = "not_required",
        privacy_gate_status: PrivacyGateStatus = "not_evaluated",
    ) -> AgentRunResponse:
        if not is_valid_transition(None, initial_status):
            raise ConflictError(f"Invalid initial agent run status '{initial_status}'.")
        now = utc_now_iso()
        clean_summary = self._scrub(redacted_input_summary)
        refs_clean = self._scrub(json.dumps(input_refs or {}, ensure_ascii=False, default=str)) or "{}"

        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO agent_runs (
                    task_id, agent_name, task_category, requested_operation,
                    provider, model_name, execution_policy, execution_mode, status,
                    priority, input_refs_json, redacted_input_summary, data_classification,
                    approval_status, privacy_gate_status, parent_run_id, idempotency_key,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    task_id,
                    agent_name,
                    task_category,
                    requested_operation,
                    provider,
                    model_name,
                    execution_policy,
                    execution_mode,
                    initial_status,
                    priority,
                    refs_clean,
                    clean_summary,
                    data_classification,
                    approval_status,
                    privacy_gate_status,
                    parent_run_id,
                    idempotency_key,
                    now,
                    now,
                ),
            )
            run_id = int(cur.lastrowid)
            append_run_event(
                conn,
                run_id=run_id,
                event_type="run_created",
                previous_status=None,
                new_status=initial_status,
                actor="orchestrator",
                provider=provider,
                model_name=model_name,
                safe_details={
                    "task_id": task_id,
                    "execution_policy": execution_policy,
                    "execution_mode": execution_mode,
                    "data_classification": data_classification,
                },
                settings=self.settings,
            )
            row = conn.execute("SELECT * FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            assert row is not None
            return _row_to_run(row)

    def transition_run(
        self,
        run_id: int,
        new_status: RunStatus,
        *,
        event_type: str,
        actor: str = "orchestrator",
        provider: ProviderId | None = None,
        model_name: str | None = None,
        approval_status: ApprovalStatus | None = None,
        privacy_gate_status: PrivacyGateStatus | None = None,
        output_ref: str | None = None,
        output_summary: str | None = None,
        result_payload: dict[str, Any] | None = None,
        token_usage: dict[str, Any] | None = None,
        retry_count: int | None = None,
        error_code: str | None = None,
        safe_error_summary: str | None = None,
        safe_details: dict[str, Any] | None = None,
    ) -> AgentRunResponse:
        now = utc_now_iso()
        with self.db.transaction() as conn:
            existing = conn.execute("SELECT * FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            if existing is None:
                raise NotFoundError(f"Agent run {run_id} was not found.")
            prev_status: RunStatus = existing["status"]
            if not is_valid_transition(prev_status, new_status):
                raise ConflictError(
                    f"Illegal run status transition from '{prev_status}' to '{new_status}' for run {run_id}."
                )

            started_at = existing["started_at"] or (now if new_status == "running" else None)
            completed_at = now if new_status in TERMINAL_RUN_STATUSES else existing["completed_at"]
            duration_ms = (
                _parse_dt_ms(started_at or existing["created_at"], completed_at)
                if new_status in TERMINAL_RUN_STATUSES
                else existing["duration_ms"]
            )

            eff_provider = provider if provider is not None else existing["provider"]
            eff_model = model_name if model_name is not None else existing["model_name"]
            clean_out_sum = self._scrub(output_summary) if output_summary is not None else existing["output_summary"]
            clean_err_sum = self._scrub(safe_error_summary) if safe_error_summary is not None else existing["safe_error_summary"]
            clean_payload_json = (
                self._scrub(json.dumps(result_payload, ensure_ascii=False, default=str))
                if result_payload is not None
                else existing["result_payload_json"]
            )

            conn.execute(
                """
                UPDATE agent_runs
                SET status = ?,
                    provider = ?,
                    model_name = ?,
                    approval_status = COALESCE(?, approval_status),
                    privacy_gate_status = COALESCE(?, privacy_gate_status),
                    output_ref = COALESCE(?, output_ref),
                    output_summary = ?,
                    result_payload_json = ?,
                    token_usage_json = COALESCE(?, token_usage_json),
                    retry_count = COALESCE(?, retry_count),
                    error_code = COALESCE(?, error_code),
                    safe_error_summary = ?,
                    started_at = ?,
                    completed_at = ?,
                    duration_ms = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    new_status,
                    eff_provider,
                    eff_model,
                    approval_status,
                    privacy_gate_status,
                    output_ref,
                    clean_out_sum,
                    clean_payload_json,
                    json.dumps(token_usage, ensure_ascii=False) if token_usage is not None else None,
                    retry_count,
                    error_code,
                    clean_err_sum,
                    started_at,
                    completed_at,
                    duration_ms,
                    now,
                    run_id,
                ),
            )
            append_run_event(
                conn,
                run_id=run_id,
                event_type=event_type,
                previous_status=prev_status,
                new_status=new_status,
                actor=actor,
                provider=eff_provider,
                model_name=eff_model,
                safe_details=safe_details,
                error_code=error_code,
                safe_error_summary=clean_err_sum,
                settings=self.settings,
            )
            updated = conn.execute("SELECT * FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            assert updated is not None
            return _row_to_run(updated)

    def record_stage_event(
        self,
        run_id: int,
        *,
        event_type: str,
        actor: str = "orchestrator",
        provider: str | None = None,
        model_name: str | None = None,
        safe_details: dict[str, Any] | None = None,
    ) -> None:
        """Append a non-transition lifecycle stage event cleanly."""
        with self.db.transaction() as conn:
            row = conn.execute("SELECT status, provider, model_name FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            if row is None:
                return
            append_run_event(
                conn,
                run_id=run_id,
                event_type=event_type,
                previous_status=row["status"],
                new_status=row["status"],
                actor=actor,
                provider=provider or row["provider"],
                model_name=model_name or row["model_name"],
                safe_details=safe_details,
                settings=self.settings,
            )

    def recover_interrupted_runs(self) -> list[int]:
        """Detect leftover `queued` or `running` runs after an unclean shutdown and mark them `interrupted`."""
        with self.db.connection() as conn:
            stale_rows = conn.execute(
                "SELECT id FROM agent_runs WHERE status IN ('queued', 'running');"
            ).fetchall()
            stale_ids = [int(r["id"]) for r in stale_rows]

        recovered: list[int] = []
        for rid in stale_ids:
            try:
                self.transition_run(
                    rid,
                    "interrupted",
                    event_type="startup_crash_recovery",
                    actor="system_recovery",
                    error_code="PROCESS_INTERRUPTED",
                    safe_error_summary="Process stopped before task execution finished; marked interrupted on restart.",
                    safe_details={"recovered_at": datetime.now(timezone.utc).isoformat()},
                )
                recovered.append(rid)
            except Exception:
                continue
        return recovered

    def list_runs(
        self,
        *,
        status: str | None = None,
        agent_name: str | None = None,
        task_id: str | None = None,
        provider: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentRunResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if agent_name:
            clauses.append("agent_name = ?")
            params.append(agent_name)
        if task_id:
            clauses.append("task_id = ?")
            params.append(task_id)
        if provider:
            clauses.append("provider = ?")
            params.append(provider)
        if date_from:
            clauses.append("created_at >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("created_at <= ?")
            params.append(date_to)

        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM agent_runs {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?;"
        params.extend([max(1, min(limit, 200)), max(0, offset)])
        with self.db.connection() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
            return [_row_to_run(r) for r in rows]

    def get_run_detail(self, run_id: int) -> AgentRunDetailResponse:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Agent run {run_id} was not found.")
            events = list_events_for_run(conn, run_id)
            app_row = conn.execute(
                """
                SELECT * FROM agent_approval_requests
                WHERE run_id = ? AND status = 'pending'
                ORDER BY id DESC LIMIT 1;
                """,
                (run_id,),
            ).fetchone()
            pending = _row_to_approval(app_row) if app_row is not None else None
            base = _row_to_run(row)
            return AgentRunDetailResponse(
                **base.model_dump(),
                events=events,
                pending_approval=pending,
            )

    def get_run_events(self, run_id: int):
        with self.db.connection() as conn:
            row = conn.execute("SELECT id FROM agent_runs WHERE id = ?;", (run_id,)).fetchone()
            if row is None:
                raise NotFoundError(f"Agent run {run_id} was not found.")
            return list_events_for_run(conn, run_id)
