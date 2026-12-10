import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  Filter,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
  X,
} from "lucide-react";
import { fetchJobs, type JobItem } from "../api/jobs";
import {
  aggregateSkillGaps,
  fetchLatestSkillGapRun,
  reviewSkillAlias,
  type GapClassification,
  type JobGapScope,
  type SkillAliasMapping,
  type SkillGapItem,
  type SkillGapRun,
} from "../api/skillGaps";
import { MetricCard } from "./MetricCard";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

interface SkillGapAnalysisSectionProps {
  onSelectCreateTrack?: (gapItem: SkillGapItem) => void;
}

function tierTone(tier: string): "forest" | "earth" | "charcoal" | "sage" {
  switch (tier) {
    case "critical":
    case "high":
      return "charcoal";
    case "medium":
      return "earth";
    case "low":
      return "sage";
    default:
      return "forest";
  }
}

function classificationTone(cls: GapClassification): "forest" | "earth" | "charcoal" | "sage" {
  switch (cls) {
    case "already_demonstrated":
      return "forest";
    case "missing_skill":
      return "charcoal";
    case "insufficient_proficiency":
    case "insufficient_evidence":
      return "earth";
    case "needs_mapping_review":
    case "needs_requirement_review":
    default:
      return "sage";
  }
}

function classificationLabel(cls: GapClassification): string {
  switch (cls) {
    case "missing_skill":
      return "Missing Skill";
    case "insufficient_proficiency":
      return "Proficiency Gap";
    case "insufficient_evidence":
      return "Insufficient Evidence";
    case "already_demonstrated":
      return "Already Demonstrated";
    case "needs_mapping_review":
      return "Needs Alias Review";
    case "needs_requirement_review":
      return "Needs Req Review";
    default:
      return cls;
  }
}

