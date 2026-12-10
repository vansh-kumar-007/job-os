import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Calendar,
  CheckCircle2,
  Clock,
  PlayCircle,
  RefreshCw,
  SlidersHorizontal,
} from "lucide-react";
import {
  fetchPlannerPreferences,
  fetchStudySessions,
  generateStudyPlan,
  replanStudySchedule,
  updatePlannerPreferences,
  updateStudySession,
  type StudyPlanGenerationSummary,
  type StudyPlanSession,
  type StudyPlannerPreferences,
} from "../api/assessmentsPlanner";
import { MetricCard } from "./MetricCard";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

export function StudyPlannerSection() {
  const [prefs, setPrefs] = useState<StudyPlannerPreferences | null>(null);
  const [sessions, setSessions] = useState<StudyPlanSession[]>([]);
  const [lastSummary, setLastSummary] = useState<StudyPlanGenerationSummary | null>(null);
  const [replanPreview, setReplanPreview] = useState<StudyPlanGenerationSummary | null>(null);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"weekly" | "daily">("weekly");

  // Preferences editable fields
  const [dailyMins, setDailyMins] = useState(60);
  const [maxDailyMins, setMaxDailyMins] = useState(120);
  const [weeklyMins, setWeeklyMins] = useState(360);
  const [tzName, setTzName] = useState("Asia/Kolkata");
  const [unavailDatesInput, setUnavailDatesInput] = useState("");

  // Manual date reschedule input per session
  const [editDateMap, setEditDateMap] = useState<Record<number, string>>({});

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [p, sRows] = await Promise.all([
        fetchPlannerPreferences(),
        fetchStudySessions().catch(() => [] as StudyPlanSession[]),
      ]);
      setPrefs(p);
      setDailyMins(p.daily_target_minutes);
      setMaxDailyMins(p.max_daily_minutes);
      setWeeklyMins(p.weekly_target_minutes);
      setTzName(p.timezone_name);
      setUnavailDatesInput(p.unavailable_dates.join(", "));
      setSessions(Array.isArray(sRows) ? sRows : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load study planner.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const groupedByDate = useMemo(() => {
    const map = new Map<string, StudyPlanSession[]>();
    for (const s of sessions) {
      const arr = map.get(s.scheduled_date) ?? [];
      arr.push(s);
      map.set(s.scheduled_date, arr);
    }
    return Array.from(map.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [sessions]);

  const handleSavePrefs = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const unavailable_dates = unavailDatesInput
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
      const updated = await updatePlannerPreferences({
        timezone_name: tzName.trim() || "Asia/Kolkata",
        daily_target_minutes: Number(dailyMins),
        max_daily_minutes: Number(maxDailyMins),
        weekly_target_minutes: Number(weeklyMins),
        unavailable_dates,
      });
      setPrefs(updated);
      setFeedback("Saved study planner budget & timezone preferences.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save planner preferences.");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerate = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    setReplanPreview(null);
    try {
      const sum = await generateStudyPlan({ horizon_days: 7 });
      setLastSummary(sum);
      setFeedback(
        `Generated ${sum.planned_sessions_created} study session(s) totaling ${sum.total_scheduled_minutes} min in ${sum.timezone_name}.`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Study plan generation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewReplan = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const prev = await replanStudySchedule({ apply: false, horizon_days: 7 });
      setReplanPreview(prev);
      setFeedback(
        "Replan preview ready — completed & manual sessions will be preserved cleanly before you apply.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not preview adaptive replan.");
    } finally {
      setBusy(false);
    }
  };

  const handleApplyReplan = async () => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const applied = await replanStudySchedule({ apply: true, horizon_days: 7 });
      setLastSummary(applied);
      setReplanPreview(null);
      setFeedback(
        `Applied adaptive replan: ${applied.planned_sessions_created} session(s) scheduled, ${applied.preserved_completed_sessions} completed & ${applied.preserved_manual_sessions} manual sessions preserved.`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not apply adaptive replan.");
    } finally {
      setBusy(false);
    }
  };

  const handleCompleteSession = async (s: StudyPlanSession) => {
    setBusy(true);
    setError(null);
    try {
      const next = await updateStudySession(s.id, {
        status: s.status === "completed" ? "planned" : "completed",
        actual_minutes: s.planned_minutes,
      });
      setSessions((prev) => prev.map((row) => (row.id === next.id ? next : row)));
      setFeedback(
        next.status === "completed"
          ? `Marked "${next.title}" completed (${next.actual_minutes} min). Official Skills Matrix level remains unchanged until verified.`
          : `Reopened session "${next.title}".`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update session.");
    } finally {
      setBusy(false);
    }
  };

  const handleManualMove = async (s: StudyPlanSession) => {
    const newDate = editDateMap[s.id]?.trim();
    if (!newDate) return;
    setBusy(true);
    setError(null);
    try {
      const next = await updateStudySession(s.id, { scheduled_date: newDate });
      setSessions((prev) => prev.map((row) => (row.id === next.id ? next : row)));
      setFeedback(
        `Moved "${next.title}" to ${next.scheduled_date} and flagged Manual Override (protected during adaptive replans).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reschedule session.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState message="Loading adaptive study planner..." />;

  const completedSessions = sessions.filter((s) => s.status === "completed");
  const manualProtected = sessions.filter((s) => s.is_manually_edited);

  return (
    <div className="space-y-6">
      {/* Controls & Time Budget Configuration */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Adaptive Daily &amp; Weekly Study Planner
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Schedules shared learning track modules and weak assessment subtopics deterministically
              within your configured timezone ({prefs?.timezone_name ?? "Asia/Kolkata"}), daily/weekly
              time budgets, and unavailable dates.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleGenerate()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
            >
              <PlayCircle className="h-3.5 w-3.5" />
              Generate 7-Day Plan
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handlePreviewReplan()}
              className="inline-flex items-center gap-1.5 rounded border border-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[var(--accent-forest)] disabled:opacity-60"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Preview Adaptive Replan
            </button>
          </div>
        </div>

        <form
          onSubmit={(e) => void handleSavePrefs(e)}
          className="grid gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 md:grid-cols-12"
        >
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Timezone
            </label>
            <input
              type="text"
              value={tzName}
              onChange={(e) => setTzName(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Daily Target (min)
            </label>
            <input
              type="number"
              min={15}
              max={480}
              value={dailyMins}
              onChange={(e) => setDailyMins(Number(e.target.value))}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Max Daily Cap (min)
            </label>
            <input
              type="number"
              min={15}
              max={720}
              value={maxDailyMins}
              onChange={(e) => setMaxDailyMins(Number(e.target.value))}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Weekly Cap (min)
            </label>
            <input
              type="number"
              min={30}
              max={3360}
              value={weeklyMins}
              onChange={(e) => setWeeklyMins(Number(e.target.value))}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Unavailable YYYY-MM-DD
            </label>
            <input
              type="text"
              placeholder="2026-12-15, ..."
              value={unavailDatesInput}
              onChange={(e) => setUnavailDatesInput(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
            />
          </div>
          <div className="md:col-span-2 flex items-end">
            <button
              type="submit"
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1 rounded border border-[var(--accent-forest)] px-2.5 py-1.5 text-xs font-medium text-[var(--accent-forest)]"
            >
              <SlidersHorizontal className="h-3.5 w-3.5" />
              Save Budget
            </button>
          </div>
        </form>

        {(lastSummary?.budget_shortfall || replanPreview?.budget_shortfall) && (
          <div className="flex items-start gap-2 rounded-md border border-amber-600/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-900 dark:text-amber-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              {(replanPreview ?? lastSummary)?.shortfall_notice}
            </span>
          </div>
        )}

        {replanPreview && (
          <div className="rounded-md border border-[var(--accent-forest)]/45 bg-[#354C3C]/10 p-4 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong className="text-xs text-[var(--text-primary)]">
                Adaptive Replan Preview ({replanPreview.start_date} .. {replanPreview.end_date})
              </strong>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setReplanPreview(null)}
                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs"
                >
                  Cancel Preview
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleApplyReplan()}
                  className="rounded bg-[var(--accent-forest)] px-3 py-1 text-xs font-medium text-white"
                >
                  Apply Adaptive Replan
                </button>
              </div>
            </div>
            <ul className="list-disc pl-4 text-xs text-[var(--text-secondary)]">
              {replanPreview.planned_changes_summary.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>
        )}

        {feedback && (
          <div className="rounded-md border border-[var(--accent-forest)]/30 bg-[#354C3C]/5 px-3 py-2 text-xs text-[var(--accent-forest)]">
            {feedback}
          </div>
        )}
        {error && <ErrorState message={error} />}
      </section>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricCard title="Total Sessions" value={String(sessions.length)} />
        <MetricCard title="Completed" value={String(completedSessions.length)} />
        <MetricCard title="Manual Overrides Kept" value={String(manualProtected.length)} />
        <MetricCard
          title="Weekly Budget"
          value={`${prefs?.weekly_target_minutes ?? 360} min`}
          subtitle={`${prefs?.daily_target_minutes ?? 60}m / day cap`}
        />
      </div>

      {/* View Switch & Schedule */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
          <Calendar className="h-4 w-4 text-[var(--accent-forest)]" />
          Scheduled Study Sessions ({groupedByDate.length} day(s))
        </div>
        <div className="inline-flex rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setViewMode("weekly")}
            className={`rounded px-2.5 py-1 ${viewMode === "weekly" ? "bg-[var(--accent-forest)] text-white" : ""}`}
          >
            Weekly View
          </button>
          <button
            type="button"
            onClick={() => setViewMode("daily")}
            className={`rounded px-2.5 py-1 ${viewMode === "daily" ? "bg-[var(--accent-forest)] text-white" : ""}`}
          >
            Daily Focus ({groupedByDate[0]?.[0] ?? "Today"})
          </button>
        </div>
      </div>

      {groupedByDate.length === 0 ? (
        <EmptyState
          title="No study sessions scheduled yet"
          description="Create at least one active Shared Learning Track and click 'Generate 7-Day Plan' to build a budgeted schedule."
        />
      ) : (
        <div className="space-y-4">
          {(viewMode === "daily" ? groupedByDate.slice(0, 1) : groupedByDate).map(
            ([dateStr, daySessions]) => {
              const totalMin = daySessions
                .filter((s) => !["skipped", "cancelled", "rescheduled"].includes(s.status))
                .reduce((acc, s) => acc + s.planned_minutes, 0);
              return (
                <section
                  key={dateStr}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-2">
                    <h3 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                      {dateStr}
                    </h3>
                    <span className="inline-flex items-center gap-1 text-xs text-[var(--text-secondary)]">
                      <Clock className="h-3.5 w-3.5" />
                      {totalMin} min planned today
                    </span>
                  </div>

                  <div className="space-y-2">
                    {daySessions.map((s) => (
                      <div
                        key={s.id}
                        className="flex flex-wrap items-start justify-between gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                      >
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-semibold text-[var(--text-primary)]">
                              {s.title}
                            </span>
                            <StatusBadge label={s.session_type} tone="sage" />
                            <StatusBadge
                              label={s.status}
                              tone={
                                s.status === "completed"
                                  ? "forest"
                                  : s.status === "rescheduled"
                                    ? "charcoal"
                                    : "earth"
                              }
                            />
                            {s.is_manually_edited && (
                              <StatusBadge label="Manual Override" tone="forest" />
                            )}
                          </div>
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            {s.planned_minutes} min · {s.selection_reason}
                          </div>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <input
                            type="date"
                            aria-label={`Move ${s.title} date`}
                            value={editDateMap[s.id] ?? s.scheduled_date}
                            onChange={(e) =>
                              setEditDateMap((prev) => ({ ...prev, [s.id]: e.target.value }))
                            }
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-1 text-[11px]"
                          />
                          <button
                            type="button"
                            disabled={busy || !editDateMap[s.id]}
                            onClick={() => void handleManualMove(s)}
                            className="rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] disabled:opacity-40"
                          >
                            Move Date
                          </button>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleCompleteSession(s)}
                            className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-medium ${
                              s.status === "completed"
                                ? "border border-[var(--border-subtle)] text-[var(--text-secondary)]"
                                : "bg-[var(--accent-forest)] text-white"
                            }`}
                          >
                            <CheckCircle2 className="h-3 w-3" />
                            {s.status === "completed" ? "Reopen" : "Complete"}
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              );
            },
          )}
        </div>
      )}
    </div>
  );
}
