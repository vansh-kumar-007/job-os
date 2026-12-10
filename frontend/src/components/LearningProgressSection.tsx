import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert } from "lucide-react";
import {
  fetchLearningProgress,
  type LearningProgressSummary,
} from "../api/assessmentsPlanner";
import { MetricCard } from "./MetricCard";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

export function LearningProgressSection({
  onJumpToAssessments,
}: {
  onJumpToAssessments?: () => void;
}) {
  const [summary, setSummary] = useState<LearningProgressSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchLearningProgress();
      setSummary(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load learning progress summary.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (loading) return <LoadingState message="Loading honest progress summary..." />;
  if (error) return <ErrorState message={error} />;
  if (!summary) return null;

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
            <ShieldAlert className="h-4 w-4 text-[var(--accent-forest)]" />
            Truthful Multi-Signal Progress Analytics ({summary.timezone_name} · {summary.local_today})
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            {summary.signal_separation_notice}
          </p>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)]"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </button>
      </div>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricCard
          title="Track Modules Completed"
          value={`${summary.total_modules_completed} / ${summary.total_modules}`}
        />
        <MetricCard
          title="Verified Study Time"
          value={`${summary.total_study_minutes_completed} min`}
          subtitle={`${summary.total_study_sessions_completed} completed session(s)`}
        />
        <MetricCard
          title="Assessments Passed"
          value={`${summary.passed_assessment_attempts} / ${summary.total_assessment_attempts}`}
        />
        <MetricCard
          title="Awaiting User Level Confirm"
          value={String(summary.skills_with_unconfirmed_recommendation)}
          subtitle="Never auto-promoted"
        />
      </div>

      {summary.skills.length === 0 ? (
        <EmptyState
          title="No tracked study progress yet"
          description="Create a Shared Learning Track or Skill Assessment to monitor module progress, study time, quiz mastery, and official L0-L5 Skills Matrix levels separately."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
          <table className="min-w-full divide-y divide-[var(--border-subtle)] text-left text-xs">
            <thead className="bg-[var(--bg-canvas)] text-[11px] font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
              <tr>
                <th className="px-4 py-2.5">Skill</th>
                <th className="px-4 py-2.5">1. Track Modules</th>
                <th className="px-4 py-2.5">2. Study Activity</th>
                <th className="px-4 py-2.5">3. Latest Quiz</th>
                <th className="px-4 py-2.5">4. Official L0–L5 Matrix &amp; Evidence</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border-subtle)]">
              {summary.skills.map((s) => (
                <tr key={s.canonical_key}>
                  <td className="px-4 py-3 font-medium text-[var(--text-primary)]">
                    <div>{s.display_name}</div>
                    <div className="text-[10px] text-[var(--text-secondary)]">
                      {s.canonical_key}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-[var(--text-secondary)]">
                    {s.track_id ? (
                      <>
                        {s.completed_modules}/{s.total_modules} (
                        {(s.module_completion_pct ?? 0).toFixed(0)}%)
                      </>
                    ) : (
                      "No track"
                    )}
                  </td>
                  <td className="px-4 py-3 text-[var(--text-secondary)]">
                    {s.study_minutes_completed} min ({s.study_sessions_completed} sessions)
                  </td>
                  <td className="px-4 py-3">
                    {s.latest_quiz_score_pct !== null ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge
                          label={`${s.latest_quiz_score_pct.toFixed(1)}%`}
                          tone={s.latest_quiz_passed ? "forest" : "earth"}
                        />
                        {s.weak_subtopics_count > 0 && (
                          <span className="text-[11px] text-[var(--text-secondary)]">
                            {s.weak_subtopics_count} weak topic(s)
                          </span>
                        )}
                      </div>
                    ) : (
                      <span className="text-[var(--text-secondary)]">Not attempted</span>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <StatusBadge
                        label={s.official_proficiency_level ?? "Not in Matrix"}
                        tone={s.verified_evidence_count > 0 ? "forest" : "charcoal"}
                      />
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        {s.verified_evidence_count} verified ref(s)
                      </span>
                      {s.unconfirmed_recommended_level && (
                        <button
                          type="button"
                          onClick={onJumpToAssessments}
                          className="rounded border border-[var(--accent-forest)] px-2 py-0.5 text-[10px] font-medium text-[var(--accent-forest)]"
                        >
                          Review Suggested {s.unconfirmed_recommended_level}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
