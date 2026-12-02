import { useCallback, useEffect, useState } from "react";
import { FileCheck2, Play, RefreshCw, ShieldAlert } from "lucide-react";
import {
  fetchLatexCompilerRuns,
  fetchLatexCompilerStatus,
  runBaselineOriginalCompile,
  runLatexSmokeCompile,
  type BaselineResumeCompare,
  type LatexCompilerRun,
  type LatexCompilerStatus,
} from "../api/latex";
import { StatusBadge } from "./StatusBadge";

export function LatexCompilerStatusPanel() {
  const [status, setStatus] = useState<LatexCompilerStatus | null>(null);
  const [runs, setRuns] = useState<LatexCompilerRun[]>([]);
  const [baseline, setBaseline] = useState<BaselineResumeCompare | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [st, rList] = await Promise.all([
        fetchLatexCompilerStatus(),
        fetchLatexCompilerRuns(5),
      ]);
      setStatus(st);
      setRuns(rList);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load portable LaTeX compiler diagnostics.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSmokeTest() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const run = await runLatexSmokeCompile();
      setNotice(
        run.status === "succeeded"
          ? `Minimal smoke compile passed (${run.duration_ms}ms, ${run.page_count} page).`
          : `Smoke compile status '${run.status}': ${run.error_summary ?? "check logs"}.`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Smoke compile failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleBaselineCompile() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runBaselineOriginalCompile();
      setBaseline(res);
      setNotice(
        res.compiler_run.status === "succeeded"
          ? `Original template compiled cleanly (${res.compiled_pdf_page_count} page(s); original immutable).`
          : res.notes ?? `Baseline check status: ${res.compiler_run.status}`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Baseline resume check failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileCheck2 className="h-4 w-4 text-[var(--accent-forest)]" />
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Portable LaTeX Compiler (E: Isolated · P7.01)
            </h3>
            <p className="text-[11px] text-[var(--text-secondary)]">
              Untrusted sandbox compile (`--untrusted`) · Zero shell escape · Zero C: cache pollution
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={loading || busy}
            onClick={() => void loadAll()}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Check Compiler
          </button>
          <button
            type="button"
            disabled={loading || busy || !status?.executable_found}
            onClick={() => void handleSmokeTest()}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-45"
          >
            <Play className="h-3.5 w-3.5" />
            Smoke Compile
          </button>
          <button
            type="button"
            disabled={loading || busy}
            onClick={() => void handleBaselineCompile()}
            className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 font-medium text-white hover:opacity-90 disabled:opacity-50"
          >
            Test Original Resume
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 text-[#754B39]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-2 text-[var(--accent-forest)]">
          {notice}
        </div>
      )}

      {status && (
        <>
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold">Compiler</span>
                <StatusBadge
                  label={status.executable_found ? status.compiler_kind : "Missing"}
                  tone={status.executable_found ? "forest" : "earth"}
                />
              </div>
              <p className="font-mono text-[11px]">{status.version ?? "Unavailable"}</p>
              <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                {status.executable_path ?? "Not installed"}
              </p>
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold">Bundle Cache (E:)</span>
                <StatusBadge
                  label={status.bundle_cached ? "Cached" : "Cache Empty"}
                  tone={status.bundle_cached ? "forest" : "sage"}
                />
              </div>
              <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                {status.tectonic_cache_dir}
              </p>
              <p className="text-[11px]">C: clean: {status.c_drive_clean ? "Yes" : "No"}</p>
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold">Poppler Preview</span>
                <StatusBadge
                  label={status.poppler_available ? "Available" : "Missing"}
                  tone={status.poppler_available ? "forest" : "charcoal"}
                />
              </div>
              <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                {status.poppler_pdftoppm_path ?? "Not found"}
              </p>
            </div>

            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
              <span className="font-semibold block">Temp &amp; Logs</span>
              <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                Tmp: {status.latex_temp_dir}
              </p>
              <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate">
                Logs: {status.logs_dir}
              </p>
            </div>
          </div>

          {status.manual_prerequisite_notice && (
            <div className="flex items-start gap-2 rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2.5 text-[#754B39]">
              <ShieldAlert className="h-4 w-4 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold">Manual Setup / Cache Warm-Up Required</p>
                <p className="text-[11px]">{status.manual_prerequisite_notice}</p>
              </div>
            </div>
          )}
        </>
      )}

      {baseline && baseline.original_resume_found && (
        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[11px] space-y-1">
          <p className="font-semibold text-[var(--text-primary)]">
            Original Resume Baseline Check ({baseline.compiler_run.status})
          </p>
          <p>
            Source immutable: {baseline.original_source_unmodified ? "Verified" : "Changed"} · Pages:{" "}
            {baseline.compiled_pdf_page_count ?? "N/A"} (orig PDF:{" "}
            {baseline.original_pdf_page_count ?? "N/A"}) · Overlap:{" "}
            {baseline.text_overlap_ratio !== null
              ? `${Math.round(baseline.text_overlap_ratio * 100)}%`
              : "N/A"}
          </p>
        </div>
      )}

      {runs.length > 0 && (
        <div className="border-t border-[var(--border-subtle)] pt-2 space-y-1">
          <p className="font-semibold text-[var(--text-primary)]">Recent Compiler Runs</p>
          {runs.slice(0, 3).map((r) => (
            <div
              key={r.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--bg-canvas)] px-2 py-1 text-[11px]"
            >
              <span>
                #{r.id} · {r.run_kind} ({r.compiler_kind})
              </span>
              <div className="flex items-center gap-2">
                {r.page_count !== null && <span>{r.page_count} pg</span>}
                <StatusBadge
                  label={r.status}
                  tone={r.status === "succeeded" ? "forest" : r.status === "bundle_unavailable" || r.status === "awaiting_original_resume" ? "sage" : "earth"}
                />
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
