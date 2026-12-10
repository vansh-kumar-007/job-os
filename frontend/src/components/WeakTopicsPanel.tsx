import { useCallback, useEffect, useState } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Flag,
  RefreshCw,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import {
  addWeakTopicToLearningTrack,
  listWeakTopics,
  updateWeakTopicStatus,
  type EvaluationSource,
  type QuestionCategory,
  type WeakTopicClassification,
  type WeakTopicItem,
} from "../api/mockInterviews";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

function classificationTone(
  cls: WeakTopicClassification,
): "forest" | "sage" | "earth" | "charcoal" {
  if (cls === "strong") return "forest";
  if (cls === "developing") return "sage";
  if (cls === "weak") return "earth";
  return "charcoal";
}

function sourceBadgeLabel(src: EvaluationSource): string {
  if (src === "deterministic") return "Deterministic";
  if (src === "local_llm") return "Local Ollama";
  if (src === "cloud_llm_with_consent") return "Cloud Gemini";
  if (src === "self_review") return "Self-Review";
  return src;
}

export function WeakTopicsPanel() {
  const inRouter = useInRouterContext();
  const [items, setItems] = useState<WeakTopicItem[]>([]);
  const [categoryFilter, setCategoryFilter] = useState<string>("");
  const [classFilter, setClassFilter] = useState<string>("");
  const [sourceFilter, setSourceFilter] = useState<string>("all");
  const [includeDismissed, setIncludeDismissed] = useState<boolean>(false);

  const [loading, setLoading] = useState<boolean>(true);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const loadTopics = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listWeakTopics({
        category: categoryFilter ? (categoryFilter as QuestionCategory) : undefined,
        classification: classFilter
          ? (classFilter as WeakTopicClassification)
          : undefined,
        source: (sourceFilter as "all" | EvaluationSource) || "all",
        include_dismissed: includeDismissed,
        min_attempts: 2,
      });
      setItems(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load weak-topic analytics.");
    } finally {
      setLoading(false);
    }
  }, [categoryFilter, classFilter, includeDismissed, sourceFilter]);

  useEffect(() => {
    void loadTopics();
  }, [loadTopics]);

  const handleStatusChange = async (
    topicKey: string,
    userStatus: "active" | "priority_flagged" | "dismissed" | "resolved",
  ) => {
    setBusyKey(topicKey);
    setError(null);
    setActionNotice(null);
    try {
      await updateWeakTopicStatus(topicKey, { user_status: userStatus });
      setActionNotice(`Updated '${topicKey}' status to ${userStatus}.`);
      await loadTopics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update topic status.");
    } finally {
      setBusyKey(null);
    }
  };

  const handleAddToLearning = async (topicKey: string) => {
    setBusyKey(topicKey);
    setError(null);
    setActionNotice(null);
    try {
      const res = await addWeakTopicToLearningTrack(topicKey, {
        create_assessment: true,
      });
      setActionNotice(res.message);
      await loadTopics();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not link topic to Shared Learning Track.");
    } finally {
      setBusyKey(null);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header & Multi-Sample Honesty Banner */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Interview Performance &amp; Multi-Sample Weak-Topic Tracker
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Aggregates recency-weighted scores and recurring missing concepts across completed mock
              questions. Topics with fewer than 2 evaluated attempts remain{" "}
              <strong>insufficient samples</strong> instead of being falsely flagged weak, and
              interview scores never auto-promote your Skills Matrix (L0–L5).
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadTopics()}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Analytics
          </button>
        </div>

        {/* Filters */}
        <div className="grid gap-3 sm:grid-cols-4 pt-2 border-t border-[var(--border-subtle)]">
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Category
            </label>
            <select
              aria-label="Filter Weak Topics by Category"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
            >
              <option value="">All Categories</option>
              <option value="dsa">DSA</option>
              <option value="python">Python</option>
              <option value="sql">SQL</option>
              <option value="ml">ML</option>
              <option value="technical">Technical</option>
              <option value="hr">HR &amp; Behavioral</option>
              <option value="project_deep_dive">Project Deep-Dive</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Classification
            </label>
            <select
              aria-label="Filter by Classification"
              value={classFilter}
              onChange={(e) => setClassFilter(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
            >
              <option value="">All Tiers</option>
              <option value="weak">Weak (&lt; 60%)</option>
              <option value="developing">Developing (60–77%)</option>
              <option value="insufficient_samples">Insufficient Samples (&lt; 2 attempts)</option>
              <option value="strong">Strong (&ge; 78%)</option>
            </select>
          </div>
          <div>
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Evaluation Source
            </label>
            <select
              aria-label="Filter by Evaluation Source"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5 text-xs"
            >
              <option value="all">All Evaluation Sources</option>
              <option value="deterministic">Deterministic Only</option>
              <option value="local_llm">Local Ollama Only</option>
              <option value="cloud_llm_with_consent">Consented Cloud Gemini Only</option>
              <option value="self_review">Candidate Self-Review Only</option>
            </select>
          </div>
          <div className="flex items-end pb-1">
            <label className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={includeDismissed}
                onChange={(e) => setIncludeDismissed(e.target.checked)}
              />
              Show dismissed topics
            </label>
          </div>
        </div>
      </div>

      {error && <ErrorState message={error} />}

      {actionNotice && (
        <div className="rounded border border-emerald-600/30 bg-emerald-500/10 px-3 py-2 text-xs text-[var(--text-primary)] flex items-center justify-between gap-2">
          <span>{actionNotice}</span>
          {inRouter && (
            <Link
              to="/learning?tab=tracks"
              className="font-semibold text-[var(--accent-forest)] underline"
            >
              Open Shared Learning Tracks
            </Link>
          )}
        </div>
      )}

      {loading ? (
        <LoadingState message="Aggregating interview performance & weak-topic trends..." />
      ) : items.length === 0 ? (
        <EmptyState
          title="No evaluated mock interview topics yet"
          description="Submit answers in a Mock Interview session to see rubric scores, concept gaps, and multi-sample weak-topic tracking here."
        />
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <div
              key={item.topic_key}
              className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                      {item.display_topic}
                    </span>
                    <StatusBadge label={item.category.toUpperCase()} tone="charcoal" />
                    <StatusBadge
                      label={item.classification.replace(/_/g, " ")}
                      tone={classificationTone(item.classification)}
                    />
                    {item.user_status !== "active" && (
                      <StatusBadge
                        label={`status: ${item.user_status.replace(/_/g, " ")}`}
                        tone={item.user_status === "priority_flagged" ? "earth" : "sage"}
                      />
                    )}
                    {item.current_skill_level && (
                      <StatusBadge
                        label={`Skill Matrix: ${item.current_skill_level}`}
                        tone="sage"
                      />
                    )}
                  </div>
                  <div className="text-xs text-[var(--text-secondary)]">
                    Attempts: <strong>{item.attempts_count}</strong> (min threshold:{" "}
                    {item.min_attempts_required}) across{" "}
                    <strong>{item.distinct_sessions_count}</strong> session(s) · Recency-weighted avg:{" "}
                    <strong>
                      {item.recency_weighted_avg_pct !== null
                        ? `${item.recency_weighted_avg_pct}%`
                        : "N/A"}
                    </strong>{" "}
                    (unweighted:{" "}
                    {item.unweighted_avg_pct !== null ? `${item.unweighted_avg_pct}%` : "N/A"} ·
                    latest: {item.latest_score_pct !== null ? `${item.latest_score_pct}%` : "N/A"})
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {item.trend_direction === "improving" && (
                    <span className="inline-flex items-center gap-1 rounded bg-emerald-500/10 px-2 py-0.5 text-emerald-700">
                      <TrendingUp className="h-3.5 w-3.5" />
                      Improving
                    </span>
                  )}
                  {item.trend_direction === "declining" && (
                    <span className="inline-flex items-center gap-1 rounded bg-[#A25C43]/15 px-2 py-0.5 text-[#A25C43]">
                      <TrendingDown className="h-3.5 w-3.5" />
                      Declining
                    </span>
                  )}
                  {item.classification === "insufficient_samples" && (
                    <span className="inline-flex items-center gap-1 rounded bg-[var(--bg-canvas)] border border-[var(--border-subtle)] px-2 py-0.5 text-[var(--text-secondary)]">
                      <AlertTriangle className="h-3.5 w-3.5" />
                      Needs &ge; {item.min_attempts_required} attempts
                    </span>
                  )}
                </div>
              </div>

              {/* Source Breakdown (Never silently blend LLM vs deterministic vs self-review!) */}
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-[var(--text-secondary)]">
                <span>Sources:</span>
                {item.source_breakdown.map((sb) => (
                  <span
                    key={sb.source}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5"
                  >
                    {sourceBadgeLabel(sb.source)}: {sb.attempts_count}x (avg{" "}
                    {sb.avg_score_pct ?? "—"}%)
                  </span>
                ))}
                {item.has_mixed_sources && (
                  <span className="italic">
                    (Mixed evaluation sources combined in overall summary; filter above to separate)
                  </span>
                )}
              </div>

              {/* Missing concepts + dimension bottleneck */}
              <div className="grid gap-2 sm:grid-cols-2 text-xs">
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
                  <div className="font-medium text-[var(--text-primary)]">
                    Recurring Missing Concepts
                  </div>
                  {item.recurring_missing_concepts.length > 0 ? (
                    <ul className="list-disc pl-4 text-[11px] text-[var(--text-secondary)]">
                      {item.recurring_missing_concepts.map((mc) => (
                        <li key={mc}>{mc}</li>
                      ))}
                    </ul>
                  ) : (
                    <div className="text-[11px] text-[var(--text-secondary)]">
                      No recurring concept gaps recorded across attempts.
                    </div>
                  )}
                </div>

                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1">
                  <div className="font-medium text-[var(--text-primary)]">
                    Weakest Dimension &amp; Next Action
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    <strong>Rubric area:</strong> {item.common_dimension_weakness ?? "N/A"}
                  </div>
                  <div className="text-[11px] text-[var(--text-primary)]">
                    {item.recommended_action}
                  </div>
                </div>
              </div>

              {/* Actions + Phase 8 Integration */}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={busyKey === item.topic_key}
                    onClick={() => void handleAddToLearning(item.topic_key)}
                    className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    {item.linked_track_id
                      ? `Sync with Shared Track #${item.linked_track_id}`
                      : "Add to Shared Learning Track"}
                  </button>
                  {inRouter && item.linked_track_id && (
                    <Link
                      to="/learning?tab=planner"
                      className="rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)]"
                    >
                      Open Study Planner
                    </Link>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={busyKey === item.topic_key}
                    onClick={() => void handleStatusChange(item.topic_key, "priority_flagged")}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                  >
                    <Flag className="h-3 w-3" />
                    Flag Priority
                  </button>
                  <button
                    type="button"
                    disabled={busyKey === item.topic_key}
                    onClick={() => void handleStatusChange(item.topic_key, "resolved")}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                  >
                    <CheckCircle2 className="h-3 w-3" />
                    Resolve
                  </button>
                  <button
                    type="button"
                    disabled={busyKey === item.topic_key}
                    onClick={() => void handleStatusChange(item.topic_key, "dismissed")}
                    className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