export function SkillGapAnalysisSection({
  onSelectCreateTrack,
}: SkillGapAnalysisSectionProps) {
  const [run, setRun] = useState<SkillGapRun | null>(null);
  const [jobsList, setJobsList] = useState<JobItem[]>([]);
  const [scope, setScope] = useState<JobGapScope>("active");
  const [customJobIds, setCustomJobIds] = useState<number[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Filters
  const [gapFilter, setGapFilter] = useState<string>("all");
  const [reqTypeFilter, setReqTypeFilter] = useState<string>("all");
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [companyFilter, setCompanyFilter] = useState<string>("all");
  const [searchText, setSearchText] = useState("");
  const [selectedGapId, setSelectedGapId] = useState<number | null>(null);

  // Alias correction draft
  const [editingAlias, setEditingAlias] = useState<SkillAliasMapping | null>(null);
  const [aliasCanonKey, setAliasCanonKey] = useState("");
  const [aliasCanonDisplay, setAliasCanonDisplay] = useState("");
  const [savingAlias, setSavingAlias] = useState(false);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [latestRun, jobs] = await Promise.all([
        fetchLatestSkillGapRun().catch(() => null),
        fetchJobs({ limit: 100 }).catch(() => []),
      ]);
      setRun(latestRun);
      setJobsList(jobs);
      if (latestRun?.job_scope) {
        setScope(latestRun.job_scope);
      }
      if (latestRun && latestRun.items.length > 0) {
        setSelectedGapId((prev) =>
          prev && latestRun.items.some((it) => it.id === prev)
            ? prev
            : latestRun.items[0].id,
        );
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load cross-job skill gap data.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadInitial();
  }, [loadInitial]);

  async function handleRecalculate() {
    setRunning(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await aggregateSkillGaps({
        job_scope: scope,
        selected_job_ids: scope === "custom" ? customJobIds : [],
      });
      setRun(res);
      setSelectedGapId(res.items[0]?.id ?? null);
      setFeedback(
        `Aggregated ${res.summary.total_skills} normalized skill(s) across ${res.eligible_jobs_count} eligible job(s).`,
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Cross-job skill gap aggregation failed.",
      );
    } finally {
      setRunning(false);
    }
  }

  async function handleAliasAction(
    alias: SkillAliasMapping,
    status: "confirmed" | "rejected",
    overrideKey?: string,
    overrideDisplay?: string,
  ) {
    setSavingAlias(true);
    setError(null);
    try {
      await reviewSkillAlias({
        raw_phrase: alias.raw_phrase,
        review_status: status,
        canonical_key: (overrideKey ?? alias.canonical_key).trim(),
        canonical_display: (overrideDisplay ?? alias.canonical_display).trim(),
        category: alias.category,
      });
      setEditingAlias(null);
      setFeedback(`Updated alias mapping for "${alias.raw_phrase}". Recalculating gaps...`);
      const refreshed = await aggregateSkillGaps({
        job_scope: scope,
        selected_job_ids: scope === "custom" ? customJobIds : [],
      });
      setRun(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save alias review.");
    } finally {
      setSavingAlias(false);
    }
  }

  const allCategories = useMemo(() => {
    if (!run) return [];
    return Array.from(new Set(run.items.map((i) => i.category))).sort();
  }, [run]);

  const allCompanies = useMemo(() => {
    if (!run) return [];
    const comps = new Set<string>();
    run.items.forEach((it) => {
      it.contributing_jobs.forEach((j) => comps.add(j.company_name));
    });
    return Array.from(comps).sort();
  }, [run]);

  const filteredItems = useMemo(() => {
    if (!run) return [];
    const q = searchText.trim().toLowerCase();
    return run.items.filter((item) => {
      if (gapFilter === "high_priority" && !["critical", "high"].includes(item.priority_tier)) {
        return false;
      }
      if (
        gapFilter !== "all" &&
        gapFilter !== "high_priority" &&
        item.gap_classification !== gapFilter
      ) {
        return false;
      }
      if (reqTypeFilter === "mandatory" && item.mandatory_jobs_count === 0) return false;
      if (reqTypeFilter === "preferred" && item.preferred_jobs_count === 0) return false;
      if (categoryFilter !== "all" && item.category !== categoryFilter) return false;
      if (
        companyFilter !== "all" &&
        !item.contributing_jobs.some((j) => j.company_name === companyFilter)
      ) {
        return false;
      }
      if (q) {
        const matchName = item.display_name.toLowerCase().includes(q);
        const matchAlias = item.aliases_found.some((a) => a.toLowerCase().includes(q));
        if (!matchName && !matchAlias) return false;
      }
      return true;
    });
  }, [run, gapFilter, reqTypeFilter, categoryFilter, companyFilter, searchText]);

  const selectedGap =
    filteredItems.find((i) => i.id === selectedGapId) ?? filteredItems[0] ?? null;

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Cross-Job Recurring Skill Gap Aggregator
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Deterministic normalization, frequency, and L0–L5 readiness priority across target jobs.
              Never an ATS score or interview guarantee.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Job Selection Scope"
              value={scope}
              onChange={(e) => setScope(e.target.value as JobGapScope)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="active">Scope: Active Non-Excluded Jobs</option>
              <option value="all">Scope: All Non-Excluded Jobs</option>
              <option value="shortlisted">Scope: Shortlisted &amp; Preparing</option>
              <option value="applied">Scope: Applied &amp; Interviewing</option>
              <option value="saved">Scope: Saved Opportunities</option>
              <option value="custom">Scope: Custom Selected Jobs</option>
            </select>
            <button
              type="button"
              disabled={running || (scope === "custom" && customJobIds.length === 0)}
              onClick={() => void handleRecalculate()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${running ? "animate-spin" : ""}`} />
              {running ? "Aggregating..." : run ? "Recalculate Gaps" : "Run Skill Gap Analysis"}
            </button>
          </div>
        </div>

        {scope === "custom" && (
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-2">
            <div className="text-xs font-medium text-[var(--text-primary)]">
              Select Individual Jobs ({customJobIds.length} chosen)
            </div>
            {jobsList.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)]">No saved jobs found.</p>
            ) : (
              <div className="flex flex-wrap gap-2 max-h-32 overflow-y-auto">
                {jobsList.map((j) => {
                  const checked = customJobIds.includes(j.id);
                  return (
                    <label
                      key={j.id}
                      className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs cursor-pointer"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setCustomJobIds((prev) => [...prev, j.id]);
                          } else {
                            setCustomJobIds((prev) => prev.filter((id) => id !== j.id));
                          }
                        }}
                      />
                      <span>
                        {j.title} ({j.company_name})
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {feedback && (
          <div className="rounded border border-[#354C3C]/35 bg-[#354C3C]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
            {feedback}
          </div>
        )}
        {error && <ErrorState message={error} />}
      </div>

      {loading ? (
        <LoadingState message="Inspecting latest cross-job skill gap aggregation..." />
      ) : !run ? (
        <EmptyState
          title="No skill gap analysis run yet"
          description="Select your target job scope above and click Run Skill Gap Analysis to aggregate recurring JD requirements against your verified Skills Matrix."
        />
      ) : (
        <>
          {run.is_stale && (
            <div className="rounded-lg border border-[#754B39]/50 bg-[#754B39]/10 px-4 py-3 text-xs text-[#754B39] flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-start gap-2">
                <AlertTriangle className="h-4 w-4 mt-0.5 shrink-0" />
                <div>
                  <strong>Snapshot Stale:</strong>{" "}
                  {run.stale_reasons.join(" ") ||
                    "Underlying jobs, requirements, skills, or evidence changed."}
                </div>
              </div>
              <button
                type="button"
                onClick={() => void handleRecalculate()}
                className="rounded bg-[#754B39] px-3 py-1 text-xs font-medium text-white"
              >
                Refresh Now
              </button>
            </div>
          )}

          {run.incomplete_jobs.length > 0 && (
            <div className="rounded-lg border border-[#D4B896] bg-[#FAF6EF] px-4 py-3 text-xs text-[#6E4925] space-y-1">
              <div className="font-semibold">
                Jobs With Missing or Stale Requirement Extraction ({run.incomplete_jobs.length}) — Never Fabricated:
              </div>
              <ul className="list-disc pl-4 space-y-0.5">
                {run.incomplete_jobs.map((inc) => (
                  <li key={inc.job_id}>
                    <Link
                      to={`/jobs/${inc.job_id}`}
                      className="font-medium underline text-[var(--accent-forest)]"
                    >
                      {inc.title} ({inc.company_name})
                    </Link>
                    : {inc.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
            <MetricCard
              title="Eligible Jobs"
              value={String(run.eligible_jobs_count)}
              subtitle={`of ${run.total_jobs_considered} considered`}
            />
            <MetricCard
              title="Normalized Skills"
              value={String(run.summary.total_skills)}
              subtitle={run.formula_version}
            />
            <MetricCard
              title="Critical / High Gaps"
              value={String(run.summary.critical_or_high)}
              badge={<StatusBadge label="Top Priority" tone="charcoal" />}
            />
            <MetricCard
              title="Missing Skills"
              value={String(run.summary.missing_skills)}
              subtitle={`${run.summary.insufficient_proficiency} level gaps`}
            />
            <MetricCard
              title="Evidence Gaps"
              value={String(run.summary.insufficient_evidence)}
              subtitle="Needs verified proof"
            />
            <MetricCard
              title="Demonstrated"
              value={String(run.summary.already_demonstrated)}
              badge={<StatusBadge label="Verified" tone="forest" />}
            />
          </div>

          {run.aliases_needing_review.length > 0 && (
            <section className="rounded-lg border border-[#D4B896] bg-[var(--bg-surface)] p-4 space-y-2.5">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                <SlidersHorizontal className="h-4 w-4 text-[#754B39]" />
                Ambiguous Skill Phrases Requiring Review ({run.aliases_needing_review.length})
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                JOB OS never silently merges slash pairs or broad phrases. Confirm or map each phrase
                to its canonical skill:
              </p>
              <ul className="space-y-2">
                {run.aliases_needing_review.map((al) => (
                  <li
                    key={al.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <strong>&quot;{al.raw_phrase}&quot;</strong>{" "}
                        <span className="text-[var(--text-secondary)]">
                          -&gt; key: <code>{al.canonical_key}</code> ({al.canonical_display})
                        </span>
                      </div>
                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={savingAlias}
                          onClick={() => void handleAliasAction(al, "confirmed")}
                          className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2 py-1 text-xs text-white"
                        >
                          <Check className="h-3 w-3" />
                          Confirm
                        </button>
                        <button
                          type="button"
                          disabled={savingAlias}
                          onClick={() => {
                            setEditingAlias(al);
                            setAliasCanonKey(al.canonical_key.replace(/^ambiguous_/, ""));
                            setAliasCanonDisplay(al.raw_phrase);
                          }}
                          className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                        >
                          Map to Canonical Skill
                        </button>
                        <button
                          type="button"
                          disabled={savingAlias}
                          onClick={() => void handleAliasAction(al, "rejected")}
                          className="inline-flex items-center gap-1 rounded border border-[#754B39] px-2 py-1 text-xs text-[#754B39]"
                        >
                          <X className="h-3 w-3" />
                          Reject Merge
                        </button>
                      </div>
                    </div>
                    {editingAlias?.id === al.id && (
                      <div className="flex flex-wrap items-center gap-2 pt-1">
                        <input
                          type="text"
                          value={aliasCanonKey}
                          onChange={(e) => setAliasCanonKey(e.target.value)}
                          placeholder="Canonical key (e.g. pytorch)"
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                        />
                        <input
                          type="text"
                          value={aliasCanonDisplay}
                          onChange={(e) => setAliasCanonDisplay(e.target.value)}
                          placeholder="Canonical display (e.g. PyTorch)"
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                        />
                        <button
                          type="button"
                          disabled={savingAlias}
                          onClick={() =>
                            void handleAliasAction(
                              al,
                              "confirmed",
                              aliasCanonKey,
                              aliasCanonDisplay,
                            )
                          }
                          className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs text-white"
                        >
                          Save Mapping
                        </button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Filters */}
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center gap-2.5 text-xs">
            <div className="inline-flex items-center gap-1 font-medium text-[var(--text-primary)]">
              <Filter className="h-3.5 w-3.5" />
              Filters:
            </div>
            <div className="relative flex-1 min-w-[180px]">
              <Search className="h-3.5 w-3.5 absolute left-2.5 top-2 text-[var(--text-secondary)]" />
              <input
                type="text"
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                placeholder="Search skill or alias..."
                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-7 pr-2.5 py-1.5 text-xs"
              />
            </div>
            <select
              aria-label="Gap Classification Filter"
              value={gapFilter}
              onChange={(e) => setGapFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="all">All Skills ({run.items.length})</option>
              <option value="high_priority">High Priority Gaps</option>
              <option value="missing_skill">Missing Skills</option>
              <option value="insufficient_proficiency">Proficiency Gaps</option>
              <option value="insufficient_evidence">Insufficient Evidence</option>
              <option value="already_demonstrated">Already Demonstrated</option>
              <option value="needs_mapping_review">Needs Alias Review</option>
              <option value="needs_requirement_review">Needs Req Review</option>
            </select>
            <select
              aria-label="Requirement Priority Filter"
              value={reqTypeFilter}
              onChange={(e) => setReqTypeFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="all">Required &amp; Preferred</option>
              <option value="mandatory">Mandatory Only</option>
              <option value="preferred">Preferred Only</option>
            </select>
            <select
              aria-label="Category Filter"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="all">All Categories</option>
              {allCategories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
            <select
              aria-label="Company Filter"
              value={companyFilter}
              onChange={(e) => setCompanyFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="all">All Companies</option>
              {allCompanies.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>

          <div className="grid gap-5 xl:grid-cols-12">
            {/* Ranked Skill List */}
            <div className="xl:col-span-7 space-y-2.5">
              {filteredItems.length === 0 ? (
                <EmptyState
                  title="No aggregated skills match your filters"
                  description="Try relaxing the gap classification, company, or search filters."
                />
              ) : (
                filteredItems.map((item) => {
                  const active = selectedGap?.id === item.id;
                  return (
                    <div
                      key={item.id}
                      onClick={() => setSelectedGapId(item.id)}
                      className={`cursor-pointer rounded-lg border p-3.5 transition-colors space-y-2 ${
                        active
                          ? "border-[var(--accent-forest)] bg-[#354C3C]/5"
                          : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-forest)]/45"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                              {item.display_name}
                            </span>
                            <StatusBadge
                              label={classificationLabel(item.gap_classification)}
                              tone={classificationTone(item.gap_classification)}
                            />
                            <StatusBadge
                              label={`${item.priority_tier.toUpperCase()} (${item.priority_score.toFixed(1)})`}
                              tone={tierTone(item.priority_tier)}
                            />
                          </div>
                          <div className="text-xs text-[var(--text-secondary)]">
                            {item.matching_jobs_count}/{run.eligible_jobs_count} jobs (
                            {item.job_share_pct.toFixed(1)}%) · Mandatory: {item.mandatory_jobs_count}{" "}
                            · Preferred: {item.preferred_jobs_count} · Candidate:{" "}
                            {item.candidate_proficiency ?? "None"} ({item.evidence_status})
                          </div>
                        </div>

                        {onSelectCreateTrack &&
                          item.gap_classification !== "already_demonstrated" && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onSelectCreateTrack(item);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)]"
                            >
                              <Sparkles className="h-3 w-3" />
                              Create Shared Track
                            </button>
                          )}
                      </div>

                      {item.aliases_found.length > 0 && (
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          JD Wording Seen: {item.aliases_found.join(" · ")}
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            {/* Selected Gap Inspector */}
            <div className="xl:col-span-5">
              {selectedGap ? (
                <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
                  <div className="space-y-1">
                    <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                      {selectedGap.display_name} — Priority &amp; Contributing Jobs
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {selectedGap.priority_explanation}
                    </p>
                  </div>

                  <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs space-y-1">
                    <div className="font-semibold text-[var(--text-primary)]">
                      Explainable Priority Factor Breakdown ({selectedGap.factor_breakdown.formula_version})
                    </div>
                    <div className="grid grid-cols-2 gap-1 font-mono-tabular text-[11px]">
                      <span>Job Frequency:</span>
                      <span>{selectedGap.factor_breakdown.frequency_pts.toFixed(1)} / 40</span>
                      <span>Req Criticality:</span>
                      <span>{selectedGap.factor_breakdown.criticality_pts.toFixed(1)} / 30</span>
                      <span>Readiness Gap:</span>
                      <span>{selectedGap.factor_breakdown.severity_pts.toFixed(1)} / 25</span>
                      <span>Target / Active Boost:</span>
                      <span>{selectedGap.factor_breakdown.boost_pts.toFixed(1)} / 5</span>
                      <span className="font-semibold">Total Priority Index:</span>
                      <span className="font-semibold">
                        {selectedGap.factor_breakdown.total_score.toFixed(1)} / 100
                      </span>
                    </div>
                    <div className="text-[10px] text-[var(--text-secondary)] pt-1">
                      {selectedGap.factor_breakdown.disclaimer}
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="text-xs font-semibold text-[var(--text-primary)]">
                      Contributing Jobs ({selectedGap.contributing_jobs.length})
                    </div>
                    <ul className="space-y-1.5 max-h-60 overflow-y-auto text-xs">
                      {selectedGap.contributing_jobs.map((cj) => (
                        <li
                          key={`${cj.job_id}-${cj.requirement_id}`}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 space-y-0.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1">
                            <Link
                              to={`/jobs/${cj.job_id}`}
                              className="font-medium underline text-[var(--accent-forest)]"
                            >
                              {cj.title} — {cj.company_name}
                            </Link>
                            <StatusBadge
                              label={cj.classification}
                              tone={cj.classification === "mandatory" ? "charcoal" : "sage"}
                            />
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            Raw JD Wording: &quot;{cj.raw_wording}&quot; · Section:{" "}
                            {cj.source_section} · Evidence: {cj.evidence_classification ?? "none"}
                          </div>
                        </li>
                      ))}
                    </ul>
                  </div>

                  {selectedGap.evidence_refs.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-xs font-semibold text-[var(--text-primary)]">
                        Candidate Evidence &amp; Transfer Notes ({selectedGap.evidence_refs.length})
                      </div>
                      <ul className="space-y-1 text-[11px]">
                        {selectedGap.evidence_refs.map((ev, idx) => (
                          <li
                            key={idx}
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                          >
                            <strong>{String(ev.ref_type ?? "evidence")}:</strong>{" "}
                            {String(ev.title ?? "")} (
                            {String(ev.verification_status ?? "unverified")})
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </section>
              ) : null}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
