-- P6.01: Central Agent Orchestrator, Append-Only Execution Ledger, Approval Tokens & Quota Tracking

CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    task_category TEXT NOT NULL,
    requested_operation TEXT NOT NULL,
    provider TEXT CHECK(provider IS NULL OR provider IN ('deterministic', 'ollama', 'gemini_free')),
    model_name TEXT,
    execution_policy TEXT NOT NULL CHECK(
        execution_policy IN ('DETERMINISTIC_ONLY', 'LOCAL_FIRST', 'CLOUD_WITH_EXPLICIT_APPROVAL')
    ),
    execution_mode TEXT NOT NULL DEFAULT 'sync' CHECK(execution_mode IN ('sync', 'async')),
    status TEXT NOT NULL CHECK(
        status IN (
            'queued',
            'running',
            'awaiting_approval',
            'succeeded',
            'failed',
            'cancelled',
            'interrupted',
            'blocked_by_privacy',
            'provider_unavailable',
            'quota_exhausted'
        )
    ),
    priority INTEGER NOT NULL DEFAULT 5,
    input_refs_json TEXT NOT NULL DEFAULT '{}',
    output_ref TEXT,
    redacted_input_summary TEXT,
    output_summary TEXT,
    result_payload_json TEXT,
    data_classification TEXT NOT NULL CHECK(
        data_classification IN ('PUBLIC', 'PERSONAL', 'CONFIDENTIAL', 'SECRET')
    ),
    approval_status TEXT NOT NULL DEFAULT 'not_required' CHECK(
        approval_status IN ('not_required', 'pending', 'approved', 'rejected', 'expired')
    ),
    privacy_gate_status TEXT NOT NULL DEFAULT 'not_evaluated' CHECK(
        privacy_gate_status IN (
            'not_evaluated',
            'passed',
            'redacted_awaiting_approval',
            'blocked_secret',
            'blocked_uncertain',
            'blocked_policy'
        )
    ),
    token_usage_json TEXT NOT NULL DEFAULT '{}',
    retry_count INTEGER NOT NULL DEFAULT 0,
    error_code TEXT,
    safe_error_summary TEXT,
    parent_run_id INTEGER REFERENCES agent_runs(id) ON DELETE SET NULL,
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    duration_ms INTEGER,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES agent_runs(id) ON DELETE RESTRICT,
    event_type TEXT NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL CHECK(
        new_status IN (
            'queued',
            'running',
            'awaiting_approval',
            'succeeded',
            'failed',
            'cancelled',
            'interrupted',
            'blocked_by_privacy',
            'provider_unavailable',
            'quota_exhausted'
        )
    ),
    occurred_at TEXT NOT NULL,
    actor TEXT NOT NULL DEFAULT 'orchestrator',
    provider TEXT,
    model_name TEXT,
    safe_details_json TEXT NOT NULL DEFAULT '{}',
    error_code TEXT,
    safe_error_summary TEXT
);

CREATE TRIGGER IF NOT EXISTS trg_agent_run_events_immutable_update
BEFORE UPDATE ON agent_run_events
BEGIN
    SELECT RAISE(ABORT, 'agent_run_events is append-only and cannot be updated');
END;

CREATE TRIGGER IF NOT EXISTS trg_agent_run_events_immutable_delete
BEFORE DELETE ON agent_run_events
BEGIN
    SELECT RAISE(ABORT, 'agent_run_events is append-only and cannot be deleted');
END;

CREATE TABLE IF NOT EXISTS agent_approval_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER REFERENCES agent_runs(id) ON DELETE CASCADE,
    approval_token TEXT NOT NULL UNIQUE,
    task_id TEXT NOT NULL,
    provider TEXT NOT NULL CHECK(provider IN ('deterministic', 'ollama', 'gemini_free')),
    model_name TEXT,
    payload_sha256 TEXT NOT NULL,
    original_data_classification TEXT NOT NULL CHECK(
        original_data_classification IN ('PUBLIC', 'PERSONAL', 'CONFIDENTIAL', 'SECRET')
    ),
    redacted_fields_json TEXT NOT NULL DEFAULT '[]',
    excluded_fields_json TEXT NOT NULL DEFAULT '[]',
    sanitized_payload_json TEXT NOT NULL DEFAULT '{}',
    provider_terms_notice TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(
        status IN ('pending', 'approved', 'rejected', 'consumed', 'expired', 'invalidated')
    ),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT,
    consumed_at TEXT,
    decision_note TEXT
);

CREATE TABLE IF NOT EXISTS agent_provider_quotas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL CHECK(provider IN ('deterministic', 'ollama', 'gemini_free')),
    model_name TEXT NOT NULL,
    quota_date TEXT NOT NULL,
    requests_today INTEGER NOT NULL DEFAULT 0,
    tokens_today INTEGER NOT NULL DEFAULT 0,
    last_minute_window TEXT,
    requests_this_minute INTEGER NOT NULL DEFAULT 0,
    last_rate_limited_at TEXT,
    quota_exhausted_until TEXT,
    updated_at TEXT NOT NULL,
    UNIQUE(provider, model_name, quota_date)
);

CREATE INDEX IF NOT EXISTS idx_agent_runs_status_created ON agent_runs(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_task_created ON agent_runs(task_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_provider_status ON agent_runs(provider, status);
CREATE INDEX IF NOT EXISTS idx_agent_run_events_run ON agent_run_events(run_id, id ASC);
CREATE INDEX IF NOT EXISTS idx_agent_approvals_run ON agent_approval_requests(run_id, status);
