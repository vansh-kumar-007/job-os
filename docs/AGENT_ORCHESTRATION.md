# Central Agent Orchestrator & Execution Ledger (`P6.01`)

> Replaces fragmented autonomous agent loops with **one single central coordinator** (`backend/app/services/agents/orchestrator.py`) backed by SQLite WAL persistence (`0021_agent_orchestrator_and_ledger.sql`).

---

## 1. Modular Architecture (`backend/app/services/agents/`)

| Component | Module | Responsibility |
| :--- | :--- | :--- |
| **Orchestrator** | `orchestrator.py` | Coordinates full task lifecycle, crash recovery (`startup()`), graceful `shutdown()`, and privacy pauses. |
| **Task Registry** | `registry.py`, `task_definition.py` | Centralized definition of input/output schemas, permissions, provider allowlists, timeouts, retries, data classifications & `implemented` status. |
| **Context & Security** | `execution_context.py`, `permissions.py`, `result_validator.py` | Scoped service handles, `<untrusted_data>` XML delimiters for untrusted inputs, forbidden scope rejection (`shell:exec`, `sql:arbitrary`), and Pydantic/DB-ID grounding checks. |
| **Routing & Policy** | `execution_policy.py`, `provider_router.py` | Enforces `DETERMINISTIC_ONLY`, `LOCAL_FIRST`, and `CLOUD_WITH_EXPLICIT_APPROVAL` policies + non-secret SQLite preferences. |
| **Ledger & Queue** | `run_manager.py`, `event_ledger.py`, `task_queue.py` | Persists `agent_runs`, trigger-enforced immutable `agent_run_events`, bounded concurrency (`max_workers=2`), cooperative cancellation, and restart recovery. |

---

## 2. Controlled Execution Lifecycle

1. **Task Registry Validation** -> rejects unknown or unimplemented future milestone tasks cleanly.
2. **Idempotency Lookup** -> reuses prior run on matching `idempotency_key`.
3. **Input Schema Validation** -> validates payload against Task `input_schema`.
4. **Permission & Injection Check** -> scans untrusted inputs for override phrases and validates declared scopes.
5. **Routing Policy Selection** -> resolves candidate backends without silently falling back to paid models or cloud LLMs.
6. **Data Classification & PII Gate** -> blocks `SECRET` everywhere, redacts PII, blocks uncertain classifications, and pauses for single-use consent on external cloud requests (`awaiting_approval`).
7. **Bounded Provider Execution** -> executes via Deterministic Engine, Local Ollama, or Approved Gemini Free with timeout & retry limits.
8. **Output Validation & Ledger Commit** -> validates structured JSON output and records scrubbed summaries/metrics in `agent_runs` + append-only `agent_run_events`.

---

## 3. Run Status State Machine & Startup Recovery

Supported statuses (`agent_runs.status`): `queued`, `running`, `awaiting_approval`, `succeeded`, `failed`, `cancelled`, `interrupted`, `blocked_by_privacy`, `provider_unavailable`, `quota_exhausted`.

- **Append-Only Triggers (`0021`):** `trg_agent_run_events_immutable_update` and `trg_agent_run_events_immutable_delete` block edits/deletes at the SQLite engine level.
- **Process Crash Detection:** At backend lifespan startup, any leftover `queued` or `running` runs from a prior unclean shutdown are automatically transitioned to `interrupted` with event `startup_crash_recovery`.
