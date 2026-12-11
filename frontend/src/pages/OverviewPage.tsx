import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ExternalLink, RefreshCw } from "lucide-react";
import {
  fetchAnalyticsActivity,
  fetchAnalyticsFunnel,
  fetchAnalyticsKpis,
  fetchEligibleQueue,
  fetchRecentApplicationActivity,
  type AnalyticsKPIResponse,
  type ApplicationFunnelResponse,
  type EligibleQueueResponse,
  type PeriodDelta,
  type RecentApplicationActivityItem,
  type WeeklyActivityResponse,
} from "../api/analytics";
import {
  completeFollowUp,
  fetchFollowUpQueue,
  type DashboardActionQueueResponse,
} from "../api/followups";
import {
  fetchOnboardingChecklist,
  type DashboardOnboardingChecklistResponse,
} from "../api/insights";
import type { HealthResponse } from "../api/system";
import { MetricCard } from "../components/MetricCard";
import {
  DashboardSkeleton,
  EmptyState,
  ErrorState,
  LoadingState,
  TableSkeleton,
} from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";
import { FunnelChartPanel } from "../components/dashboard/FunnelChartPanel";
import { GettingStartedPanel } from "../components/dashboard/GettingStartedPanel";
import {
  WeeklyActivityChart,
  type ActivitySeriesKey,
} from "../components/dashboard/WeeklyActivityChart";

const QUICK_SHORTCUTS = [
  { label: "Jobs", to: "/jobs" },
  { label: "Applications", to: "/applications" },
  { label: "Resume Vault", to: "/resumes" },
  { label: "Learning", to: "/learning" },
  { label: "Interviews", to: "/interviews" },
  { label: "Networking", to: "/networking" },
  { label: "Market Insights", to: "/insights" },
  { label: "Analytics", to: "/analytics" },
  { label: "Backups", to: "/backups" },
];

