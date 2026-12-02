import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Bot, Lock, Play, ShieldAlert, ShieldCheck } from "lucide-react";
import {
  fetchPrivacyPolicies,
  fetchRegisteredTasks,
  previewPrivacy,
  submitAgentRun,
  type AgentRunDetail,
  type PrivacyPolicyRule,
  type PrivacyPreviewResponse,
  type ProviderId,
  type TaskDefinitionItem,
} from "../api/agents";
import { AiProvidersDashboard } from "../components/AiProvidersDashboard";
import { EmptyState, ErrorState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

export function AiAgentsPage() {
  const [tasks, setTasks] = useState<TaskDefinitionItem[]>([]);
  const [policies, setPolicies] = useState<PrivacyPolicyRule[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Interactive Privacy Preview & Runner state
  const [selectedTaskId, setSelectedTaskId] = useState("assistant.career_draft");
  const [targetProvider, setTargetProvider] = useState<ProviderId>("gemini_free");
  const [payloadText, setPayloadText] = useState(
    '{\n  "prompt_goal": "Polish intro paragraph",\n  "candidate_context": {\n    "full_name": "Candidate Example",\n    "email": "private@example.com",\n    "university": "DTU",\n    "cgpa": "8.7"\n  }\n}',
  );
  const [previewRes, setPreviewRes] = useState<PrivacyPreviewResponse | null>(null);
  const [lastRun, setLastRun] = useState<AgentRunDetail | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const loadMeta = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [tList, pList] = await Promise.all([
        fetchRegisteredTasks(),
        fetchPrivacyPolicies(),
      ]);
      setTasks(tList);
      setPolicies(pList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Agent Registry.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadMeta();
  }, [loadMeta]);

  async function handlePreviewPrivacy(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setLastRun(null);
    try {
      const parsed = JSON.parse(payloadText) as Record<string, unknown>;
      const res = await previewPrivacy({
        task_id: selectedTaskId,
        provider: targetProvider,
        payload: parsed,
      });
      setPreviewRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Privacy preview failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDispatchRun() {
    setSubmitting(true);
    setError(null);
    try {
      const parsed = JSON.parse(payloadText) as Record<string, unknown>;
      const res = await submitAgentRun({
        task_id: selectedTaskId,
        execution_policy:
          targetProvider === "deterministic"
            ? "DETERMINISTIC_ONLY"
            : targetProvider === "gemini_free"
              ? "CLOUD_WITH_EXPLICIT_APPROVAL"
              : "LOCAL_FIRST",
        requested_provider: targetProvider,
        payload: parsed,
      });
      setLastRun(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit agent run.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Bot className="h-5 w-5 text-[var(--accent-forest)]" />
            <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
              Central Agent Orchestrator &amp; AI Providers
            </h1>
          </div>
          <p className="text-sm text-[var(--text-secondary)]">
            Single SQLite-audited orchestrator coordinating Deterministic rules, Local Ollama, and privacy-gated Gemini Free Tier.
          </p>
        </div>
        <StatusBadge label="₹0 Lock Active" tone="forest" />
      </div>

      {error && (
        <ErrorState
          title="Orchestrator Notice"
          message={error}
          onRetry={() => void loadMeta()}
        />
      )}

      {/* Provider Dashboard */}
      <AiProvidersDashboard />

      {/* Data Classification & Privacy Policies */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="flex items-center gap-2">
          <Lock className="h-4 w-4 text-[var(--accent-forest)]" />
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            Enforced Data Classification &amp; PII Gate Policies
          </h3>
        </div>
        <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4 text-xs">
          {policies.map((rule) => (
            <div
              key={rule.data_classification}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-3 space-y-1.5"
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-semibold text-[var(--text-primary)]">
                  {rule.data_classification}
                </span>
                <StatusBadge
                  label={rule.data_classification === "SECRET" ? "Strictly Blocked" : "Controlled"}
                  tone={
                    rule.data_classification === "SECRET"
                      ? "earth"
                      : rule.data_classification === "PUBLIC"
                        ? "forest"
                        : "sage"
                  }
                />
              </div>
              <p className="text-[var(--text-secondary)]">{rule.description}</p>
              <p className="text-[11px] text-[var(--text-secondary)]">
                <strong>Gemini Free:</strong> {rule.gemini_free_policy}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* Privacy Preview & Controlled Dispatch Tester */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[var(--accent-forest)]" />
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            Privacy Classification Preview &amp; Task Dispatch Tester
          </h3>
        </div>
        <form onSubmit={(e) => void handlePreviewPrivacy(e)} className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Registered Implemented Task</span>
              <select
                aria-label="Orchestrator Task"
                value={selectedTaskId}
                onChange={(e) => setSelectedTaskId(e.target.value)}
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
              >
                {tasks
                  .filter((t) => t.implemented)
                  .map((t) => (
                    <option key={t.task_id} value={t.task_id}>
                      {t.task_id} — {t.display_name}
                    </option>
                  ))}
              </select>
            </label>
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Target Provider Preview</span>
              <select
                aria-label="Target Provider"
                value={targetProvider}
                onChange={(e) => setTargetProvider(e.target.value as ProviderId)}
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
              >
                <option value="deterministic">Deterministic Engine</option>
                <option value="ollama">Local Ollama</option>
                <option value="gemini_free">Gemini API Free Tier (PII Gated)</option>
              </select>
            </label>
          </div>
          <label className="block space-y-1">
            <span className="text-[var(--text-secondary)] font-medium">JSON Input Payload</span>
            <textarea
              rows={5}
              value={payloadText}
              onChange={(e) => setPayloadText(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 font-mono text-[11px]"
            />
          </label>
          <div className="flex flex-wrap gap-2">
            <button
              type="submit"
              disabled={submitting}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium"
            >
              Preview Privacy &amp; Redaction
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleDispatchRun()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white"
            >
              <Play className="h-3.5 w-3.5" />
              Run via Orchestrator
            </button>
          </div>
        </form>

        {previewRes && (
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                label={`Class: ${previewRes.classification}`}
                tone={previewRes.classification === "SECRET" ? "earth" : "sage"}
              />
              <StatusBadge label={`Gate: ${previewRes.privacy_gate_status}`} tone="charcoal" />
              {previewRes.requires_user_approval && (
                <StatusBadge label="Explicit Single-Use Approval Required" tone="earth" />
              )}
            </div>
            {previewRes.block_reason && (
              <p className="text-[#754B39] flex items-center gap-1">
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                {previewRes.block_reason}
              </p>
            )}
            <p className="text-[11px] text-[var(--text-secondary)]">
              <strong>Provider Terms:</strong> {previewRes.provider_terms_notice}
            </p>
            <p className="text-[11px] text-[var(--text-secondary)]">
              <strong>Redacted fields:</strong>{" "}
              {previewRes.redacted_fields.join(", ") || "None"} ·{" "}
              <strong>Excluded confidential:</strong>{" "}
              {previewRes.excluded_fields.join(", ") || "None"}
            </p>
            <pre className="max-h-40 overflow-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 font-mono text-[11px]">
              {JSON.stringify(previewRes.sanitized_payload, null, 2)}
            </pre>
            <p className="text-[11px] italic text-[var(--text-secondary)]">
              {previewRes.redaction_honesty_note}
            </p>
          </div>
        )}

        {lastRun && (
          <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-3 space-y-1">
            <div className="flex items-center gap-2">
              <span className="font-semibold">
                Run #{lastRun.id} · Status: {lastRun.status}
              </span>
              {lastRun.provider && <StatusBadge label={lastRun.provider} tone="forest" />}
            </div>
            {lastRun.output_summary && <p>{lastRun.output_summary}</p>}
            {lastRun.safe_error_summary && (
              <p className="text-[#754B39]">{lastRun.safe_error_summary}</p>
            )}
            {lastRun.status === "awaiting_approval" && (
              <p className="text-[11px]">
                Paused cleanly BEFORE external call. Inspect and approve or reject in{" "}
                <strong>Agent Activity</strong>.
              </p>
            )}
          </div>
        )}
      </section>

      {/* Centralized Task Registry */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">
          Central Task Registry ({tasks.length})
        </h3>
        {loading ? (
          <p className="text-[var(--text-secondary)]">Loading task registry...</p>
        ) : tasks.length === 0 ? (
          <EmptyState
            title="No Registered Tasks"
            description="Central orchestrator task definitions will appear here."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <th className="py-1.5 pr-3">Task ID</th>
                  <th className="py-1.5 pr-3">Agent</th>
                  <th className="py-1.5 pr-3">Status</th>
                  <th className="py-1.5 pr-3">Class</th>
                  <th className="py-1.5 pr-3">Allowed Backends</th>
                  <th className="py-1.5 pr-3">Policy</th>
                </tr>
              </thead>
              <tbody>
                {tasks.map((t) => (
                  <tr key={t.task_id} className="border-b border-[var(--border-subtle)]/40">
                    <td className="py-2 pr-3 font-mono">{t.task_id}</td>
                    <td className="py-2 pr-3">{t.agent_name}</td>
                    <td className="py-2 pr-3">
                      <StatusBadge
                        label={t.implemented ? "Implemented" : "Planned"}
                        tone={t.implemented ? "forest" : "charcoal"}
                      />
                    </td>
                    <td className="py-2 pr-3">{t.data_classification}</td>
                    <td className="py-2 pr-3">{t.allowed_providers.join(", ")}</td>
                    <td className="py-2 pr-3">{t.default_policy}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
