import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { RefreshCw, Save } from "lucide-react";
import type { RoleCategoryChoice } from "../api/careerAnalytics";
import {
  captureReadinessSnapshots,
  fetchReadinessOverview,
  updatePipelineConfig,
  updateRecommendationStatus,
  type FormulaTransparency,
  type ReadinessOverviewResponse,
  type RecommendationStatusChoice,
} from "../api/readiness";
import { ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

const ROLE_OPTIONS: RoleCategoryChoice[] = [
  "Software Engineering",
  "Backend Development",
  "Python Development",
  "AI/ML",
  "Data/Analytics",
  "Full-Stack / Web",
  "Other",
];

function statusTone(status: string): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "complete") return "forest";
  if (status === "needs_attention" || status === "stale") return "earth";
  if (status === "not_assessed") return "charcoal";
  return "sage";
}

function TransparencyBox({ data }: { data: FormulaTransparency }) {
  return (
    <details className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1.5">
      <summary className="cursor-pointer font-semibold text-[var(--text-primary)]">
        Inspect Formula &amp; Data Freshness ({data.formula_version})
      </summary>
      <div className="pt-1 space-y-1 text-[var(--text-secondary)]">
        <div>
          <span className="font-medium text-[var(--text-primary)]">Formula:</span>{" "}
          <code className="font-mono-tabular">{data.formula_expression}</code>
        </div>
        <div>
          <span className="font-medium text-[var(--text-primary)]">Numerator / Denominator:</span>{" "}
          <span className="font-mono-tabular">
            {data.numerator ?? "N/A"} / {data.denominator ?? "N/A"}
          </span>{" "}
          · <span className="font-medium text-[var(--text-primary)]">Freshness:</span>{" "}
          {data.data_freshness ?? "No source records"}
        </div>
        <div>
          <span className="font-medium text-[var(--text-primary)]">Missing Data Treatment:</span>{" "}
          {data.missing_data_treatment}
        </div>
        <div>
          <span className="font-medium text-[var(--text-primary)]">Exclusions:</span>{" "}
          {data.exclusions.join(" | ")}
        </div>
        <div>
          <span className="font-medium text-[var(--text-primary)]">Limitations:</span>{" "}
          {data.limitations.join(" | ")}
        </div>
      </div>
    </details>
  );
}

