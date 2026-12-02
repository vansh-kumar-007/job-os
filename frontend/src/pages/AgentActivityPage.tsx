import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import {
  approveAgentRun,
  cancelAgentRun,
  fetchAgentRunDetail,
  listAgentRuns,
  rejectAgentRun,
  type AgentRunDetail,
  type AgentRunItem,
  type RunStatus,
} from "../api/agents";
import { EmptyState, ErrorState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const STATUS_FILTER_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "All Runs" },
  { value: "awaiting_approval", label: "Awaiting Approval" },
  { value: "running", label: "Running" },
  { value: "queued", label: "Queued" },
  { value: "succeeded", label: "Succeeded" },
  { value: "blocked_by_privacy", label: "Blocked by Privacy" },
  { value: "provider_unavailable", label: "Provider Unavailable" },
  { value: "quota_exhausted", label: "Quota Exhausted" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
  { value: "interrupted", label: "Interrupted" },
];

function runStatusTone(status: RunStatus): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "succeeded") return "forest";
  if (status === "running" || status === "queued") return "sage";
  if (
    status === "blocked_by_privacy" ||
    status === "failed" ||
    status === "quota_exhausted" ||
    status === "interrupted" ||
    status === "awaiting_approval"
  ) {
    return "earth";
  }
  return "charcoal";
}

