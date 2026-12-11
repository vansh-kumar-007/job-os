import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import {
  fetchCareerAnalyticsDashboard,
  updateJobRoleCategory,
  type AnalyticsFilterParams,
  type CareerAnalyticsDashboardResponse,
  type PeriodPresetChoice,
  type RateRatioOut,
  type RoleCategoryChoice,
} from "../api/careerAnalytics";
import { MetricCard } from "../components/MetricCard";
import { ReadinessIndicatorsPanel } from "../components/ReadinessIndicatorsPanel";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const PERIOD_PRESETS: Array<{ id: PeriodPresetChoice; label: string }> = [
  { id: "30d", label: "Last 30 days" },
  { id: "90d", label: "Last 90 days" },
  { id: "6m", label: "Last 6 months" },
  { id: "12m", label: "Last 12 months" },
  { id: "all", label: "All time" },
  { id: "custom", label: "Custom" },
];

const ROLE_CATEGORIES: RoleCategoryChoice[] = [
  "Software Engineering",
  "Backend Development",
  "Python Development",
  "AI/ML",
  "Data/Analytics",
  "Full-Stack / Web",
  "Other",
  "Unclassified",
];

function formatRate(rate: RateRatioOut): string {
  if (rate.denominator <= 0 || rate.rate_pct === null) {
    return `Unavailable (${rate.numerator}/${rate.denominator})`;
  }
  return `${rate.rate_pct}% (${rate.numerator}/${rate.denominator})`;
}

