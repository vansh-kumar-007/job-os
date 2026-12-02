import { useState } from "react";
import type { WeeklyActivityPoint, WeeklyActivityResponse } from "../../api/analytics";
import { ChartLoadingState, EmptyState, ErrorState } from "../StatePanels";
import { StatusBadge } from "../StatusBadge";

export type ActivitySeriesKey =
  | "applications_submitted"
  | "jobs_discovered"
  | "recruiter_responses"
  | "interviews"
  | "followups_completed";

const SERIES_META: Array<{
  key: ActivitySeriesKey;
  label: string;
  color: string;
  marker: string;
}> = [
  { key: "jobs_discovered", label: "Jobs Imported", color: "#879078", marker: "J" },
  { key: "applications_submitted", label: "Submitted", color: "#354C3C", marker: "S" },
  { key: "recruiter_responses", label: "Responses", color: "#292D28", marker: "R" },
  { key: "interviews", label: "Interviews", color: "#754B39", marker: "I" },
  { key: "followups_completed", label: "Follow-Ups Done", color: "#52695A", marker: "F" },
];

interface WeeklyActivityChartProps {
  activity: WeeklyActivityResponse | null;
  loading: boolean;
  error: string | null;
  weeks: number;
  selectedSeries: ActivitySeriesKey[];
  onToggleSeries: (key: ActivitySeriesKey) => void;
  onWeeksChange: (weeks: number) => void;
  onRetry: () => void;
}

export function WeeklyActivityChart({
  activity,
  loading,
  error,
  weeks,
  selectedSeries,
  onToggleSeries,
  onWeeksChange,
  onRetry,
}: WeeklyActivityChartProps) {
  const [hoveredWeek, setHoveredWeek] = useState<WeeklyActivityPoint | null>(null);

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
            Weekly Career Activity
          </h3>
          <p className="text-xs text-[var(--text-secondary)]">
            Timezone-accurate Monday–Sunday buckets{" "}
            {activity ? `(${activity.timezone})` : ""}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge label={`${weeks}w Window`} tone="sage" />
          <select
            aria-label="Weekly activity range"
            value={weeks}
            onChange={(e) => onWeeksChange(Number(e.target.value))}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs text-[var(--text-primary)]"
          >
            <option value={4}>4 weeks</option>
            <option value={8}>8 weeks</option>
            <option value={12}>12 weeks</option>
          </select>
        </div>
      </div>

      {/* Series toggles with explicit marker letters beyond color */}
      <div className="flex flex-wrap gap-1.5">
        {SERIES_META.map((s) => {
          const active = selectedSeries.includes(s.key);
          return (
            <button
              key={s.key}
              type="button"
              onClick={() => onToggleSeries(s.key)}
              aria-pressed={active}
              className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition ${
                active
                  ? "border-[var(--accent-forest)] bg-[var(--bg-canvas)] text-[var(--text-primary)]"
                  : "border-[var(--border-subtle)] opacity-55 text-[var(--text-secondary)]"
              }`}
            >
              <span
                className="inline-flex h-4 w-4 items-center justify-center rounded-sm text-[10px] font-bold text-[#E9E2D0]"
                style={{ backgroundColor: s.color }}
              >
                {s.marker}
              </span>
              {s.label}
            </button>
          );
        })}
      </div>

      {loading && !activity ? (
        <ChartLoadingState label="Computing weekly timezone buckets..." />
      ) : error && !activity ? (
        <ErrorState
          title="Weekly Activity Unavailable"
          message={error}
          onRetry={onRetry}
        />
      ) : activity ? (
        (() => {
          const activeMeta = SERIES_META.filter((m) => selectedSeries.includes(m.key));
          const maxWeekTotal = Math.max(
            0,
            ...activity.series.map((pt) =>
              activeMeta.reduce((acc, m) => acc + pt[m.key], 0),
            ),
          );

          if (maxWeekTotal === 0) {
            return (
              <EmptyState
                title="No Recorded Activity in Selected Weeks"
                description="No jobs, submissions, interviews, or completed follow-ups fell inside this date range."
              />
            );
          }

          return (
            <div className="space-y-3">
              <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${activity.series.length}, minmax(0, 1fr))` }}>
                {activity.series.map((pt) => {
                  const weekTotal = activeMeta.reduce((acc, m) => acc + pt[m.key], 0);
                  return (
                    <button
                      key={pt.week_start}
                      type="button"
                      onMouseEnter={() => setHoveredWeek(pt)}
                      onFocus={() => setHoveredWeek(pt)}
                      onMouseLeave={() => setHoveredWeek(null)}
                      aria-label={`Week of ${pt.label}: ${weekTotal} events`}
                      className="flex flex-col items-center rounded border border-transparent p-1.5 hover:border-[var(--border-subtle)] hover:bg-[var(--bg-canvas)]"
                    >
                      <span className="font-mono-tabular text-[11px] font-semibold text-[var(--text-primary)]">
                        {weekTotal}
                      </span>
                      <div className="mt-1 flex h-28 w-full flex-col-reverse overflow-hidden rounded bg-[var(--bg-canvas)]">
                        {activeMeta.map((m) => {
                          const val = pt[m.key];
                          if (val <= 0) return null;
                          const hPct = Math.max(6, Math.round((val / maxWeekTotal) * 100));
                          return (
                            <div
                              key={m.key}
                              title={`${m.label}: ${val}`}
                              style={{
                                height: `${hPct}%`,
                                backgroundColor: m.color,
                              }}
                              className="w-full border-t border-[#E9E2D0]/30"
                            />
                          );
                        })}
                      </div>
                      <span className="mt-1.5 text-[10px] text-[var(--text-secondary)] truncate w-full text-center">
                        {pt.label}
                      </span>
                    </button>
                  );
                })}
              </div>

              {hoveredWeek && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs flex flex-wrap gap-x-4 gap-y-1">
                  <span className="font-semibold text-[var(--text-primary)]">
                    Week {hoveredWeek.week_start} to {hoveredWeek.week_end}:
                  </span>
                  {activeMeta.map((m) => (
                    <span key={m.key} className="font-mono-tabular text-[var(--text-secondary)]">
                      [{m.marker}] {m.label}: <strong className="text-[var(--text-primary)]">{hoveredWeek[m.key]}</strong>
                    </span>
                  ))}
                </div>
              )}
            </div>
          );
        })()
      ) : null}
    </section>
  );
}