interface OverviewPageProps {
  health: HealthResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

type DatePreset = "all" | "7d" | "30d" | "90d";

function computeDateWindow(preset: DatePreset): { date_from?: string; date_to?: string } {
  if (preset === "all") return {};
  const days = preset === "7d" ? 6 : preset === "30d" ? 29 : 89;
  const now = new Date();
  // Shift to UTC+05:30 default cleanly if needed; backend handles exact local date comparison
  const end = now.toISOString().slice(0, 10);
  const startDt = new Date(now.getTime() - days * 86400_000);
  return { date_from: startDt.toISOString().slice(0, 10), date_to: end };
}

function formatDeltaBadge(delta: PeriodDelta | undefined): {
  label: string;
  tone: "forest" | "sage" | "earth" | "charcoal";
} | null {
  if (!delta) return null;
  if (delta.trend === "insufficient_history" || delta.change_pct === null) {
    return { label: "Baseline building", tone: "sage" };
  }
  const sign = delta.change_pct > 0 ? "+" : "";
  const tone = delta.trend === "up" ? "forest" : delta.trend === "down" ? "earth" : "charcoal";
  return { label: `${sign}${delta.change_pct}% vs prior`, tone };
}

export function OverviewPage({
  health,
  loading,
  error,
  onRefresh,
}: OverviewPageProps) {
  const navigate = useNavigate();

  // Lightweight personalization state
  const [datePreset, setDatePreset] = useState<DatePreset>("all");
  const [activityWeeks, setActivityWeeks] = useState<number>(8);
  const [selectedSeries, setSelectedSeries] = useState<ActivitySeriesKey[]>([
    "jobs_discovered",
    "applications_submitted",
    "recruiter_responses",
    "interviews",
    "followups_completed",
  ]);
  const [compactView, setCompactView] = useState(false);

  // Eligible Queue controls
  const [eligFilter, setEligFilter] = useState<"eligible" | "needs_review" | "all_actionable">(
    "eligible",
  );
  const [fitTier, setFitTier] = useState<string>("");
  const [closingSoon, setClosingSoon] = useState<boolean>(false);
  const [queueSortBy, setQueueSortBy] = useState<string>("priority");

  // Independent section state (prevents partial backend failures from wiping healthy sections)
  const [kpis, setKpis] = useState<AnalyticsKPIResponse | null>(null);
  const [kpisLoading, setKpisLoading] = useState(false);
  const [kpisError, setKpisError] = useState<string | null>(null);

  const [funnel, setFunnel] = useState<ApplicationFunnelResponse | null>(null);
  const [funnelLoading, setFunnelLoading] = useState(false);
  const [funnelError, setFunnelError] = useState<string | null>(null);

  const [activity, setActivity] = useState<WeeklyActivityResponse | null>(null);
  const [activityLoading, setActivityLoading] = useState(false);
  const [activityError, setActivityError] = useState<string | null>(null);

  const [eligQueue, setEligQueue] = useState<EligibleQueueResponse | null>(null);
  const [eligLoading, setEligLoading] = useState(false);
  const [eligError, setEligError] = useState<string | null>(null);

  const [followUpQueue, setFollowUpQueue] = useState<DashboardActionQueueResponse | null>(null);
  const [followUpLoading, setFollowUpLoading] = useState(false);
  const [followUpError, setFollowUpError] = useState<string | null>(null);

  const [recentActivity, setRecentActivity] = useState<RecentApplicationActivityItem[]>([]);
  const [recentError, setRecentError] = useState<string | null>(null);

  const [onboarding, setOnboarding] = useState<DashboardOnboardingChecklistResponse | null>(null);
  const [onboardingLoading, setOnboardingLoading] = useState(false);
  const [onboardingError, setOnboardingError] = useState<string | null>(null);

  const [showDiagnostics, setShowDiagnostics] = useState(true);

  const loadKpis = useCallback(async () => {
    setKpisLoading(true);
    setKpisError(null);
    try {
      const win = computeDateWindow(datePreset);
      const data = await fetchAnalyticsKpis(win);
      setKpis(data);
    } catch (err) {
      setKpisError(err instanceof Error ? err.message : "Failed to load KPIs.");
    } finally {
      setKpisLoading(false);
    }
  }, [datePreset]);

  const loadFunnel = useCallback(async () => {
    setFunnelLoading(true);
    setFunnelError(null);
    try {
      const win = computeDateWindow(datePreset);
      const data = await fetchAnalyticsFunnel(win);
      setFunnel(data);
    } catch (err) {
      setFunnelError(err instanceof Error ? err.message : "Failed to load funnel.");
    } finally {
      setFunnelLoading(false);
    }
  }, [datePreset]);

  const loadActivity = useCallback(async () => {
    setActivityLoading(true);
    setActivityError(null);
    try {
      const data = await fetchAnalyticsActivity({ weeks: activityWeeks });
      setActivity(data);
    } catch (err) {
      setActivityError(err instanceof Error ? err.message : "Failed to load weekly activity.");
    } finally {
      setActivityLoading(false);
    }
  }, [activityWeeks]);

  const loadEligible = useCallback(async () => {
    setEligLoading(true);
    setEligError(null);
    try {
      const data = await fetchEligibleQueue({
        eligibility_filter: eligFilter,
        fit_tier: fitTier || undefined,
        closing_soon: closingSoon,
        sort_by: queueSortBy,
        limit: 12,
      });
      setEligQueue(data);
    } catch (err) {
      setEligError(err instanceof Error ? err.message : "Failed to load eligible queue.");
    } finally {
      setEligLoading(false);
    }
  }, [eligFilter, fitTier, closingSoon, queueSortBy]);

  const loadFollowUps = useCallback(async () => {
    setFollowUpLoading(true);
    setFollowUpError(null);
    try {
      const data = await fetchFollowUpQueue();
      setFollowUpQueue(data);
    } catch (err) {
      setFollowUpError(err instanceof Error ? err.message : "Failed to load action queue.");
    } finally {
      setFollowUpLoading(false);
    }
  }, []);

  const loadRecent = useCallback(async () => {
    setRecentError(null);
    try {
      const items = await fetchRecentApplicationActivity(8);
      setRecentActivity(items);
    } catch (err) {
      setRecentError(err instanceof Error ? err.message : "Failed to load recent activity.");
    }
  }, []);

  const loadOnboarding = useCallback(async () => {
    setOnboardingLoading(true);
    setOnboardingError(null);
    try {
      const data = await fetchOnboardingChecklist();
      setOnboarding(data);
    } catch (err) {
      setOnboardingError(
        err instanceof Error ? err.message : "Failed to load onboarding checklist.",
      );
    } finally {
      setOnboardingLoading(false);
    }
  }, []);

  const refreshAllSections = useCallback(() => {
    onRefresh();
    void Promise.allSettled([
      loadKpis(),
      loadFunnel(),
      loadActivity(),
      loadEligible(),
      loadFollowUps(),
      loadRecent(),
      loadOnboarding(),
    ]);
  }, [onRefresh, loadKpis, loadFunnel, loadActivity, loadEligible, loadFollowUps, loadRecent, loadOnboarding]);

  useEffect(() => {
    if (health && health.status === "ok") {
      void Promise.allSettled([
        loadKpis(),
        loadFunnel(),
        loadActivity(),
        loadEligible(),
        loadFollowUps(),
        loadRecent(),
        loadOnboarding(),
      ]);
    }
  }, [health, loadKpis, loadFunnel, loadActivity, loadEligible, loadFollowUps, loadRecent, loadOnboarding]);

  const handleToggleSeries = (key: ActivitySeriesKey) => {
    setSelectedSeries((prev) => {
      if (prev.includes(key)) {
        return prev.length === 1 ? prev : prev.filter((item) => item !== key);
      }
      return [...prev, key];
    });
  };

  const handleQuickCompleteFollowUp = async (id: number) => {
    try {
      await completeFollowUp(id);
      await Promise.allSettled([loadFollowUps(), loadKpis(), loadActivity()]);
    } catch (err) {
      setFollowUpError(err instanceof Error ? err.message : "Failed to complete reminder.");
    }
  };

  const pad = compactView ? "p-3.5" : "p-5";
  const lastUpdated =
    kpis?.computed_at ?? followUpQueue?.today_local ?? health?.timestamp ?? null;

  return (
    <div className="space-y-6">
      {/* Command Center Top Bar & Controls */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
            Daily Career Command Center
          </h2>
          <p className="text-xs text-[var(--text-secondary)]">
            Live SQL-backed KPIs, historical event funnel, timezone action queue, and prioritized opportunities.
            {lastUpdated ? (
              <span className="font-mono-tabular ml-1">
                [Updated: {lastUpdated}]
              </span>
            ) : null}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Analytics timeframe"
            value={datePreset}
            onChange={(e) => setDatePreset(e.target.value as DatePreset)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
          >
            <option value="all">All Time + 7d Deltas</option>
            <option value="7d">Last 7 Days</option>
            <option value="30d">Last 30 Days</option>
            <option value="90d">Last 90 Days</option>
          </select>
          <button
            type="button"
            onClick={() => setCompactView((v) => !v)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)]"
          >
            {compactView ? "Compact" : "Comfortable"}
          </button>
          <button
            type="button"
            onClick={refreshAllSections}
            className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] transition hover:bg-[var(--accent-forest-hover)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Data
          </button>
        </div>
      </div>

      {loading && <LoadingState message="Checking backend, SQLite database, and disk headroom..." />}
      {error && (
        <ErrorState
          title="Backend Diagnostics Unavailable"
          message={error}
          kind="backend_offline"
          onRetry={onRefresh}
        />
      )}

      {health && health.status === "ok" && (
        <>
          {/* Quick Command Shortcuts */}
          <nav
            aria-label="Dashboard quick shortcuts"
            className="flex flex-wrap items-center gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs"
          >
            <span className="font-semibold text-[var(--text-secondary)]">Quick Jump:</span>
            {QUICK_SHORTCUTS.map((sc) => (
              <Link
                key={sc.to}
                to={sc.to}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 font-medium text-[#354C3C] hover:bg-[#354C3C] hover:text-[#E9E2D0] transition"
              >
                {sc.label}
              </Link>
            ))}
          </nav>

          {/* Collapsible Data-Driven Getting Started Panel */}
          <GettingStartedPanel
            onboarding={onboarding}
            loading={onboardingLoading}
            error={onboardingError}
            onRetry={() => void loadOnboarding()}
          />

          {/* Section 1: Main 6 KPI Cards */}
          {kpisLoading && !kpis ? (
            <DashboardSkeleton />
          ) : kpisError && !kpis ? (
            <ErrorState
              title="KPI Aggregation Failed"
              message={kpisError}
              onRetry={() => void loadKpis()}
            />
          ) : kpis && kpis.jobs ? (
            <div className="space-y-3">
              {kpis.jobs.total_jobs === 0 && kpis.applications.total_applications === 0 && (
                <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5 text-xs text-[var(--text-secondary)]">
                  <strong className="text-[var(--text-primary)]">No Career Data Recorded Yet:</strong> All pipeline counters show <code className="font-mono-tabular">0</code> strictly from your live SQLite database rather than simulated numbers. Follow the Getting Started checklist above or{" "}
                  <Link to="/jobs" className="font-semibold text-[#354C3C] underline">
                    import your first job
                  </Link>{" "}
                  to populate KPIs.
                </div>
              )}

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
                <MetricCard
                  title="Total Jobs"
                  value={String(kpis.jobs.total_jobs)}
                  tooltip="Jobs discovered or manually imported in JOB OS (live recorded rows only; 0 when empty)."
                  subtitle={`${kpis.jobs.active_jobs} active · ${kpis.jobs.unassessed_jobs} unassessed`}
                  badge={(() => {
                    const d = formatDeltaBadge(kpis.comparisons.jobs_imported);
                    return d ? <StatusBadge label={d.label} tone={d.tone} /> : undefined;
                  })()}
                />
                <MetricCard
                  title="Eligible Jobs"
                  value={String(kpis.jobs.eligible_jobs)}
                  tooltip="Jobs passing your deterministic profile criteria (degree, batch, CGPA, YOE). Missing data stays under review."
                  subtitle={`${kpis.jobs.jobs_awaiting_application} awaiting apply · ${kpis.jobs.needs_review_jobs} review`}
                  badge={<StatusBadge label="Deterministic" tone="forest" />}
                />
                <MetricCard
                  title="Submitted Apps"
                  value={String(kpis.applications.submitted_count)}
                  tooltip="Distinct application attempts that reached Applied or downstream stages; tracked separately from pre-submit drafts."
                  subtitle={`${kpis.applications.total_applications} total attempts · ${kpis.applications.active_applications} active`}
                  badge={(() => {
                    const d = formatDeltaBadge(kpis.comparisons.applications_submitted);
                    return d ? <StatusBadge label={d.label} tone={d.tone} /> : undefined;
                  })()}
                />
                <MetricCard
                  title="Interviews Reached"
                  value={String(kpis.applications.interviews_reached)}
                  tooltip="Cumulative applications that reached any interview stage based on immutable application_events history, alongside recruiter responses."
                  subtitle={`${kpis.applications.interviews_current} in round · ${kpis.applications.recruiter_responses} responses`}
                  badge={(() => {
                    const d = formatDeltaBadge(kpis.comparisons.interviews_scheduled);
                    return d ? <StatusBadge label={d.label} tone={d.tone} /> : undefined;
                  })()}
                />
                <MetricCard
                  title="Offers"
                  value={String(kpis.applications.offers_reached)}
                  tooltip="Cumulative applications that recorded an offer stage in application_events."
                  subtitle={`${kpis.applications.offers_current} active · ${kpis.applications.rejections} rejected`}
                  badge={<StatusBadge label="Cumulative" tone="forest" />}
                />
                <MetricCard
                  title="Follow-Ups Due"
                  value={String(kpis.follow_ups.due_today + kpis.follow_ups.overdue)}
                  tooltip="Open reminders due today or overdue evaluated in your configured timezone (Asia/Kolkata by default)."
                  subtitle={`${kpis.follow_ups.overdue} overdue · ${kpis.follow_ups.upcoming} upcoming`}
                  badge={
                    kpis.follow_ups.overdue > 0 ? (
                      <StatusBadge label="Overdue!" tone="earth" />
                    ) : (
                      <StatusBadge label={kpis.timezone} tone="sage" />
                    )
                  }
                />
              </div>
            </div>
          ) : null}

          {/* Section 2: Application Funnel + Weekly Activity Chart */}
          <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
            <FunnelChartPanel
              funnel={funnel}
              loading={funnelLoading}
              error={funnelError}
              onRetry={() => void loadFunnel()}
            />
            <WeeklyActivityChart
              activity={activity}
              loading={activityLoading}
              error={activityError}
              weeks={activityWeeks}
              selectedSeries={selectedSeries}
              onToggleSeries={handleToggleSeries}
              onWeeksChange={setActivityWeeks}
              onRetry={() => void loadActivity()}
            />
          </div>

          {/* Section 3: Daily Action Queue */}
          <section className={`rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] ${pad} space-y-4`}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Daily Action Queue
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Prioritized tasks derived strictly from due/overdue follow-ups, eligible unapplied roles, and applications needing updates.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link
                  to="/follow-ups"
                  className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                >
                  All Follow-Ups
                </Link>
                <Link
                  to="/applications"
                  className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
                >
                  Application Tracker
                </Link>
              </div>
            </div>

            {followUpError && !followUpQueue ? (
              <ErrorState
                title="Action Queue Unavailable"
                message={followUpError}
                onRetry={() => void loadFollowUps()}
              />
            ) : followUpLoading && !followUpQueue ? (
              <TableSkeleton rows={3} />
            ) : followUpQueue ? (
              (() => {
                const urgentReminders = [
                  ...followUpQueue.overdue,
                  ...followUpQueue.due_today,
                ];
                const awaitingApps = followUpQueue.applications_awaiting_action;
                const awaitingApplyCount = kpis?.jobs.jobs_awaiting_application ?? 0;
                const needsReviewCount = kpis?.jobs.needs_review_jobs ?? 0;

                if (
                  urgentReminders.length === 0 &&
                  awaitingApps.length === 0 &&
                  awaitingApplyCount === 0 &&
                  needsReviewCount === 0
                ) {
                  return (
                    <EmptyState
                      title="All Caught Up — Zero Due Actions"
                      description={`You have zero overdue or due-today follow-ups (${followUpQueue.counts.upcoming} upcoming scheduled). Keep importing or reviewing opportunities when ready.`}
                      actionLabel="Import Job"
                      onAction={() => navigate("/jobs")}
                    />
                  );
                }

                return (
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                    {/* Left: Overdue & Due Follow-Ups */}
                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                        Due &amp; Overdue Follow-Ups ({urgentReminders.length})
                      </h4>
                      {urgentReminders.length === 0 ? (
                        <p className="rounded border border-dashed border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs text-[var(--text-secondary)]">
                          Zero overdue or due-today reminders! Upcoming scheduled: {followUpQueue.counts.upcoming}.
                        </p>
                      ) : (
                        <ul className="space-y-2">
                          {urgentReminders.map((item) => (
                            <li
                              key={item.id}
                              className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                            >
                              <div>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <StatusBadge
                                    label={item.display_bucket === "overdue" ? "Overdue" : "Due Today"}
                                    tone={item.display_bucket === "overdue" ? "earth" : "forest"}
                                  />
                                  <StatusBadge label={item.priority.toUpperCase()} tone="charcoal" />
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
                                onClick={() => void handleQuickCompleteFollowUp(item.id)}
                                className="shrink-0 rounded bg-[#354C3C] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0]"
                              >
                                Done
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>

                    {/* Right: Assessments / Interviews / Review Prompts / Apps Awaiting Action */}
                    <div className="space-y-2">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                        Pipeline &amp; Readiness Actions ({awaitingApps.length})
                      </h4>
                      <ul className="space-y-2">
                        {awaitingApps.slice(0, 5).map((app) => (
                          <li
                            key={app.application_id}
                            className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                          >
                            <div>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <StatusBadge label={app.status_label} tone="sage" />
                                <span className="font-semibold text-[var(--text-primary)]">
                                  {app.job_title_snapshot} — {app.company_name_snapshot}
                                </span>
                              </div>
                              <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                                {app.reason}
                              </p>
                            </div>
                            <Link
                              to="/applications"
                              className="shrink-0 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
                            >
                              Update
                            </Link>
                          </li>
                        ))}
                        {needsReviewCount > 0 && (
                          <li className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs">
                            <span>
                              <strong className="text-[var(--text-primary)]">
                                {needsReviewCount} job(s) require eligibility verification
                              </strong>{" "}
                              <span className="text-[var(--text-secondary)]">
                                — Missing/ambiguous criteria kept out of automatic rejection.
                              </span>
                            </span>
                            <button
                              type="button"
                              onClick={() => setEligFilter("needs_review")}
                              className="shrink-0 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
                            >
                              Inspect
                            </button>
                          </li>
                        )}
                      </ul>
                    </div>
                  </div>
                );
              })()
            ) : null}
          </section>

          {/* Section 4: Eligible Opportunities Queue */}
          <section className={`rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] ${pad} space-y-4`}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Eligible &amp; Actionable Opportunities Queue
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Sorted by documented fit score, eligibility, and deadline urgency — excluding closed/ineligible and actively applied roles.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <select
                  aria-label="Queue eligibility filter"
                  value={eligFilter}
                  onChange={(e) =>
                    setEligFilter(
                      e.target.value as "eligible" | "needs_review" | "all_actionable",
                    )
                  }
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                >
                  <option value="eligible">Eligible Only</option>
                  <option value="needs_review">Needs Review</option>
                  <option value="all_actionable">Eligible + Review</option>
                </select>
                <select
                  aria-label="Queue fit tier filter"
                  value={fitTier}
                  onChange={(e) => setFitTier(e.target.value)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                >
                  <option value="">All Fit Scores</option>
                  <option value="high">High Fit (&gt;=75)</option>
                  <option value="medium">Medium Fit (50–74)</option>
                  <option value="low">Low Fit (&lt;50)</option>
                </select>
                <label className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]">
                  <input
                    type="checkbox"
                    checked={closingSoon}
                    onChange={(e) => setClosingSoon(e.target.checked)}
                  />
                  Closing Soon (&lt;=7d)
                </label>
                <select
                  aria-label="Queue sort by"
                  value={queueSortBy}
                  onChange={(e) => setQueueSortBy(e.target.value)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
                >
                  <option value="priority">Sort: Priority</option>
                  <option value="fit_score">Sort: Fit Score</option>
                  <option value="deadline">Sort: Deadline</option>
                  <option value="imported_at">Sort: Imported Date</option>
                  <option value="company">Sort: Company</option>
                </select>
              </div>
            </div>

            {eligError && !eligQueue ? (
              <ErrorState
                title="Eligible Queue Unavailable"
                message={eligError}
                onRetry={() => void loadEligible()}
                onResetFilters={() => {
                  setEligFilter("eligible");
                  setFitTier("");
                  setClosingSoon(false);
                }}
              />
            ) : eligLoading && !eligQueue ? (
              <TableSkeleton rows={4} />
            ) : eligQueue ? (
              eligQueue.items.length === 0 ? (
                <EmptyState
                  title={
                    kpis && kpis.jobs.total_jobs === 0
                      ? "No Jobs Imported Yet"
                      : kpis && kpis.jobs.unassessed_jobs > 0
                        ? "Jobs Await Eligibility Assessment"
                        : "No Matching Opportunities in This Filter"
                  }
                  description={
                    kpis && kpis.jobs.total_jobs === 0
                      ? "Import your first job posting in Job Discovery to populate eligibility checks and fit scores."
                      : kpis && kpis.jobs.unassessed_jobs > 0
                        ? `You have ${kpis.jobs.unassessed_jobs} imported job(s) not yet evaluated for eligibility. Open any job workbench to run checks, or switch to 'Needs Review'.`
                        : "Try clearing Fit Tier / Closing Soon filters or switching to 'Eligible + Review'."
                  }
                  actionLabel="Open Job Discovery"
                  onAction={() => navigate("/jobs")}
                  secondaryActionLabel={eligFilter !== "all_actionable" ? "Show All Actionable" : undefined}
                  onSecondaryAction={
                    eligFilter !== "all_actionable"
                      ? () => {
                          setEligFilter("all_actionable");
                          setFitTier("");
                          setClosingSoon(false);
                        }
                      : undefined
                  }
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-[var(--border-subtle)] text-[11px] uppercase tracking-wider text-[var(--text-secondary)]">
                        <th className="py-2 pr-3">Role &amp; Company</th>
                        <th className="py-2 pr-3">Location</th>
                        <th className="py-2 pr-3">Eligibility</th>
                        <th className="py-2 pr-3">Fit / Conf.</th>
                        <th className="py-2 pr-3">Deadline</th>
                        <th className="py-2 pr-3">Next Action</th>
                        <th className="py-2 text-right">Links</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {eligQueue.items.map((item) => (
                        <tr key={item.job_id} className="hover:bg-[var(--bg-canvas)]/70">
                          <td className="py-2.5 pr-3">
                            <Link
                              to={`/jobs/${item.job_id}`}
                              className="font-semibold text-[var(--text-primary)] hover:underline"
                            >
                              {item.title}
                            </Link>
                            <p className="text-[11px] text-[var(--text-secondary)]">
                              {item.company_name}
                            </p>
                          </td>
                          <td className="py-2.5 pr-3 text-[var(--text-secondary)]">
                            {item.location ?? item.work_mode}
                          </td>
                          <td className="py-2.5 pr-3">
                            <StatusBadge
                              label={item.eligibility_status.replace("_", " ")}
                              tone={item.eligibility_status === "eligible" ? "forest" : "sage"}
                            />
                          </td>
                          <td className="py-2.5 pr-3 font-mono-tabular">
                            {item.fit_score !== null ? (
                              <>
                                <strong className="text-[var(--text-primary)]">
                                  {item.fit_score.toFixed(1)}
                                </strong>
                                <span className="text-[var(--text-secondary)]">
                                  {" "}
                                  ({item.data_confidence_pct?.toFixed(0) ?? "?"}% conf)
                                </span>
                              </>
                            ) : (
                              <span className="text-[var(--text-secondary)]">Unscored</span>
                            )}
                          </td>
                          <td className="py-2.5 pr-3 font-mono-tabular text-[var(--text-secondary)]">
                            {item.deadline_at
                              ? `${item.deadline_at} (${item.days_until_deadline}d)`
                              : "Unspecified"}
                          </td>
                          <td className="py-2.5 pr-3 text-[var(--text-primary)]">
                            {item.suggested_next_action}
                          </td>
                          <td className="py-2.5 text-right whitespace-nowrap space-x-2">
                            <Link
                              to={`/jobs/${item.job_id}`}
                              className="rounded bg-[#354C3C] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0]"
                            >
                              Open
                            </Link>
                            {item.canonical_url && (
                              <a
                                href={item.canonical_url}
                                target="_blank"
                                rel="noreferrer"
                                aria-label={`External posting for ${item.title}`}
                                className="inline-flex items-center rounded border border-[var(--border-subtle)] p-1 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                              >
                                <ExternalLink className="h-3 w-3" />
                              </a>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )
            ) : null}
          </section>

          {/* Section 5: Recent Application Activity */}
          <section className={`rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] ${pad} space-y-3`}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                Recent Application Activity
              </h3>
              <Link to="/applications" className="text-xs font-medium text-[#354C3C] hover:underline">
                View Full Tracker →
              </Link>
            </div>
            {recentError ? (
              <ErrorState
                title="Recent Activity Unavailable"
                message={recentError}
                onRetry={() => void loadRecent()}
              />
            ) : recentActivity.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)]">
                No application events recorded yet. Once you create or advance an application, transitions appear chronologically here.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                {recentActivity.map((ev) => (
                  <li key={ev.event_id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                    <Link
                      to={`/applications?status=${ev.new_state}&highlight=${ev.application_id}`}
                      className="flex flex-wrap items-center gap-2 hover:underline"
                    >
                      <StatusBadge label={ev.state_label} tone="forest" />
                      <span className="font-semibold text-[var(--text-primary)]">
                        {ev.job_title_snapshot} — {ev.company_name_snapshot}
                      </span>
                      {ev.notes && (
                        <span className="text-[var(--text-secondary)]">· {ev.notes}</span>
                      )}
                    </Link>
                    <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                      {ev.occurred_at.slice(0, 16).replace("T", " ")}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Section 6: Preserved System Diagnostics & Storage Headroom */}
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-[var(--text-primary)]">
                Local Infrastructure &amp; Storage Health
              </h3>
              <button
                type="button"
                onClick={() => setShowDiagnostics((v) => !v)}
                className="text-xs text-[var(--text-secondary)] hover:underline"
              >
                {showDiagnostics ? "Hide Details" : "Show Details"}
              </button>
            </div>
            {showDiagnostics && (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <MetricCard
                  title="Backend Status"
                  value={health.status.toUpperCase()}
                  subtitle={`FastAPI v${health.version} (${health.environment})`}
                  badge={
                    <StatusBadge
                      label={health.database.connected ? "CONNECTED" : "DEGRADED"}
                      tone={health.database.connected ? "forest" : "earth"}
                    />
                  }
                />
                <MetricCard
                  title="SQLite WAL Engine"
                  value={(health.database.journal_mode ?? "unknown").toUpperCase()}
                  subtitle={`FKs: ${health.database.foreign_keys_enabled ? "ON" : "OFF"} · Migrations: ${health.database.migrations_applied ?? 0}`}
                  badge={<StatusBadge label="WAL" tone="sage" />}
                />
                <MetricCard
                  title="External Data Vault"
                  value={health.data_dir.writable ? "WRITABLE" : "LOCKED"}
                  subtitle={health.data_dir.path}
                  badge={
                    <StatusBadge
                      label={health.data_dir.exists ? "READY" : "MISSING"}
                      tone={health.data_dir.writable ? "forest" : "earth"}
                    />
                  }
                />
                <MetricCard
                  title="Drive Headroom"
                  value={
                    health.disk_headroom
                      .map((d) => `${d.drive} ${d.free_gb}GB`)
                      .join(" · ") || "N/A"
                  }
                  subtitle="Heavy caches configured on E: to protect C:"
                  badge={<StatusBadge label="₹0 Local" tone="sage" />}
                />
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
