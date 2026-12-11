import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { ApplicationFunnelResponse, FunnelStageItem } from "../../api/analytics";
import { ChartLoadingState, EmptyState, ErrorState } from "../StatePanels";
import { StatusBadge } from "../StatusBadge";

interface FunnelChartPanelProps {
  funnel: ApplicationFunnelResponse | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

export function FunnelChartPanel({
  funnel,
  loading,
  error,
  onRetry,
}: FunnelChartPanelProps) {
  const navigate = useNavigate();
  const [hoveredStage, setHoveredStage] = useState<FunnelStageItem | null>(null);

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
            Recruitment Pipeline Funnel
          </h3>
          <p
            title="Conversion percentages divide distinct applications reaching stage N by the baseline stage from recorded application_events. Zero-denominator stages display as Unavailable rather than 0%."
            className="text-xs text-[var(--text-secondary)]"
          >
            Distinct Jobs (Stages 1–3) cleanly separated from distinct Application Attempts traced via{" "}
            <code className="font-mono-tabular">application_events</code> (Stages 4–10). Unrecorded transitions never appear as fake conversions.
          </p>
        </div>
        <StatusBadge label="Event-History Traced" tone="forest" />
      </div>

      {loading && !funnel ? (
        <ChartLoadingState label="Computing recruitment funnel..." />
      ) : error && !funnel ? (
        <ErrorState
          title="Funnel Unavailable"
          message={error}
          onRetry={onRetry}
        />
      ) : funnel ? (
        (() => {
          const allZero = funnel.stages.every((s) => s.count === 0);
          if (allZero) {
            return (
              <EmptyState
                title="No Pipeline Data in Selected Window"
                description="Import a job in Job Discovery or create a tracked application to populate the 10-stage recruitment funnel."
                actionLabel="Import Job"
                onAction={() => navigate("/jobs")}
              />
            );
          }

          const maxJobs = Math.max(
            1,
            ...funnel.stages.filter((s) => s.entity === "job").map((s) => s.count),
          );
          const maxApps = Math.max(
            1,
            ...funnel.stages.filter((s) => s.entity === "application").map((s) => s.count),
          );

          return (
            <div className="space-y-4">
              <div className="space-y-2">
                {funnel.stages.map((stage, idx) => {
                  const denom = stage.entity === "job" ? maxJobs : maxApps;
                  const widthPct = stage.count === 0 ? 0 : Math.max(6, Math.round((stage.count / denom) * 100));
                  const barColor =
                    stage.entity === "job"
                      ? "bg-[#879078]"
                      : stage.stage_key === "offers"
                        ? "bg-[#354C3C]"
                        : "bg-[#354C3C]/85";

                  return (
                    <button
                      key={stage.stage_key}
                      type="button"
                      onMouseEnter={() => setHoveredStage(stage)}
                      onFocus={() => setHoveredStage(stage)}
                      onMouseLeave={() => setHoveredStage(null)}
                      onClick={() => navigate(stage.filter_href)}
                      className="group w-full rounded border border-transparent px-2 py-1 text-left transition hover:border-[var(--border-subtle)] hover:bg-[var(--bg-canvas)]"
                    >
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <span className="flex items-center gap-2">
                          <span className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                            {String(idx + 1).padStart(2, "0")}
                          </span>
                          <span className="font-medium text-[var(--text-primary)] group-hover:underline">
                            {stage.label}
                          </span>
                          <span className="rounded border border-[var(--border-subtle)] px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-[var(--text-secondary)]">
                            {stage.entity}
                          </span>
                        </span>
                        <span className="font-mono-tabular text-xs font-semibold text-[var(--text-primary)]">
                          {stage.count}
                          {stage.step_conversion_pct !== null && (
                            <span className="ml-2 text-[11px] font-normal text-[var(--text-secondary)]">
                              ({stage.step_conversion_pct}%)
                            </span>
                          )}
                        </span>
                      </div>
                      <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-[var(--bg-canvas)]">
                        <div
                          className={`h-full rounded-full transition-all ${barColor}`}
                          style={{ width: `${widthPct}%` }}
                        />
                      </div>
                    </button>
                  );
                })}
              </div>

              {hoveredStage && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs">
                  <span className="font-semibold text-[var(--text-primary)]">
                    {hoveredStage.label}: {hoveredStage.count} ({hoveredStage.entity})
                  </span>{" "}
                  <span className="text-[var(--text-secondary)]">— {hoveredStage.definition} Click to view filtered records.</span>
                </div>
              )}

              <div className="grid grid-cols-1 gap-2 border-t border-[var(--border-subtle)] pt-3 sm:grid-cols-2 lg:grid-cols-3">
                {funnel.conversions.map((conv) => (
                  <div
                    key={conv.key}
                    title={`${conv.numerator_label} / ${conv.denominator_label}`}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs"
                  >
                    <p className="text-[11px] text-[var(--text-secondary)]">{conv.label}</p>
                    <p className="font-mono-tabular mt-0.5 text-sm font-semibold text-[var(--text-primary)]">
                      {conv.rate_pct !== null ? `${conv.rate_pct}%` : "N/A (0 denom.)"}
                    </p>
                    <p className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                      {conv.numerator} / {conv.denominator}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          );
        })()
      ) : null}
    </section>
  );
}