export function AnalyticsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const activeTab = searchParams.get("tab") === "readiness" ? "readiness" : "analytics";
  const [preset, setPreset] = useState<PeriodPresetChoice>("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [companyId, setCompanyId] = useState<string>("");
  const [roleCategory, setRoleCategory] = useState<string>("");
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [resumeVersionId, setResumeVersionId] = useState<string>("");

  const [data, setData] = useState<CareerAnalyticsDashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [savingRoleId, setSavingRoleId] = useState<number | null>(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params: AnalyticsFilterParams = { period_preset: preset };
      if (preset === "custom") {
        if (dateFrom) params.date_from = dateFrom;
        if (dateTo) params.date_to = dateTo;
      }
      if (companyId) params.company_id = Number(companyId);
      if (roleCategory) params.role_category = roleCategory as RoleCategoryChoice;
      if (sourceFilter) params.source = sourceFilter;
      if (statusFilter) params.application_status = statusFilter;
      if (resumeVersionId) params.resume_version_id = Number(resumeVersionId);
      const res = await fetchCareerAnalyticsDashboard(params);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load career analytics.");
    } finally {
      setLoading(false);
    }
  }, [
    preset,
    dateFrom,
    dateTo,
    companyId,
    roleCategory,
    sourceFilter,
    statusFilter,
    resumeVersionId,
  ]);

  useEffect(() => {
    if (preset === "custom" && !dateFrom && !dateTo) {
      return;
    }
    void loadDashboard();
  }, [loadDashboard, preset, dateFrom, dateTo]);

  async function handleRoleReclassify(jobId: number, nextCat: RoleCategoryChoice) {
    setSavingRoleId(jobId);
    setNotice(null);
    setError(null);
    try {
      const updated = await updateJobRoleCategory(
        jobId,
        nextCat,
        "Manual role classification from P12.01 Analytics.",
      );
      setNotice(
        `Updated role category for "${updated.title}" to ${updated.role_category} (original title preserved).`,
      );
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role classification.");
    } finally {
      setSavingRoleId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
            Career &amp; Pipeline Analytics
          </h2>
          <p className="text-sm text-[var(--text-secondary)]">
            Explainable SQLite conversion metrics, role &amp; source attribution, resume-version associations, and recorded response times.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            label={data ? `TZ: ${data.filters.timezone}` : "Deterministic Metrics"}
            tone="forest"
          />
          <button
            type="button"
            onClick={() => void loadDashboard()}
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-[var(--border-subtle)] pb-2">
        <button
          type="button"
          onClick={() => setSearchParams({ tab: "analytics" })}
          className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
            activeTab === "analytics"
              ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
              : "border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          Pipeline &amp; Conversion Analytics (P12.01)
        </button>
        <button
          type="button"
          onClick={() => setSearchParams({ tab: "readiness" })}
          className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
            activeTab === "readiness"
              ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
              : "border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          Readiness, Competitiveness &amp; Pipeline Health (P12.02)
        </button>
      </div>

      {activeTab === "readiness" ? (
        <ReadinessIndicatorsPanel />
      ) : (
        <>
      {/* Filters & Boundaries */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          {PERIOD_PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => setPreset(p.id)}
              className={`rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                preset === p.id
                  ? "border-[var(--accent-forest)] bg-[var(--accent-forest)] text-[#E9E2D0]"
                  : "border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        {preset === "custom" && (
          <div className="flex flex-wrap items-end gap-3">
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                From Date
              </label>
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="mt-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
                To Date
              </label>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="mt-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
              />
            </div>
            <button
              type="button"
              onClick={() => void loadDashboard()}
              className="rounded-md bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
            >
              Apply Range
            </button>
          </div>
        )}

        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          <select
            aria-label="Filter by Company"
            value={companyId}
            onChange={(e) => setCompanyId(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="">All Companies</option>
            {data?.filter_options.companies?.map((c) => (
              <option key={c.id} value={String(c.id)}>
                {c.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Role Category"
            value={roleCategory}
            onChange={(e) => setRoleCategory(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="">All Role Categories</option>
            {ROLE_CATEGORIES.map((rc) => (
              <option key={rc} value={rc}>
                {rc}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Source"
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="">All Sources</option>
            {data?.filter_options.sources?.map((s) => (
              <option key={String(s.id)} value={String(s.id)}>
                {s.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Application Status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="">All Application Statuses</option>
            {data?.filter_options.statuses?.map((st) => (
              <option key={String(st.id)} value={String(st.id)}>
                {st.label}
              </option>
            ))}
          </select>
          <select
            aria-label="Filter by Resume Version"
            value={resumeVersionId}
            onChange={(e) => setResumeVersionId(e.target.value)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
          >
            <option value="">All Resume Versions</option>
            {data?.filter_options.resume_versions?.map((rv) => (
              <option key={rv.id} value={String(rv.id)}>
                {rv.label}
              </option>
            ))}
          </select>
        </div>

        {data && (
          <p className="text-[11px] text-[var(--text-secondary)]">
            Boundary: <span className="font-medium text-[var(--text-primary)]">{data.filters.boundary_note}</span>
          </p>
        )}
      </section>

      {notice && (
        <div
          role="status"
          className="rounded-md border border-[#354C3C]/35 bg-[#354C3C]/12 px-3 py-2 text-xs font-medium text-[var(--text-primary)]"
        >
          {notice}
        </div>
      )}

      {error && (
        <ErrorState
          title="Career Analytics Error"
          message={error}
          onRetry={() => void loadDashboard()}
        />
      )}

      {loading && !data ? (
        <LoadingState message="Calculating deterministic career analytics from SQLite..." />
      ) : data ? (
        <>
          {/* Summary KPI Grid */}
          <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <MetricCard
              title="Jobs Discovered / Shortlisted"
              value={`${data.summary.jobs_discovered} / ${data.summary.jobs_shortlisted}`}
              subtitle="Distinct jobs imported vs shortlisted"
            />
            <MetricCard
              title="Submitted vs Started"
              value={`${data.summary.applications_confirmed_submitted} conf / ${data.summary.applications_started} started`}
              subtitle={`Total submitted state: ${data.summary.applications_submitted} · Uncertain: ${data.summary.applications_uncertain_submission}`}
            />
            <MetricCard
              title="Responses / Interviews"
              value={`${data.summary.applications_with_responses} / ${data.summary.interviews}`}
              subtitle={`Offers: ${data.summary.offers} · Accepted: ${data.summary.offers_accepted}`}
            />
            <MetricCard
              title="Pending & Follow-Ups"
              value={`${data.summary.pending_applications} pending`}
              subtitle={`Follow-ups: ${data.summary.upcoming_followups} upcoming · ${data.summary.overdue_followups} overdue · Rej: ${data.summary.rejections}`}
            />
          </section>

          {/* 1.2 Explainable Conversion Funnel */}
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Explainable Conversion Funnel
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Exact numerator / denominator conversion rates from immutable event history. Zero denominators remain explicitly unavailable.
                </p>
              </div>
              <StatusBadge label="No Double Counting" tone="forest" />
            </div>

            {data.summary.jobs_discovered === 0 && data.summary.applications_started === 0 ? (
              <EmptyState
                title="No Recorded Career Activity Yet"
                description="Import jobs and track applications to measure verified conversion rates without synthetic numbers."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3">Transition</th>
                      <th className="py-2 pr-3">Entity</th>
                      <th className="py-2 pr-3">Rate (Numerator / Denominator)</th>
                      <th className="py-2 pr-3">Counting Method &amp; Coverage</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]/60">
                    {data.funnel_transitions.map((tr) => (
                      <tr key={tr.key}>
                        <td className="py-2.5 pr-3 font-medium text-[var(--text-primary)]">
                          {tr.label}
                        </td>
                        <td className="py-2.5 pr-3 uppercase text-[11px] text-[var(--text-secondary)]">
                          {tr.entity}
                        </td>
                        <td className="py-2.5 pr-3 font-mono-tabular">
                          {tr.rate_pct !== null ? (
                            <span className="font-semibold text-[var(--accent-forest)]">
                              {tr.rate_pct}% ({tr.numerator}/{tr.denominator})
                            </span>
                          ) : (
                            <span className="text-[var(--text-secondary)]">
                              Unavailable ({tr.numerator}/{tr.denominator})
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 pr-3 text-[var(--text-secondary)]">
                          <div>{tr.cohort_method}</div>
                          <div className="text-[11px]">{tr.data_coverage_note}</div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 1.3 Role Categories & Manual Override */}
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
            <div>
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                Role &amp; Job-Category Analytics
              </h3>
              <p className="text-xs text-[var(--text-secondary)]">
                Ambiguous titles stay explicitly Unclassified until you override their category below (original titles are never mutated).
              </p>
            </div>
            {data.role_categories.length === 0 ? (
              <EmptyState
                title="No Role Data in Selection"
                description="No jobs match the selected role or date filters."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3">Category</th>
                      <th className="py-2 pr-3">Jobs</th>
                      <th className="py-2 pr-3">Submitted</th>
                      <th className="py-2 pr-3">Response Rate</th>
                      <th className="py-2 pr-3">Interview Rate</th>
                      <th className="py-2 pr-3">Offer Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]/60">
                    {data.role_categories.map((rc) => (
                      <tr key={rc.role_category}>
                        <td className="py-2 pr-3 font-medium">{rc.role_category}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{rc.jobs_count}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{rc.confirmed_submitted_count}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(rc.response_rate)}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(rc.interview_rate)}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(rc.offer_rate)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {data.job_classifications.length > 0 && (
              <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2">
                <h4 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-secondary)]">
                  Job Role Classification Review
                </h4>
                <div className="space-y-1.5 max-h-64 overflow-y-auto">
                  {data.job_classifications.map((jc) => (
                    <div
                      key={jc.job_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
                    >
                      <div>
                        <span className="font-medium text-[var(--text-primary)]">{jc.title}</span>{" "}
                        <span className="text-[var(--text-secondary)]">· {jc.company_name}</span>
                        <span className="ml-2 text-[10px] uppercase text-[var(--text-secondary)]">
                          ({jc.classification_source === "user_override" ? "User Override" : "Auto"})
                        </span>
                      </div>
                      <select
                        aria-label={`Category for ${jc.title}`}
                        disabled={savingRoleId === jc.job_id}
                        value={jc.role_category}
                        onChange={(e) =>
                          void handleRoleReclassify(jc.job_id, e.target.value as RoleCategoryChoice)
                        }
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                      >
                        {ROLE_CATEGORIES.map((opt) => (
                          <option key={opt} value={opt}>
                            {opt}
                          </option>
                        ))}
                      </select>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* 1.4 Job Source Analytics */}
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <div>
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                Job Discovery Source vs ATS Platform
              </h3>
              <p className="text-xs text-[var(--text-secondary)]">
                Tracks feed/import discovery source independently from hosted ATS platform; unrecorded origins stay under Unknown/Unrecorded.
              </p>
            </div>
            {data.sources.length === 0 ? (
              <EmptyState
                title="No Job Sources Recorded"
                description="Imported jobs will automatically attribute discovery sources here."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3">Discovery Source</th>
                      <th className="py-2 pr-3">ATS Platform</th>
                      <th className="py-2 pr-3">Discovered</th>
                      <th className="py-2 pr-3">Shortlisted</th>
                      <th className="py-2 pr-3">Submitted</th>
                      <th className="py-2 pr-3">Response Rate</th>
                      <th className="py-2 pr-3">Interview Rate</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]/60">
                    {data.sources.map((src) => (
                      <tr key={src.source_key}>
                        <td className="py-2 pr-3 font-medium">{src.discovery_source}</td>
                        <td className="py-2 pr-3">{src.ats_platform}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{src.jobs_discovered}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{src.jobs_shortlisted}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{src.confirmed_submitted}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(src.response_rate)}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(src.interview_rate)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 1.5 Resume-Version Analytics */}
          <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Resume-Version Associations
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  {data.resume_versions.observational_disclaimer}
                </p>
              </div>
              <div className="text-xs font-mono-tabular text-[var(--text-secondary)]">
                Created: {data.resume_versions.versions_created_count} · Approved:{" "}
                {data.resume_versions.versions_approved_count} · Released:{" "}
                {data.resume_versions.versions_released_count} · Linked Submitted:{" "}
                {data.resume_versions.associated_submitted_apps_count} · Unlinked:{" "}
                {data.resume_versions.unlinked_submitted_apps_count}
              </div>
            </div>
            {data.resume_versions.items.length === 0 ? (
              <EmptyState
                title="No Tailored Resume Versions Associated Yet"
                description="Generate and approve P7.05 tailored resumes and link them to applications to compare observed response associations."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3">Version</th>
                      <th className="py-2 pr-3">Lifecycle</th>
                      <th className="py-2 pr-3">Apps / Submitted</th>
                      <th className="py-2 pr-3">Response Rate</th>
                      <th className="py-2 pr-3">Interview Rate</th>
                      <th className="py-2 pr-3">Note</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]/60">
                    {data.resume_versions.items.map((rv) => (
                      <tr key={rv.version_ref_key}>
                        <td className="py-2 pr-3 font-medium">{rv.version_label}</td>
                        <td className="py-2 pr-3 uppercase text-[11px]">{rv.version_status}</td>
                        <td className="py-2 pr-3 font-mono-tabular">
                          {rv.applications_associated} / {rv.submitted_count}
                        </td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(rv.response_rate)}</td>
                        <td className="py-2 pr-3 font-mono-tabular">{formatRate(rv.interview_rate)}</td>
                        <td className="py-2 pr-3 text-[var(--text-secondary)]">{rv.association_note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {/* 1.6 Response-Time Analytics & Data Quality */}
          <div className="grid gap-4 lg:grid-cols-2">
            <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Recorded Response-Time Distribution
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  {data.response_times.recorded_response_disclaimer}
                </p>
              </div>
              <div className="space-y-2.5">
                {data.response_times.metrics.map((m) => (
                  <div
                    key={m.metric_key}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--text-primary)]">{m.label}</span>
                      <span className="font-mono-tabular text-[var(--text-secondary)]">
                        n={m.observation_count} · missing={m.missing_data_count}
                      </span>
                    </div>
                    {m.observation_count > 0 ? (
                      <div className="font-mono-tabular text-[var(--accent-forest)]">
                        Median: {m.median_days}d · Mean: {m.mean_days}d · Min: {m.min_days}d · Max: {m.max_days}d
                      </div>
                    ) : (
                      <div className="text-[var(--text-secondary)]">
                        No qualifying timestamp observations recorded ({m.unanswered_count} unanswered kept separate).
                      </div>
                    )}
                    <p className="text-[11px] text-[var(--text-secondary)]">{m.methodology_note}</p>
                  </div>
                ))}
              </div>
            </section>

            <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
              <div>
                <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                  Data Quality &amp; Coverage
                </h3>
                <p className="text-xs text-[var(--text-secondary)]">
                  Explains missing sources, unlinked resume references, uncertain submissions, and unrecorded interaction dates.
                </p>
              </div>
              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
                  <div className="text-[var(--text-secondary)]">Known vs Unknown Sources</div>
                  <div className="font-mono-tabular font-semibold">
                    {data.data_quality.jobs_with_recorded_source} / {data.data_quality.total_jobs} known
                  </div>
                </div>
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
                  <div className="text-[var(--text-secondary)]">Linked vs Unlinked Resumes</div>
                  <div className="font-mono-tabular font-semibold">
                    {data.data_quality.submitted_apps_linked_resume} linked · {data.data_quality.submitted_apps_unlinked_resume} unlinked
                  </div>
                </div>
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
                  <div className="text-[var(--text-secondary)]">Unanswered Submitted Apps</div>
                  <div className="font-mono-tabular font-semibold">
                    {data.data_quality.submitted_apps_unanswered}
                  </div>
                </div>
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5">
                  <div className="text-[var(--text-secondary)]">Uncertain Submissions</div>
                  <div className="font-mono-tabular font-semibold">
                    {data.data_quality.uncertain_submission_applications}
                  </div>
                </div>
              </div>
              <ul className="list-disc pl-4 space-y-1 text-xs text-[var(--text-secondary)]">
                {data.data_quality.warnings.length > 0 ? (
                  data.data_quality.warnings.map((w, idx) => <li key={idx}>{w}</li>)
                ) : (
                  <li>All tracked records in selection have complete attribution and timestamps.</li>
                )}
              </ul>
            </section>
          </div>
        </>
      ) : null}
        </>
      )}
    </div>
  );
}
