import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, TrendingUp } from "lucide-react";
import {
  fetchMarketInsights,
  type MarketInsightsResponse,
  type RequirementClassificationFilter,
} from "../api/insights";
import type { JobGapScope } from "../api/skillGaps";
import { MetricCard } from "../components/MetricCard";
import { ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const GAP_BADGE_MAP: Record<string, { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }> = {
  already_demonstrated: { label: "Demonstrated", tone: "forest" },
  insufficient_proficiency: { label: "Raise Level", tone: "earth" },
  insufficient_evidence: { label: "Needs Evidence", tone: "sage" },
  missing_skill: { label: "Missing Skill", tone: "earth" },
  needs_mapping_review: { label: "Alias Review", tone: "charcoal" },
  needs_requirement_review: { label: "Req Review", tone: "charcoal" },
};

export function MarketInsightsPage() {
  const [jobScope, setJobScope] = useState<JobGapScope>("all");
  const [roleCategory, setRoleCategory] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [clsFilter, setClsFilter] = useState<RequirementClassificationFilter>("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");

  const [data, setData] = useState<MarketInsightsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadInsights = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await fetchMarketInsights({
        job_scope: jobScope,
        role_category: roleCategory || undefined,
        source: sourceFilter || undefined,
        classification_filter: clsFilter,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setData(resp);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Market Insights.");
    } finally {
      setLoading(false);
    }
  }, [jobScope, roleCategory, sourceFilter, clsFilter, dateFrom, dateTo]);

  useEffect(() => {
    void loadInsights();
  }, [loadInsights]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <TrendingUp className="h-5 w-5 text-[#354C3C]" />
            <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
              Market Insights (Tracked JD Demand)
            </h2>
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Understand what skills, technologies, and structured criteria repeat across your tracked opportunities and identify what deserves preparation priority.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Link
            to="/learning"
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
          >
            Open Learning Plans
          </Link>
          <Link
            to="/analytics"
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
          >
            Pipeline Analytics
          </Link>
          <button
            type="button"
            onClick={() => void loadInsights()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {/* Filters */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <div className="flex flex-wrap items-end gap-3 text-xs">
          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">Job Scope</span>
            <select
              aria-label="Insights job scope"
              value={jobScope}
              onChange={(e) => setJobScope(e.target.value as JobGapScope)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
            >
              <option value="all">All Tracked Jobs</option>
              <option value="active">Active Jobs Only</option>
              <option value="shortlisted">Shortlisted / Preparing</option>
              <option value="applied">Applied Roles</option>
              <option value="saved">Saved Active</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">Role Category</span>
            <select
              aria-label="Insights role category"
              value={roleCategory}
              onChange={(e) => setRoleCategory(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
            >
              <option value="">All Roles</option>
              {(data?.available_roles ?? []).map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">Job Source</span>
            <select
              aria-label="Insights job source"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
            >
              <option value="">All Sources</option>
              {(data?.available_sources ?? []).map((src) => (
                <option key={src} value={src}>
                  {src}
                </option>
              ))}
            </select>
          </label>

          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">Requirement Type</span>
            <select
              aria-label="Requirement classification filter"
              value={clsFilter}
              onChange={(e) => setClsFilter(e.target.value as RequirementClassificationFilter)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
            >
              <option value="all">All (Mandatory + Preferred)</option>
              <option value="mandatory">Mandatory Only</option>
              <option value="preferred">Preferred Only</option>
            </select>
          </label>

          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">From Date</span>
            <input
              type="date"
              aria-label="Insights from date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            />
          </label>

          <label className="space-y-1">
            <span className="block font-medium text-[var(--text-secondary)]">To Date</span>
            <input
              type="date"
              aria-label="Insights to date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
            />
          </label>
        </div>
      </section>

      {loading && <LoadingState message="Aggregating tracked job descriptions and skill gaps..." />}
      {error && (
        <ErrorState
          title="Market Insights Unavailable"
          message={error}
          onRetry={() => void loadInsights()}
        />
      )}

      {!loading && !error && data && (
        <>
          {/* Scope Disclaimer & Sample Size Metrics */}
          <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--text-secondary)] space-y-2">
            <div>
              <strong className="text-[var(--text-primary)]">Scope Notice:</strong>{" "}
              {data.scope_disclaimer} (Timezone: <code className="font-mono-tabular">{data.applied_filters.timezone}</code>)
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <MetricCard
                title="Tracked Jobs"
                value={String(data.total_jobs_tracked)}
                subtitle={`${data.filtered_jobs_count} matching active filters`}
              />
              <MetricCard
                title="Analyzed JD Sample"
                value={String(data.analyzed_jobs_count)}
                subtitle="Exact denominator for skill % frequencies"
                badge={<StatusBadge label="Extracted" tone="forest" />}
              />
              <MetricCard
                title="Excluded (Unextracted)"
                value={String(data.excluded_unextracted_jobs_count)}
                subtitle="Kept out of denominators until JD extracted"
                badge={<StatusBadge label={data.excluded_unextracted_jobs_count > 0 ? "Needs Parse" : "Complete"} tone={data.excluded_unextracted_jobs_count > 0 ? "earth" : "sage"} />}
              />
              <MetricCard
                title="Stale Extractions"
                value={String(data.stale_extraction_jobs_count)}
                subtitle="Raw JD modified after latest extraction"
                badge={<StatusBadge label={data.stale_extraction_jobs_count > 0 ? "Refresh JD" : "Current"} tone={data.stale_extraction_jobs_count > 0 ? "earth" : "forest"} />}
              />
            </div>
          </div>

          {!data.has_data ? (
            <section className="rounded-lg border border-dashed border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6 text-center space-y-3">
              <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                Market Insights needs tracked jobs with extracted requirements.
              </h3>
              <p className="mx-auto max-w-2xl text-xs text-[var(--text-secondary)]">
                Once you import job descriptions and extract structured requirements on those roles, this page calculates the most frequently requested technical skills (mandatory vs preferred), role-by-role demand, your verified Skill Matrix gaps, and recorded experience, degree, graduation-batch, and CGPA criteria — all strictly from your saved data.
              </p>
              <div className="pt-1 flex justify-center gap-3">
                <Link
                  to="/jobs"
                  className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0]"
                >
                  Import or Add Jobs
                </Link>
                {data.total_jobs_tracked > 0 && (
                  <Link
                    to="/jobs"
                    className="rounded-md border border-[var(--border-subtle)] px-4 py-2 text-xs font-medium text-[var(--text-primary)]"
                  >
                    Extract Requirements on {data.total_jobs_tracked} Saved Job(s)
                  </Link>
                )}
              </div>
            </section>
          ) : (
            <div className="space-y-6">
              {/* A. Most Requested Skills */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                <div>
                  <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                    A. Most Requested Skills Across Analyzed Jobs ({data.analyzed_jobs_count})
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Deduplicated per job so repeated mentions in one JD count once. Mandatory and preferred requirements stay separated cleanly.
                  </p>
                </div>

                {data.top_skills.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">
                    No technical skill requirements matched the selected filters.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-[var(--border-subtle)] text-[11px] uppercase text-[var(--text-secondary)]">
                          <th className="py-2 pr-3">Canonical Skill</th>
                          <th className="py-2 pr-3">Jobs (%)</th>
                          <th className="py-2 pr-3">Mandatory / Preferred</th>
                          <th className="py-2 pr-3">Aliases Seen</th>
                          <th className="py-2 pr-3">Your Vault Status</th>
                          <th className="py-2">Jobs &amp; Learning Links</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-subtle)]">
                        {data.top_skills.map((sk) => {
                          const gb = GAP_BADGE_MAP[sk.gap_classification] ?? {
                            label: sk.gap_classification,
                            tone: "charcoal" as const,
                          };
                          return (
                            <tr key={sk.canonical_key} className="align-top">
                              <td className="py-2.5 pr-3">
                                <div className="font-semibold text-[var(--text-primary)]">
                                  {sk.display_name}
                                </div>
                                <div className="text-[11px] text-[var(--text-secondary)]">
                                  {sk.category} · <code className="font-mono-tabular">{sk.canonical_key}</code>
                                </div>
                              </td>
                              <td className="py-2.5 pr-3 font-mono-tabular whitespace-nowrap">
                                <strong>{sk.jobs_mentioning}</strong> / {data.analyzed_jobs_count} (
                                {sk.demand_pct ?? 0}%)
                              </td>
                              <td className="py-2.5 pr-3 whitespace-nowrap">
                                <span className="font-semibold text-[#354C3C]">
                                  {sk.mandatory_job_count} mandatory
                                </span>
                                {" · "}
                                <span className="text-[var(--text-secondary)]">
                                  {sk.preferred_job_count} preferred
                                </span>
                                {sk.optional_job_count > 0 && ` · ${sk.optional_job_count} optional`}
                              </td>
                              <td className="py-2.5 pr-3 text-[11px] text-[var(--text-secondary)]">
                                {sk.aliases_found.join(", ")}
                                {sk.alias_review_needed && (
                                  <span className="ml-1 font-medium text-[#754B39]">
                                    (Ambiguous alias — review on /learning)
                                  </span>
                                )}
                              </td>
                              <td className="py-2.5 pr-3 space-y-1">
                                <StatusBadge label={gb.label} tone={gb.tone} />
                                <div className="text-[11px] text-[var(--text-secondary)]">
                                  {sk.candidate_proficiency ?? "None"} · ev: {sk.evidence_status}
                                </div>
                              </td>
                              <td className="py-2.5 space-y-1 text-[11px]">
                                <div className="flex flex-wrap gap-1.5">
                                  {sk.contributing_jobs.slice(0, 4).map((cj) => (
                                    <Link
                                      key={`${sk.canonical_key}-${cj.job_id}`}
                                      to={`/jobs/${cj.job_id}`}
                                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-0.5 text-[#354C3C] hover:underline"
                                    >
                                      {cj.title}
                                    </Link>
                                  ))}
                                </div>
                                {sk.linked_track_id && (
                                  <div>
                                    <Link
                                      to={`/learning?tab=tracks&track=${sk.linked_track_id}`}
                                      className="font-medium text-[#354C3C] hover:underline"
                                    >
                                      Track: {sk.linked_track_title} →
                                    </Link>
                                  </div>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              {/* B. Skill Demand by Role */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                <div>
                  <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                    B. Skill Demand by Role Category
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Grouped by recorded/classified role categories keeping <code className="font-mono-tabular">Unclassified</code> separate. Skills shown are from extracted requirements, never inferred from job titles alone.
                  </p>
                </div>

                <div className="grid gap-4 md:grid-cols-2">
                  {data.role_demands.map((rd) => (
                    <div
                      key={rd.role_category}
                      className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-sm text-[var(--text-primary)]">
                          {rd.role_category}
                        </span>
                        <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                          {rd.analyzed_jobs_count}/{rd.total_jobs_in_role} analyzed (
                          {rd.requirement_coverage_pct ?? 0}% coverage)
                        </span>
                      </div>
                      {rd.top_skills.length === 0 ? (
                        <p className="text-xs text-[var(--text-secondary)]">
                          No extracted skills in this role slice yet.
                        </p>
                      ) : (
                        <ul className="space-y-1 text-xs">
                          {rd.top_skills.slice(0, 6).map((rs) => (
                            <li key={rs.canonical_key} className="flex justify-between gap-2">
                              <span className="text-[var(--text-primary)] font-medium">
                                {rs.display_name}
                              </span>
                              <span className="font-mono-tabular text-[var(--text-secondary)]">
                                {rs.jobs_mentioning} job(s) ({rs.demand_pct ?? 0}%) · {rs.mandatory_job_count}M /{" "}
                                {rs.preferred_job_count}P
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  ))}
                </div>
              </section>

              {/* C. Recurring Skill Gaps */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                      C. Recurring Skill Gaps Against Your Vault ({data.recurring_gaps.length})
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)]">
                      Requested skills where your profile currently lacks an entry, sufficient L0–L5 proficiency, or verified evidence.
                    </p>
                  </div>
                  <Link
                    to="/learning"
                    className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
                  >
                    Manage Learning Tracks →
                  </Link>
                </div>

                {data.recurring_gaps.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">
                    All extracted skills in this filter match verified Career Vault entries at expected proficiency.
                  </p>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                    {data.recurring_gaps.map((g) => {
                      const gb = GAP_BADGE_MAP[g.gap_classification] ?? {
                        label: g.gap_classification,
                        tone: "charcoal" as const,
                      };
                      return (
                        <div
                          key={g.canonical_key}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <strong className="text-[var(--text-primary)]">{g.display_name}</strong>
                            <StatusBadge label={gb.label} tone={gb.tone} />
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            {g.jobs_mentioning} job(s) · {g.mandatory_job_count} mandatory /{" "}
                            {g.preferred_job_count} preferred · Current:{" "}
                            <span className="font-mono-tabular">
                              {g.candidate_proficiency ?? "Missing"} ({g.evidence_status})
                            </span>
                          </div>
                          <div className="pt-0.5">
                            {g.linked_track_id ? (
                              <Link
                                to={`/learning?tab=tracks&track=${g.linked_track_id}`}
                                className="font-medium text-[#354C3C] hover:underline"
                              >
                                Continue Track: {g.linked_track_title} →
                              </Link>
                            ) : (
                              <Link
                                to="/learning"
                                className="font-medium text-[#354C3C] hover:underline"
                              >
                                Aggregate &amp; Create Track on Learning Plans →
                              </Link>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              {/* D. Structured Requirement Patterns */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                <div>
                  <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                    D. Non-Technical &amp; Eligibility Requirement Patterns
                  </h3>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Recorded experience, education, graduation batch, CGPA/backlog, certification, and condition requirements grouped strictly by subcategory without guessing missing criteria.
                  </p>
                </div>

                {data.requirement_patterns.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">
                    No structured non-technical requirements extracted yet in this slice.
                  </p>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-3">
                    {data.requirement_patterns.map((pg) => (
                      <div
                        key={pg.subcategory}
                        className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--text-primary)]">{pg.label}</span>
                          <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                            {pg.jobs_mentioning} job(s)
                          </span>
                        </div>
                        <ul className="space-y-1 text-[11px]">
                          {pg.values.map((v) => (
                            <li key={v.value_label} className="flex justify-between gap-2">
                              <span className="text-[var(--text-primary)]">{v.value_label}</span>
                              <span className="font-mono-tabular text-[var(--text-secondary)]">
                                {v.jobs_count} job(s)
                              </span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              {data.excluded_jobs.length > 0 && (
                <section className="rounded-lg border border-[#754B39]/40 bg-[var(--bg-surface)] p-4 text-xs space-y-2">
                  <div className="font-semibold text-[#754B39]">
                    Jobs Excluded or Flagged for Stale Extraction ({data.excluded_jobs.length})
                  </div>
                  <ul className="space-y-1">
                    {data.excluded_jobs.map((ex) => (
                      <li key={`${ex.job_id}-${ex.jd_stale}`} className="flex flex-wrap justify-between gap-2">
                        <span>
                          <Link to={`/jobs/${ex.job_id}`} className="font-semibold text-[#354C3C] hover:underline">
                            {ex.title} ({ex.company_name})
                          </Link>
                          {" — "}
                          <span className="text-[var(--text-secondary)]">{ex.reason}</span>
                        </span>
                        <StatusBadge label={ex.jd_stale ? "Stale JD" : "No Extraction"} tone="earth" />
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