export function ReadinessIndicatorsPanel() {
  const [roleFilter, setRoleFilter] = useState<string>("");
  const [data, setData] = useState<ReadinessOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchReadinessOverview(
        roleFilter ? (roleFilter as RoleCategoryChoice) : undefined,
      );
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load readiness indicators.");
    } finally {
      setLoading(false);
    }
  }, [roleFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleSaveSnapshot() {
    setSaving(true);
    setNotice(null);
    try {
      const res = await captureReadinessSnapshots(
        roleFilter ? (roleFilter as RoleCategoryChoice) : undefined,
      );
      setData(res);
      setNotice("Saved immutable Readiness, Competitiveness & Pipeline Health snapshots.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Snapshot save failed.");
    } finally {
      setSaving(false);
    }
  }

  async function handleTogglePaused(paused: boolean) {
    setSaving(true);
    setNotice(null);
    try {
      await updatePipelineConfig({ intentionally_paused: paused });
      await load();
      setNotice(
        paused
          ? "Pipeline marked intentionally paused (no health penalty applied)."
          : "Resumed active pipeline hygiene monitoring.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update pipeline configuration.");
    } finally {
      setSaving(false);
    }
  }

  async function handleRecAction(
    key: string,
    status: RecommendationStatusChoice,
    kind: "readiness" | "competitiveness" | "pipeline_health",
    title: string,
  ) {
    setSaving(true);
    try {
      await updateRecommendationStatus(key, status, kind, title);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update recommendation.");
    } finally {
      setSaving(false);
    }
  }

  if (loading && !data) {
    return <LoadingState message="Calculating transparent indicators from SQLite..." />;
  }
  if (error && !data) {
    return <ErrorState title="Readiness Unavailable" message={error} onRetry={() => void load()} />;
  }
  if (!data) return null;

  const { readiness, competitiveness, pipeline_health } = data;

  return (
    <div className="space-y-6">
      {/* Header & Controls */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              Three Separate Transparent Indicators (Zero Composite Employability Score)
            </h3>
            <p className="text-xs text-[var(--text-secondary)]">{data.non_combining_notice}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter Competitiveness by Role Category"
              value={roleFilter}
              onChange={(e) => setRoleFilter(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
            >
              <option value="">All Target Role Categories</option>
              {ROLE_OPTIONS.map((rc) => (
                <option key={rc} value={rc}>
                  {rc}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSaveSnapshot()}
              className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0]"
            >
              <Save className="h-3.5 w-3.5" />
              Save Snapshot
            </button>
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Recalculate
            </button>
          </div>
        </div>
        {notice && (
          <div role="status" className="rounded border border-[#354C3C]/35 bg-[#354C3C]/12 px-3 py-1.5 text-xs">
            {notice}
          </div>
        )}
        {error && <ErrorState title="Update Error" message={error} onRetry={() => void load()} />}
      </div>

      {/* 1. Readiness Indicator */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h4 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              1. {readiness.title}
            </h4>
            <p className="text-xs text-[var(--text-secondary)]">{readiness.disclaimer}</p>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge label={readiness.status_label} tone="forest" />
            <span className="font-mono-tabular text-sm font-semibold text-[var(--text-primary)]">
              {readiness.score_pct !== null ? `${readiness.score_pct}%` : "Not Assessed"}
            </span>
          </div>
        </div>

        <div className="text-xs text-[var(--text-secondary)]">
          Evaluated components: {readiness.evaluated_components_count}/6 ({readiness.completeness_coverage_pct}% coverage) · Not assessed: {readiness.not_assessed_components_count} · Stale: {readiness.stale_components_count}
        </div>

        <div className="grid gap-2.5 md:grid-cols-2">
          {readiness.components.map((comp) => (
            <div
              key={comp.component_key}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-[var(--text-primary)]">{comp.label}</span>
                <StatusBadge label={comp.status} tone={statusTone(comp.status)} />
              </div>
              <div className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                Score: {comp.earned_points !== null ? `${comp.earned_points} / ${comp.max_points}` : "Not Assessed (Excluded from Denom)"} · Weight: {Math.round(comp.weight * 100)}%
              </div>
              <p className="text-[var(--text-primary)]">{comp.summary}</p>
              {comp.missing_items.length > 0 && (
                <p className="text-[11px] text-[#754B39]">Missing: {comp.missing_items.join("; ")}</p>
              )}
              <p className="text-[11px] text-[var(--text-secondary)]">{comp.limitation_note}</p>
            </div>
          ))}
        </div>

        <TransparencyBox data={readiness.transparency} />
      </section>

      {/* 2. Competitiveness Indicator */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h4 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              2. {competitiveness.title}
            </h4>
            <p className="text-xs text-[var(--text-secondary)]">{competitiveness.disclaimer}</p>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge label="NOT an ATS Score" tone="charcoal" />
            <StatusBadge label={competitiveness.status_label} tone="sage" />
            <span className="font-mono-tabular text-sm font-semibold text-[var(--text-primary)]">
              {competitiveness.score_pct !== null ? `${competitiveness.score_pct}%` : "Not enough data"}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
            <div className="text-[var(--text-secondary)]">Demonstrated Verified</div>
            <div className="font-mono-tabular font-semibold">{competitiveness.breakdown.demonstrated_verified}</div>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
            <div className="text-[var(--text-secondary)]">User Confirmed / Partial</div>
            <div className="font-mono-tabular font-semibold">{competitiveness.breakdown.user_confirmed}</div>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
            <div className="text-[var(--text-secondary)]">Transferable Only</div>
            <div className="font-mono-tabular font-semibold">{competitiveness.breakdown.transferable_only}</div>
          </div>
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2">
            <div className="text-[var(--text-secondary)]">Insufficient / Missing / Unmapped</div>
            <div className="font-mono-tabular font-semibold">
              {competitiveness.breakdown.insufficient_evidence} / {competitiveness.breakdown.missing_skill} / {competitiveness.breakdown.unmapped_requirement}
            </div>
          </div>
        </div>

        {competitiveness.role_comparisons.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-[var(--text-secondary)]">
                  <th className="py-2 pr-3">Role Category</th>
                  <th className="py-2 pr-3">Target / Extracted Jobs</th>
                  <th className="py-2 pr-3">Mandatory Cov</th>
                  <th className="py-2 pr-3">Preferred Cov</th>
                  <th className="py-2 pr-3">Alignment</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]/60">
                {competitiveness.role_comparisons.map((rc) => (
                  <tr key={rc.role_category}>
                    <td className="py-2 pr-3 font-medium">{rc.role_category}</td>
                    <td className="py-2 pr-3 font-mono-tabular">
                      {rc.target_jobs_count} / {rc.extracted_jobs_count}
                    </td>
                    <td className="py-2 pr-3 font-mono-tabular">
                      {rc.mandatory_coverage_pct !== null ? `${rc.mandatory_coverage_pct}%` : "N/A"}
                    </td>
                    <td className="py-2 pr-3 font-mono-tabular">
                      {rc.preferred_coverage_pct !== null ? `${rc.preferred_coverage_pct}%` : "N/A"}
                    </td>
                    <td className="py-2 pr-3 font-mono-tabular">
                      {rc.competitiveness_pct !== null ? `${rc.competitiveness_pct}%` : rc.status_label}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <TransparencyBox data={competitiveness.transparency} />
      </section>

      {/* 3. Pipeline Health Indicator */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h4 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              3. {pipeline_health.title}
            </h4>
            <p className="text-xs text-[var(--text-secondary)]">{pipeline_health.disclaimer}</p>
          </div>
          <div className="flex items-center gap-2">
            <label className="inline-flex items-center gap-1.5 text-xs">
              <input
                type="checkbox"
                checked={pipeline_health.config.intentionally_paused}
                onChange={(e) => void handleTogglePaused(e.target.checked)}
              />
              Intentionally Paused
            </label>
            <StatusBadge
              label={pipeline_health.status_label}
              tone={pipeline_health.is_neutral_idle_or_paused ? "charcoal" : "forest"}
            />
            <span className="font-mono-tabular text-sm font-semibold">
              {pipeline_health.score_pct !== null ? `${pipeline_health.score_pct}%` : "Neutral"}
            </span>
          </div>
        </div>

        {pipeline_health.neutral_reason && (
          <p className="text-xs text-[var(--text-secondary)]">{pipeline_health.neutral_reason}</p>
        )}

        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
          <div className="font-semibold text-[var(--text-primary)]">Response Distinction</div>
          <div>
            No Response Recorded (awaiting logs): <strong className="font-mono-tabular">{pipeline_health.response_distinction.no_response_recorded}</strong> · No Response Received (flagged/ghosted): <strong className="font-mono-tabular">{pipeline_health.response_distinction.no_response_received}</strong> · Response Unknown (verification uncertain): <strong className="font-mono-tabular">{pipeline_health.response_distinction.response_unknown}</strong>
          </div>
          <div className="text-[11px] text-[var(--text-secondary)]">
            {pipeline_health.response_distinction.explanation}
          </div>
        </div>

        <TransparencyBox data={pipeline_health.transparency} />
      </section>

      {/* Actionable Recommendations */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div>
          <h4 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
            Evidence-Backed Next Actions
          </h4>
          <p className="text-xs text-[var(--text-secondary)]">
            Links directly to the exact JOB OS page or record without creating duplicate tracks or reminders.
          </p>
        </div>
        {data.recommendations.length === 0 ? (
          <p className="text-xs text-[var(--text-secondary)]">No open recommendations generated.</p>
        ) : (
          <div className="space-y-2">
            {data.recommendations.map((rec) => (
              <div
                key={rec.recommendation_key}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
              >
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-[var(--text-primary)]">{rec.title}</span>
                    <StatusBadge
                      label={rec.status}
                      tone={rec.status === "completed" ? "forest" : rec.status === "dismissed" ? "charcoal" : "earth"}
                    />
                  </div>
                  <p className="text-[var(--text-secondary)]">{rec.rationale}</p>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    to={rec.target_route}
                    className="rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)] hover:bg-[var(--accent-forest)]/10"
                  >
                    Open
                  </Link>
                  {rec.status === "open" ? (
                    <>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() =>
                          void handleRecAction(
                            rec.recommendation_key,
                            "completed",
                            rec.indicator_kind,
                            rec.title,
                          )
                        }
                        className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs"
                      >
                        Done
                      </button>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() =>
                          void handleRecAction(
                            rec.recommendation_key,
                            "dismissed",
                            rec.indicator_kind,
                            rec.title,
                          )
                        }
                        className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-secondary)]"
                      >
                        Dismiss
                      </button>
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() =>
                        void handleRecAction(
                          rec.recommendation_key,
                          "open",
                          rec.indicator_kind,
                          rec.title,
                        )
                      }
                      className="rounded border border-[var(--border-subtle)] px-2 py-1 text-xs"
                    >
                      Reopen
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
