import { useNavigate } from "react-router-dom";
import type { HealthResponse } from "../api/system";
import { MetricCard } from "../components/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

interface OverviewPageProps {
  health: HealthResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

export function OverviewPage({
  health,
  loading,
  error,
  onRefresh,
}: OverviewPageProps) {
  const navigate = useNavigate();

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[var(--text-primary)]">
            System Command Overview
          </h2>
          <p className="text-sm text-[var(--text-secondary)]">
            Live local diagnostics from FastAPI, SQLite WAL, and the external{" "}
            <code className="font-mono-tabular">JOBOS_DATA_DIR</code> workspace.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] transition hover:bg-[var(--accent-forest-hover)]"
        >
          Refresh Diagnostics
        </button>
      </div>

      {loading && <LoadingState message="Checking backend, SQLite database, and disk headroom..." />}
      {error && (
        <ErrorState
          title="Backend Diagnostics Unavailable"
          message={error}
          onRetry={onRefresh}
        />
      )}

      {health && !loading && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              title="Backend API"
              value={health.status.toUpperCase()}
              subtitle={`v${health.version} · Python ${health.python_version}`}
              badge={
                <StatusBadge
                  label={health.environment}
                  tone={health.status === "ok" ? "forest" : "earth"}
                />
              }
            />
            <MetricCard
              title="SQLite Engine"
              value={health.database.connected ? "CONNECTED" : "DEGRADED"}
              subtitle={`Journal: ${health.database.journal_mode ?? "unknown"} · Migrations: ${health.database.migrations_applied ?? 0}`}
              badge={
                <StatusBadge
                  label={health.database.foreign_keys_enabled ? "FK ON" : "FK OFF"}
                  tone={health.database.foreign_keys_enabled ? "forest" : "earth"}
                />
              }
            />
            <MetricCard
              title="External Data Vault"
              value={health.data_dir.writable ? "WRITABLE" : "UNAVAILABLE"}
              subtitle={health.data_dir.path}
              badge={
                <StatusBadge
                  label={health.data_dir.exists ? "Mounted" : "Missing"}
                  tone={health.data_dir.writable ? "forest" : "earth"}
                />
              }
            />
            <MetricCard
              title="Storage Guard"
              value={
                health.disk_headroom
                  .map((d) => `${d.drive} ${d.free_gb}GB`)
                  .join(" · ") || "N/A"
              }
              subtitle="Heavy caches configured on E: to protect C:"
              badge={<StatusBadge label="₹0 Local" tone="sage" />}
            />
          </div>

          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Phase 1 Foundation Verification Summary
            </h3>
            <dl className="mt-3 grid gap-3 text-xs sm:grid-cols-2">
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
                <dt className="text-[var(--text-secondary)]">Authoritative SQLite Path</dt>
                <dd className="font-mono-tabular mt-1 break-all text-[var(--text-primary)]">
                  {health.database.db_path}
                </dd>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-3">
                <dt className="text-[var(--text-secondary)]">Last Verified Timestamp (UTC)</dt>
                <dd className="font-mono-tabular mt-1 text-[var(--text-primary)]">
                  {health.timestamp}
                </dd>
              </div>
            </dl>
          </section>
        </>
      )}

      <EmptyState
        title="Career Pipeline Metrics Activate in Phase 2–3"
        description="No dummy application statistics or synthetic charts are shown here. Once Phase 2 (Candidate Profile, Manual Job Import, Eligibility & Fit Scoring, Application Tracker) is built, real SQL-backed pipeline counts will replace this panel."
        actionLabel="Inspect Runtime Settings"
        onAction={() => navigate("/settings")}
      />
    </div>
  );
}
