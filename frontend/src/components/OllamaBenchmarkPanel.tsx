import { useCallback, useEffect, useState } from "react";
import { Activity, Cpu, HardDrive, Play, RefreshCw, ShieldAlert } from "lucide-react";
import {
  fetchBenchmarkHardware,
  fetchBenchmarkRecommendations,
  fetchBenchmarkRuns,
  runOllamaBenchmark,
  type BenchmarkRunResponse,
  type HardwareProbeResponse,
  type TaskModelRecommendation,
} from "../api/benchmarks";
import { updateAiPreferences } from "../api/agents";
import { StatusBadge } from "./StatusBadge";

interface OllamaBenchmarkPanelProps {
  onPreferredModelSelected?: () => void;
}

export function OllamaBenchmarkPanel({ onPreferredModelSelected }: OllamaBenchmarkPanelProps) {
  const [hardware, setHardware] = useState<HardwareProbeResponse | null>(null);
  const [runs, setRuns] = useState<BenchmarkRunResponse[]>([]);
  const [recs, setRecs] = useState<TaskModelRecommendation[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [hw, hist, rList] = await Promise.all([
        fetchBenchmarkHardware(),
        fetchBenchmarkRuns(5),
        fetchBenchmarkRecommendations(),
      ]);
      setHardware(hw);
      setRuns(hist);
      setRecs(rList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Ollama hardware diagnostics.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleRunBenchmark() {
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runOllamaBenchmark({ repetitions: 2, warmup_enabled: true });
      setNotice(
        res.status === "succeeded"
          ? `Benchmark run #${res.id} completed cleanly.`
          : `Benchmark run #${res.id} ended cleanly with status '${res.status}': ${res.safe_error_summary ?? "check logs"}.`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark execution failed.");
    } finally {
      setRunning(false);
    }
  }

  async function handleSetPreferred(modelName: string) {
    setError(null);
    try {
      await updateAiPreferences({ preferred_ollama_model: modelName });
      setNotice(`Preferred local Ollama model updated to '${modelName}'.`);
      onPreferredModelSelected?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update preferred Ollama model.");
    }
  }

  const latestRun = runs[0] ?? null;

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-4 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Cpu className="h-4 w-4 text-[var(--accent-forest)]" />
          <div>
            <h4 className="text-sm font-semibold text-[var(--text-primary)]">
              Local Hardware &amp; Ollama Benchmark Harness (RTX 3050 6 GB)
            </h4>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Zero automatic model downloads · Synthetic non-sensitive prompts only · Measured telemetry
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={loading || running}
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Probe Hardware
          </button>
          <button
            type="button"
            disabled={
              loading ||
              running ||
              !hardware?.ollama_service_running ||
              (hardware?.installed_models.length ?? 0) === 0
            }
            onClick={() => void handleRunBenchmark()}
            className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white hover:opacity-90 disabled:opacity-45"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? "Running Benchmarks..." : "Run Local Benchmark"}
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2.5 text-[#754B39]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-2.5 text-[var(--accent-forest)]">
          {notice}
        </div>
      )}

      {hardware && (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[var(--text-primary)]">GPU &amp; VRAM</span>
                <StatusBadge
                  label={hardware.gpu_available ? "GPU Ready" : "No GPU"}
                  tone={hardware.gpu_available ? "forest" : "charcoal"}
                />
              </div>
              <p className="text-[11px] text-[var(--text-secondary)]">
                {hardware.gpu_name ?? "NVIDIA GPU not detected"}
              </p>
              <p className="text-[11px]">
                VRAM Free:{" "}
                <strong>
                  {hardware.vram_free_mb !== null && hardware.vram_total_mb !== null
                    ? `${Math.round(hardware.vram_free_mb)} / ${Math.round(hardware.vram_total_mb)} MiB`
                    : "Unavailable"}
                </strong>
              </p>
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[var(--text-primary)]">RAM &amp; Storage</span>
                <HardDrive className="h-3.5 w-3.5 text-[var(--text-secondary)]" />
              </div>
              <p className="text-[11px]">
                System RAM:{" "}
                <strong>
                  {hardware.ram_available_gb} GB free / {hardware.ram_total_gb} GB total
                </strong>
              </p>
              <p className="text-[11px] text-[var(--text-secondary)]">
                Disk Free:{" "}
                {Object.entries(hardware.disk_free_gb)
                  .slice(0, 4)
                  .map(([k, v]) => `${k} ${v} GB`)
                  .join(" · ") || "Unknown"}
              </p>
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[var(--text-primary)]">Ollama Runtime</span>
                <StatusBadge
                  label={hardware.ollama_service_running ? "Running" : "Unavailable"}
                  tone={hardware.ollama_service_running ? "forest" : "charcoal"}
                />
              </div>
              <p className="text-[11px] font-medium">{hardware.ollama_status_label}</p>
              <p className="text-[11px] text-[var(--text-secondary)] truncate">
                Models dir: {hardware.models_dir ?? "Default"}
              </p>
            </div>
          </div>

          {hardware.prerequisite_notice && (
            <div className="flex items-start gap-2 rounded border border-[#754B39]/40 bg-[#754B39]/10 p-3 text-[#754B39]">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Manual Local AI Prerequisite</p>
                <p className="text-[11px]">{hardware.prerequisite_notice}</p>
              </div>
            </div>
          )}

          {/* Hardware Candidate Models Register (Transparent Licenses + Constraints) */}
          <div className="space-y-1.5">
            <h5 className="font-semibold text-[var(--text-primary)]">
              RTX 3050 6 GB Candidate Models (Reference Guide — Never Auto-Downloaded)
            </h5>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                    <th className="py-1.5 pr-3">Model</th>
                    <th className="py-1.5 pr-3">License</th>
                    <th className="py-1.5 pr-3">Est. Size / VRAM</th>
                    <th className="py-1.5 pr-3">Local State</th>
                    <th className="py-1.5 pr-3">Notes</th>
                  </tr>
                </thead>
                <tbody>
                  {hardware.candidate_recommendations.map((c) => (
                    <tr key={c.model_id} className="border-b border-[var(--border-subtle)]/40">
                      <td className="py-1.5 pr-3 font-mono font-medium">
                        {c.model_id}
                      </td>
                      <td className="py-1.5 pr-3">{c.license_name}</td>
                      <td className="py-1.5 pr-3">
                        {c.approx_download_size_gb} GB / ~{c.estimated_vram_gb} GB VRAM
                      </td>
                      <td className="py-1.5 pr-3">
                        <StatusBadge
                          label={c.benchmarked ? "Benchmarked" : c.installed ? "Installed" : "Not Installed"}
                          tone={c.benchmarked ? "forest" : c.installed ? "sage" : "charcoal"}
                        />
                      </td>
                      <td className="py-1.5 pr-3 text-[11px] text-[var(--text-secondary)]">
                        {c.hardware_suitability}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* Latest Measured Comparison Matrix */}
      {latestRun && latestRun.comparison.length > 0 && (
        <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
              <h5 className="font-semibold text-[var(--text-primary)]">
                Measured Model Comparison (Run #{latestRun.id} · {latestRun.status})
              </h5>
            </div>
            {latestRun.report_rel_path && (
              <span className="font-mono text-[10px] text-[var(--text-secondary)]">
                {latestRun.report_rel_path}
              </span>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <th className="py-1.5 pr-3">Model</th>
                  <th className="py-1.5 pr-3">Passed / Total</th>
                  <th className="py-1.5 pr-3">Median Gen tok/s</th>
                  <th className="py-1.5 pr-3">First Resp ms</th>
                  <th className="py-1.5 pr-3">Peak VRAM</th>
                  <th className="py-1.5 pr-3">JSON Valid %</th>
                  <th className="py-1.5 pr-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {latestRun.comparison.map((row) => (
                  <tr key={row.model_name} className="border-b border-[var(--border-subtle)]/40">
                    <td className="py-1.5 pr-3 font-mono font-medium">{row.model_name}</td>
                    <td className="py-1.5 pr-3">
                      {row.passed_count} / {row.measured_runs_count}
                    </td>
                    <td className="py-1.5 pr-3">
                      {row.median_gen_tok_s !== null ? `${row.median_gen_tok_s} tok/s` : "N/A"}
                    </td>
                    <td className="py-1.5 pr-3">
                      {row.median_first_response_ms !== null ? `${row.median_first_response_ms} ms` : "N/A"}
                    </td>
                    <td className="py-1.5 pr-3">
                      {row.peak_vram_mb !== null ? `${Math.round(row.peak_vram_mb)} MB` : "N/A"}
                    </td>
                    <td className="py-1.5 pr-3">{row.json_validity_pct}%</td>
                    <td className="py-1.5 pr-3">
                      <button
                        type="button"
                        onClick={() => void handleSetPreferred(row.model_name)}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11px] font-medium hover:bg-[var(--bg-elevated)]"
                      >
                        Use as Preferred
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Task-Specific Measured Recommendations */}
      {recs.length > 0 && (
        <div className="space-y-1.5 border-t border-[var(--border-subtle)] pt-3">
          <h5 className="font-semibold text-[var(--text-primary)]">
            Measured Task-to-Model Recommendations
          </h5>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {recs.map((rec) => (
              <div
                key={rec.task_role}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-[11px]">{rec.task_role}</span>
                  <StatusBadge
                    label={rec.recommended_model ?? "Not Benchmarked"}
                    tone={rec.recommended_model ? "forest" : "charcoal"}
                  />
                </div>
                <p className="text-[11px] text-[var(--text-secondary)]">{rec.reason}</p>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
