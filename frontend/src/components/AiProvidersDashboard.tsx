import { useCallback, useEffect, useState } from "react";
import { Cpu, Globe, RefreshCw, ShieldAlert, ShieldCheck, Wrench } from "lucide-react";
import {
  fetchAiPreferences,
  fetchProviderStatuses,
  testProviderConnection,
  updateAiPreferences,
  type AIProviderPreferences,
  type ExecutionPolicy,
  type ProviderId,
  type ProviderStatus,
  type ProviderTestResponse,
} from "../api/agents";
import { ErrorState, LoadingState } from "./StatePanels";
import { OllamaBenchmarkPanel } from "./OllamaBenchmarkPanel";
import { StatusBadge } from "./StatusBadge";

const STATUS_TONE: Record<
  ProviderStatus["status"],
  "forest" | "sage" | "earth" | "charcoal"
> = {
  available: "forest",
  not_detected: "charcoal",
  disabled: "sage",
  misconfigured: "earth",
  quota_exhausted: "earth",
  error: "earth",
};

interface AiProvidersDashboardProps {
  onPreferencesChanged?: (prefs: AIProviderPreferences) => void;
}

export function AiProvidersDashboard({ onPreferencesChanged }: AiProvidersDashboardProps) {
  const [providers, setProviders] = useState<ProviderStatus[]>([]);
  const [prefs, setPrefs] = useState<AIProviderPreferences | null>(null);
  const [testResults, setTestResults] = useState<Record<string, ProviderTestResponse>>({});
  const [testingId, setTestingId] = useState<ProviderId | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [statuses, prefData] = await Promise.all([
        fetchProviderStatuses(),
        fetchAiPreferences(),
      ]);
      setProviders(statuses);
      setPrefs(prefData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load AI provider status.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleTest(pid: ProviderId) {
    setTestingId(pid);
    setError(null);
    try {
      const res = await testProviderConnection(pid);
      setTestResults((prev) => ({ ...prev, [pid]: res }));
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to test ${pid}.`);
    } finally {
      setTestingId(null);
    }
  }

  async function handleSavePref(patch: Partial<AIProviderPreferences>) {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateAiPreferences(patch);
      setPrefs(updated);
      onPreferencesChanged?.(updated);
      setNotice("AI routing & privacy preferences saved (zero secrets stored in SQLite).");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update AI preferences.");
    } finally {
      setSaving(false);
    }
  }

  if (loading && providers.length === 0) {
    return <LoadingState message="Checking deterministic, Ollama & Gemini provider posture..." />;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-base font-semibold text-[var(--text-primary)]">
            AI Providers &amp; Privacy Guardrails (₹0 Architecture)
          </h3>
          <p className="text-xs text-[var(--text-secondary)]">
            Deterministic engine works completely offline. Local Ollama handles private data; Gemini Free requires opt-in and per-request PII consent.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadAll()}
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Status
        </button>
      </div>

      {error && (
        <ErrorState
          title="Provider Configuration Notice"
          message={error}
          onRetry={() => void loadAll()}
        />
      )}
      {notice && (
        <p className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
          {notice}
        </p>
      )}

      {/* Provider Cards Grid */}
      <div className="grid gap-4 lg:grid-cols-3">
        {providers.map((p) => {
          const testRes = testResults[p.provider_id];
          const Icon =
            p.provider_id === "deterministic"
              ? Wrench
              : p.provider_id === "ollama"
                ? Cpu
                : Globe;

          return (
            <div
              key={p.provider_id}
              className="flex flex-col justify-between rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs"
            >
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-[var(--accent-forest)] shrink-0" />
                    <div>
                      <h4 className="font-semibold text-sm text-[var(--text-primary)]">
                        {p.display_name}
                      </h4>
                      <span className="font-mono text-[11px] text-[var(--text-secondary)]">
                        {p.endpoint ?? "in-process"}
                      </span>
                    </div>
                  </div>
                  <StatusBadge label={p.status.replace("_", " ")} tone={STATUS_TONE[p.status]} />
                </div>

                <p className="text-[var(--text-secondary)]">{p.status_message}</p>

                {p.provider_id === "deterministic" && (
                  <div className="flex flex-wrap gap-1.5">
                    <StatusBadge label="Always Available" tone="forest" />
                    <StatusBadge label="₹0 Offline" tone="sage" />
                    <StatusBadge label="Zero Network" tone="charcoal" />
                  </div>
                )}

                {p.provider_id === "ollama" && (
                  <div className="space-y-2">
                    <div className="flex flex-wrap gap-1.5">
                      <StatusBadge
                        label={`CLI: ${p.executable_found ? "Detected" : "Not detected"}`}
                        tone={p.executable_found ? "forest" : "charcoal"}
                      />
                      <StatusBadge
                        label={`Daemon: ${p.service_running ? "Running" : "Not running"}`}
                        tone={p.service_running ? "forest" : "charcoal"}
                      />
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)]">
                      Installed models:{" "}
                      {p.available_models.length > 0
                        ? p.available_models.map((m) => `${m.model_id} (${m.license_name})`).join(", ")
                        : "Not available (no auto-downloads in P6.01)"}
                    </p>
                    {p.candidate_recommendations.length > 0 && (
                      <details className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)]/70 p-2">
                        <summary className="cursor-pointer font-medium text-[var(--text-primary)]">
                          RTX 3050 6GB Hardware Candidates ({p.candidate_recommendations.length})
                        </summary>
                        <ul className="mt-1.5 space-y-1 text-[11px] text-[var(--text-secondary)]">
                          {p.candidate_recommendations.map((c) => (
                            <li key={c.model_id}>
                              <strong>{c.model_id}</strong> (~{c.vram_estimate_gb} GB VRAM · {c.license_name})
                            </li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </div>
                )}

                {p.provider_id === "gemini_free" && (
                  <div className="space-y-2">
                    <div className="flex flex-wrap gap-1.5">
                      <StatusBadge
                        label={`API Key: ${p.credentials_present ? "Configured (.env)" : "Not Set"}`}
                        tone={p.credentials_present ? "forest" : "charcoal"}
                      />
                      <StatusBadge
                        label={p.enabled ? "Opt-In: Enabled" : "Opt-In: Disabled"}
                        tone={p.enabled ? "sage" : "charcoal"}
                      />
                      <StatusBadge label={`Verified ${p.last_verified_date}`} tone="forest" />
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)]">
                      Model: <code>{p.selected_model}</code> · Requests today:{" "}
                      <code>{String(p.quota_status.requests_today ?? 0)}</code> · Billing &amp; Search Grounding locked OFF.
                    </p>
                    {p.privacy_warning && (
                      <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 text-[11px] text-[#754B39] space-y-1">
                        <div className="flex items-center gap-1 font-semibold">
                          <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                          <span>Free-Tier Data Privacy Warning</span>
                        </div>
                        <p>{p.privacy_warning}</p>
                      </div>
                    )}
                  </div>
                )}

                {p.action_hint && (
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    <strong>Action:</strong> {p.action_hint}
                  </p>
                )}

                {testRes && (
                  <p
                    className={`rounded px-2 py-1 text-[11px] ${
                      testRes.success
                        ? "bg-[var(--accent-forest)]/15 text-[var(--accent-forest)]"
                        : "bg-[#754B39]/10 text-[#754B39]"
                    }`}
                  >
                    Connection test ({testRes.latency_ms}ms): {testRes.message}
                  </p>
                )}
              </div>

              <button
                type="button"
                disabled={testingId === p.provider_id}
                onClick={() => void handleTest(p.provider_id)}
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-50"
              >
                {testingId === p.provider_id ? "Testing..." : `Test ${p.display_name}`}
              </button>
            </div>
          );
        })}
      </div>

      {/* Router & Cloud Opt-In Preferences */}
      {prefs && (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[var(--accent-forest)]" />
            <h4 className="text-sm font-semibold text-[var(--text-primary)]">
              AI Routing Policy &amp; Guardrail Preferences
            </h4>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Default Routing Policy</span>
              <select
                aria-label="Default Routing Policy"
                disabled={saving}
                value={prefs.default_policy}
                onChange={(e) =>
                  void handleSavePref({ default_policy: e.target.value as ExecutionPolicy })
                }
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5"
              >
                <option value="DETERMINISTIC_ONLY">DETERMINISTIC_ONLY (No LLM)</option>
                <option value="LOCAL_FIRST">LOCAL_FIRST (Deterministic → Ollama)</option>
                <option value="CLOUD_WITH_EXPLICIT_APPROVAL">
                  CLOUD_WITH_EXPLICIT_APPROVAL (Opt-In Gemini Gate)
                </option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Preferred Local Ollama Model</span>
              <input
                type="text"
                aria-label="Preferred Ollama Model"
                disabled={saving}
                defaultValue={prefs.preferred_ollama_model ?? ""}
                placeholder="Unset (set in P6.02)"
                onBlur={(e) => {
                  const val = e.target.value.trim() || null;
                  if (val !== (prefs.preferred_ollama_model ?? null)) {
                    void handleSavePref({ preferred_ollama_model: val });
                  }
                }}
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5"
              />
            </label>

            <label className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Verified Free Gemini Model</span>
              <select
                aria-label="Verified Free Gemini Model"
                disabled={saving}
                value={prefs.preferred_gemini_model}
                onChange={(e) =>
                  void handleSavePref({ preferred_gemini_model: e.target.value })
                }
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5"
              >
                <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite (Free Default)</option>
                <option value="gemini-3.1-flash-lite">gemini-3.1-flash-lite (Free)</option>
                <option value="gemini-2.5-flash-lite">gemini-2.5-flash-lite (Legacy Free)</option>
                <option value="gemini-2.5-flash">gemini-2.5-flash (Legacy Free)</option>
              </select>
            </label>

            <div className="space-y-1">
              <span className="text-[var(--text-secondary)] font-medium">Gemini Cloud Opt-In</span>
              <button
                type="button"
                disabled={saving}
                onClick={() =>
                  void handleSavePref({ allow_cloud_gemini: !prefs.allow_cloud_gemini })
                }
                className={`w-full rounded border px-3 py-1.5 font-medium ${
                  prefs.allow_cloud_gemini
                    ? "border-[#754B39]/50 bg-[#754B39]/15 text-[#754B39]"
                    : "border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/15 text-[var(--accent-forest)]"
                }`}
              >
                {prefs.allow_cloud_gemini
                  ? "Cloud Gemini Opt-In: ON (PII Gated)"
                  : "Cloud Gemini: OFF (Local Safe)"}
              </button>
            </div>
          </div>
        </div>
      )}

      <OllamaBenchmarkPanel onPreferredModelSelected={() => void loadAll()} />
    </div>
  );
}
