import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  completeFollowUp,
  fetchFollowUpQueue,
  type DashboardActionQueueResponse,
} from "../api/followups";
import type { HealthResponse } from "../api/system";
import { MetricCard } from "../components/MetricCard";
import { ErrorState, LoadingState } from "../components/StatePanels";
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
  const [queue, setQueue] = useState<DashboardActionQueueResponse | null>(null);
  const [queueError, setQueueError] = useState<string | null>(null);
  const [queueBusy, setQueueBusy] = useState(false);

  const loadQueue = useCallback(async () => {
    setQueueBusy(true);
    setQueueError(null);
    try {
      const data = await fetchFollowUpQueue();
      setQueue(data);
    } catch (err) {
      setQueueError(err instanceof Error ? err.message : "Failed to load action queue.");
    } finally {
      setQueueBusy(false);
    }
  }, []);

  useEffect(() => {
    if (health && health.status === "ok") {
      void loadQueue();
    }
  }, [health, loadQueue]);

  const handleQuickComplete = async (id: number) => {
    try {
      await completeFollowUp(id);
      await loadQueue();
    } catch (err) {
      setQueueError(err instanceof Error ? err.message : "Failed to complete reminder.");
    }
  };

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

      {/* Daily Action Queue & Due Follow-Ups (Phase 2 Core) */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Daily Action Queue &amp; Due Follow-Ups
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">
              Real-time reminders and applications needing action from SQLite
              {queue ? ` (${queue.timezone} · ${queue.today_local})` : ""}.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/follow-ups"
              className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              Manage Follow-Ups
            </Link>
            <button
              type="button"
              onClick={() => navigate("/applications")}
              className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
            >
              Open Applications
            </button>
          </div>
        </div>

        {queueError && (
          <p className="text-xs text-[#754B39]">{queueError}</p>
        )}

        {queueBusy && !queue ? (
          <p className="text-xs text-[var(--text-secondary)]">Loading action queue...</p>
        ) : queue && queue.counts ? (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <p className="text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Overdue
                </p>
                <p className="font-mono-tabular mt-1 text-lg font-semibold text-[#754B39]">
                  {queue.counts.overdue}
                </p>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <p className="text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Due Today
                </p>
                <p className="font-mono-tabular mt-1 text-lg font-semibold text-[#354C3C]">
                  {queue.counts.due_today}
                </p>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <p className="text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Upcoming
                </p>
                <p className="font-mono-tabular mt-1 text-lg font-semibold text-[var(--text-primary)]">
                  {queue.counts.upcoming}
                </p>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
                <p className="text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                  Completed Recently
                </p>
                <p className="font-mono-tabular mt-1 text-lg font-semibold text-[var(--text-primary)]">
                  {queue.counts.completed}
                </p>
              </div>
            </div>

            {queue.overdue.length === 0 &&
            queue.due_today.length === 0 &&
            queue.applications_awaiting_action.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)]">
                Zero overdue or due-today actions right now. Upcoming reminders: {queue.counts.upcoming}.
              </p>
            ) : (
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <div className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Overdue &amp; Due Today ({queue.overdue.length + queue.due_today.length})
                  </h4>
                  <ul className="space-y-2">
                    {[...queue.overdue, ...queue.due_today].map((item) => (
                      <li
                        key={item.id}
                        className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                      >
                        <div>
                          <div className="flex items-center gap-1.5">
                            <StatusBadge
                              label={item.display_bucket === "overdue" ? "Overdue" : "Due Today"}
                              tone={item.display_bucket === "overdue" ? "earth" : "forest"}
                            />
                            <span className="font-semibold text-[var(--text-primary)]">
                              {item.title}
                            </span>
                          </div>
                          <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                            Due {item.effective_due_date}
                            {item.company_name_snapshot ? ` · ${item.company_name_snapshot}` : ""}
                          </p>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleQuickComplete(item.id)}
                          className="rounded bg-[#354C3C] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0]"
                        >
                          Done
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="space-y-2">
                  <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Applications Awaiting Action ({queue.applications_awaiting_action.length})
                  </h4>
                  {queue.applications_awaiting_action.length === 0 ? (
                    <p className="text-xs text-[var(--text-secondary)]">
                      All active applications have up-to-date progress.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {queue.applications_awaiting_action.slice(0, 6).map((app) => (
                        <li
                          key={app.application_id}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-[var(--text-primary)]">
                              {app.job_title_snapshot} — {app.company_name_snapshot}
                            </span>
                            <StatusBadge label={app.status_label} tone="sage" />
                          </div>
                          <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                            {app.reason}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}