export function AgentActivityPage() {
  const [runs, setRuns] = useState<AgentRunItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [taskSearch, setTaskSearch] = useState("");
  const [selectedDetail, setSelectedDetail] = useState<AgentRunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoadingId, setActionLoadingId] = useState<number | null>(null);
  const [consentChecked, setConsentChecked] = useState<Record<number, boolean>>({});
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadRuns = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await listAgentRuns({
        status: statusFilter || undefined,
        provider: providerFilter || undefined,
        task_id: taskSearch.trim() || undefined,
        limit: 100,
      });
      setRuns(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agent_runs ledger.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, providerFilter, taskSearch]);

  useEffect(() => {
    void loadRuns();
  }, [loadRuns]);

  async function toggleDetail(runId: number) {
    if (selectedDetail?.id === runId) {
      setSelectedDetail(null);
      return;
    }
    try {
      const detail = await fetchAgentRunDetail(runId);
      setSelectedDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to inspect run details.");
    }
  }

  async function handleApprove(detail: AgentRunDetail) {
    if (!detail.pending_approval) return;
    setActionLoadingId(detail.id);
    setError(null);
    setFeedback(null);
    try {
      const updated = await approveAgentRun(detail.id, {
        approval_token: detail.pending_approval.approval_token,
        confirm_external_data_warning: Boolean(consentChecked[detail.id]),
        note: "Single-use consent approved via Agent Activity ledger",
      });
      setSelectedDetail(updated);
      setFeedback(`Run #${detail.id} approved once and executed (${updated.status}).`);
      await loadRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval execution failed.");
    } finally {
      setActionLoadingId(null);
    }
  }

  async function handleReject(runId: number) {
    setActionLoadingId(runId);
    setError(null);
    try {
      const updated = await rejectAgentRun(runId, "Rejected at outbound privacy gate.");
      setSelectedDetail(updated);
      setFeedback(`Run #${runId} rejected cleanly with zero external transmission.`);
      await loadRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed.");
    } finally {
      setActionLoadingId(null);
    }
  }

  async function handleCancel(runId: number) {
    setActionLoadingId(runId);
    setError(null);
    try {
      const updated = await cancelAgentRun(runId);
      setSelectedDetail(updated);
      await loadRuns();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed.");
    } finally {
      setActionLoadingId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Activity className="h-5 w-5 text-[var(--accent-forest)]" />
            <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
              Agent Activity &amp; Execution Ledger
            </h1>
          </div>
          <p className="text-sm text-[var(--text-secondary)]">
            Append-only SQLite audit history across `agent_runs` and `agent_run_events` (zero secrets or raw PII exposed).
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadRuns()}
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Ledger
        </button>
      </div>

      {/* Filters Bar */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center gap-3 text-xs">
        <select
          aria-label="Filter by Status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        >
          {STATUS_FILTER_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by Provider"
          value={providerFilter}
          onChange={(e) => setProviderFilter(e.target.value)}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        >
          <option value="">All Providers</option>
          <option value="deterministic">Deterministic Engine</option>
          <option value="ollama">Local Ollama</option>
          <option value="gemini_free">Gemini Free Tier</option>
        </select>

        <input
          type="text"
          value={taskSearch}
          onChange={(e) => setTaskSearch(e.target.value)}
          placeholder="Exact task_id filter (e.g. assistant.career_draft)..."
          className="flex-1 min-w-[220px] rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        />
      </div>

      {error && (
        <ErrorState
          title="Execution Ledger Notice"
          message={error}
          onRetry={() => void loadRuns()}
        />
      )}
      {feedback && (
        <p className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
          {feedback}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-[var(--text-secondary)]">Loading agent execution ledger...</p>
      ) : runs.length === 0 ? (
        <EmptyState
          title="No Recorded Agent Runs Match Filter"
          description="Orchestrated deterministic workflows, privacy gate blocks, and AI runs are persisted cleanly in SQLite."
        />
      ) : (
        <div className="space-y-3">
          {runs.map((r) => {
            const isExpanded = selectedDetail?.id === r.id;
            const d = isExpanded ? selectedDetail : null;
            return (
              <div
                key={r.id}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2.5 text-xs"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-semibold text-[var(--text-primary)]">
                        #{r.id}
                      </span>
                      <span className="font-semibold text-sm text-[var(--text-primary)]">
                        {r.requested_operation}
                      </span>
                      <StatusBadge label={r.status} tone={runStatusTone(r.status)} />
                      {r.provider && <StatusBadge label={r.provider} tone="sage" />}
                      <StatusBadge label={r.data_classification} tone="charcoal" />
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] font-mono">
                      {r.agent_name} · {r.task_id} · policy={r.execution_policy}
                      {r.model_name ? ` · model=${r.model_name}` : ""}
                      {r.duration_ms !== null ? ` · ${r.duration_ms}ms` : ""}
                    </p>
                    {r.output_summary && (
                      <p className="text-[var(--text-secondary)]">{r.output_summary}</p>
                    )}
                    {r.safe_error_summary && (
                      <p className="text-[#754B39] font-medium">{r.safe_error_summary}</p>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {(r.status === "queued" || r.status === "running") && (
                      <button
                        type="button"
                        disabled={actionLoadingId === r.id}
                        onClick={() => void handleCancel(r.id)}
                        className="rounded border border-[#754B39]/40 px-2.5 py-1 text-[#754B39]"
                      >
                        Cancel
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void toggleDetail(r.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-medium"
                    >
                      {isExpanded ? (
                        <>
                          Hide Trace <ChevronUp className="h-3.5 w-3.5" />
                        </>
                      ) : (
                        <>
                          Inspect Events &amp; Privacy <ChevronDown className="h-3.5 w-3.5" />
                        </>
                      )}
                    </button>
                  </div>
                </div>

                {d && (
                  <div className="border-t border-[var(--border-subtle)] pt-3 space-y-3">
                    {/* Prominent Outbound Approval Panel when awaiting_approval */}
                    {d.status === "awaiting_approval" && d.pending_approval && (
                      <div className="rounded-lg border border-[#754B39]/45 bg-[#754B39]/10 p-3.5 space-y-2.5">
                        <div className="flex items-center gap-1.5 font-semibold text-[#754B39]">
                          <ShieldAlert className="h-4 w-4 shrink-0" />
                          <span>
                            External Cloud Approval Required Before Transmission (One-Time Token)
                          </span>
                        </div>
                        <p className="text-[11px] text-[#754B39]">
                          {d.pending_approval.provider_terms_notice}
                        </p>
                        <p className="text-[11px] text-[var(--text-primary)]">
                          <strong>Redacted fields:</strong>{" "}
                          {d.pending_approval.redacted_fields.join(", ") || "None"} ·{" "}
                          <strong>Excluded fields:</strong>{" "}
                          {d.pending_approval.excluded_fields.join(", ") || "None"}
                        </p>
                        <pre className="max-h-40 overflow-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 font-mono text-[11px]">
                          {JSON.stringify(d.pending_approval.sanitized_payload, null, 2)}
                        </pre>
                        <label className="flex items-center gap-2 text-[11px] font-medium">
                          <input
                            type="checkbox"
                            checked={Boolean(consentChecked[d.id])}
                            onChange={(e) =>
                              setConsentChecked((prev) => ({
                                ...prev,
                                [d.id]: e.target.checked,
                              }))
                            }
                          />
                          <span>
                            I acknowledge Google Free Tier terms and authorize transmitting ONLY this redacted payload once.
                          </span>
                        </label>
                        <div className="flex flex-wrap gap-2">
                          <button
                            type="button"
                            disabled={actionLoadingId === d.id || !consentChecked[d.id]}
                            onClick={() => void handleApprove(d)}
                            className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white disabled:opacity-50"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            Approve This Request Once
                          </button>
                          <button
                            type="button"
                            disabled={actionLoadingId === d.id}
                            onClick={() => void handleReject(d.id)}
                            className="inline-flex items-center gap-1 rounded border border-[#754B39]/50 px-3 py-1.5 font-medium text-[#754B39]"
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            Reject External Send
                          </button>
                        </div>
                      </div>
                    )}

                    {/* Immutable Event Timeline */}
                    <div className="space-y-1.5">
                      <p className="font-semibold text-[var(--text-primary)]">
                        Append-Only Event Timeline ({d.events.length})
                      </p>
                      <div className="space-y-1">
                        {d.events.map((ev) => (
                          <div
                            key={ev.id}
                            className="flex flex-wrap justify-between gap-2 rounded border border-[var(--border-subtle)]/60 bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px]"
                          >
                            <span>
                              <strong>{ev.event_type}</strong> ({ev.previous_status ?? "start"} →{" "}
                              {ev.new_status}) · actor={ev.actor}
                              {ev.provider ? ` · provider=${ev.provider}` : ""}
                              {ev.safe_error_summary ? ` — ${ev.safe_error_summary}` : ""}
                            </span>
                            <span className="font-mono text-[var(--text-secondary)]">
                              {ev.occurred_at}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
