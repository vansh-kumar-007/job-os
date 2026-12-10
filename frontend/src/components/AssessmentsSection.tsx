import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Plus,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import {
  addAssessmentQuestion,
  confirmProficiencyFromAttempt,
  createOrBootstrapAssessment,
  draftQuestionsWithOllama,
  fetchAssessmentAttempts,
  fetchAssessments,
  markQuestionReviewed,
  submitAssessmentAttempt,
  type AssessmentAttempt,
  type AssessmentDetail,
  type ProficiencyLevel,
  type QuestionType,
  type TargetLevel,
} from "../api/assessmentsPlanner";
import { MetricCard } from "./MetricCard";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

interface AssessmentsSectionProps {
  onScheduleWeakRevision?: () => void;
}

export function AssessmentsSection({ onScheduleWeakRevision }: AssessmentsSectionProps) {
  const [assessments, setAssessments] = useState<AssessmentDetail[]>([]);
  const [attempts, setAttempts] = useState<AssessmentAttempt[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);

  // Create form
  const [newSkill, setNewSkill] = useState("");
  const [newTargetLevel, setNewTargetLevel] = useState<TargetLevel>("L3");

  // Active attempt answers state: questionId -> { selected_answers, self_eval_response, self_eval_passed }
  const [answersMap, setAnswersMap] = useState<
    Record<
      number,
      { selected_answers: string[]; self_eval_response: string; self_eval_passed: boolean }
    >
  >({});
  const [latestSubmittedAttempt, setLatestSubmittedAttempt] =
    useState<AssessmentAttempt | null>(null);

  // Custom question editor
  const [qType, setQType] = useState<QuestionType>("mcq");
  const [qSubtopic, setQSubtopic] = useState("");
  const [qPrompt, setQPrompt] = useState("");
  const [qOptA, setQOptA] = useState("");
  const [qOptB, setQOptB] = useState("");
  const [qCorrect, setQCorrect] = useState("A");
  const [qRubric, setQRubric] = useState("");

  // Optional Ollama subtopic
  const [ollamaSubtopic, setOllamaSubtopic] = useState("");

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [assRows, attRows] = await Promise.all([
        fetchAssessments(),
        fetchAssessmentAttempts().catch(() => [] as AssessmentAttempt[]),
      ]);
      const safeAss = Array.isArray(assRows) ? assRows : [];
      setAssessments(safeAss);
      setAttempts(Array.isArray(attRows) ? attRows : []);
      if (safeAss.length > 0) {
        setSelectedId((prev) =>
          prev && safeAss.some((a) => a.id === prev) ? prev : safeAss[0].id,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load skill assessments.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selected = useMemo(
    () => assessments.find((a) => a.id === selectedId) ?? assessments[0] ?? null,
    [assessments, selectedId],
  );

  const selectedAttempts = useMemo(
    () => (selected ? attempts.filter((at) => at.assessment_id === selected.id) : []),
    [attempts, selected],
  );

  const replaceAssessment = (updated: AssessmentDetail) => {
    setAssessments((prev) => {
      const exists = prev.some((a) => a.id === updated.id);
      return exists
        ? prev.map((a) => (a.id === updated.id ? updated : a))
        : [updated, ...prev];
    });
    setSelectedId(updated.id);
  };

  const handleBootstrap = async (e: FormEvent) => {
    e.preventDefault();
    if (!newSkill.trim()) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const created = await createOrBootstrapAssessment({
        display_name: newSkill.trim(),
        target_level: newTargetLevel,
        seed_curated_offline: true,
      });
      replaceAssessment(created);
      setNewSkill("");
      setFeedback(
        `Created offline assessment "${created.title}" (${created.objective_question_count} objective, ${created.self_eval_question_count} self-eval rubric items).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create assessment.");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitAttempt = async (e: FormEvent) => {
    e.preventDefault();
    if (!selected || selected.questions.length === 0) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const payload = selected.questions.map((q) => {
        const entry = answersMap[q.id];
        return {
          question_id: q.id,
          selected_answers: entry?.selected_answers ?? [],
          self_eval_response: entry?.self_eval_response ?? undefined,
          self_eval_passed: entry?.self_eval_passed ?? false,
        };
      });
      const attempt = await submitAssessmentAttempt(selected.id, payload);
      setLatestSubmittedAttempt(attempt);
      setAttempts((prev) => [attempt, ...prev]);
      setFeedback(
        `Attempt #${attempt.id} graded deterministically: ${
          attempt.objective_score_pct !== null ? `${attempt.objective_score_pct.toFixed(1)}%` : "N/A"
        }. Skills Matrix stays unchanged (zero auto-promotion) until explicit confirmation.`,
      );
      void loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not grade assessment attempt.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmLevel = async (attemptId: number, level: ProficiencyLevel) => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await confirmProficiencyFromAttempt(attemptId, {
        target_level: level,
        create_skill_if_missing: true,
      });
      setLatestSubmittedAttempt(updated);
      setAttempts((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      setFeedback(
        `Explicitly updated official Skills Matrix proficiency to ${level} and logged traceable assessment evidence.`,
      );
      void loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to confirm proficiency update.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddCustomQuestion = async (e: FormEvent, assessmentId: number) => {
    e.preventDefault();
    if (!qSubtopic.trim() || !qPrompt.trim()) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const options =
        qType === "true_false"
          ? [
              { key: "true", text: "True" },
              { key: "false", text: "False" },
            ]
          : qType === "self_eval_short"
            ? []
            : [
                { key: "A", text: qOptA.trim() || "Option A" },
                { key: "B", text: qOptB.trim() || "Option B" },
              ];
      const correct =
        qType === "self_eval_short"
          ? []
          : qType === "true_false"
            ? [qCorrect.toLowerCase() === "false" ? "false" : "true"]
            : [qCorrect.trim() || "A"];
      const updated = await addAssessmentQuestion(assessmentId, {
        question_type: qType,
        subtopic: qSubtopic.trim(),
        prompt: qPrompt.trim(),
        options,
        correct_answers: correct,
        rubric_text: qType === "self_eval_short" ? qRubric.trim() || "Verify against reproducible test." : undefined,
      });
      replaceAssessment(updated);
      setQSubtopic("");
      setQPrompt("");
      setQOptA("");
      setQOptB("");
      setQRubric("");
      setFeedback("Added authored question cleanly.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add custom question.");
    } finally {
      setBusy(false);
    }
  };

  const handleDraftOllama = async (assessmentId: number) => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await draftQuestionsWithOllama(assessmentId, {
        subtopic: ollamaSubtopic.trim() || undefined,
        count: 2,
      });
      replaceAssessment(updated);
      setFeedback(
        "Generated unreviewed local Ollama draft questions. Review and click 'Mark Reviewed' before treating them as curated.",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local Ollama drafting unavailable.");
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <LoadingState message="Loading skill assessments..." />;

  const passedCount = attempts.filter((a) => a.passed_threshold).length;

  return (
    <div className="space-y-6">
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Skill Assessments &amp; Deterministic Quiz Engine (Offline-First)
            </h2>
            <p className="mt-1 text-xs text-[var(--text-secondary)]">
              Objective checks (MCQ / Multi-Select / True-False) are graded deterministically in Python.
              Practical short answers use explicit self-check rubrics separately. Passing NEVER
              auto-promotes your official L0–L5 Skills Matrix level without explicit confirmation.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadData()}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-secondary)]"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        <form
          onSubmit={(e) => void handleBootstrap(e)}
          className="grid gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 md:grid-cols-12"
        >
          <div className="md:col-span-6">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Skill Name (loads curated offline bank if available + custom question support)
            </label>
            <input
              type="text"
              required
              placeholder="e.g. PostgreSQL, Python, FastAPI, Docker, Machine Learning"
              value={newSkill}
              onChange={(e) => setNewSkill(e.target.value)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
            />
          </div>
          <div className="md:col-span-3">
            <label className="block text-[11px] font-medium text-[var(--text-secondary)]">
              Target Level
            </label>
            <select
              aria-label="Assessment Target Level"
              value={newTargetLevel}
              onChange={(e) => setNewTargetLevel(e.target.value as TargetLevel)}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-xs"
            >
              {(["L1", "L2", "L3", "L4", "L5"] as TargetLevel[]).map((lvl) => (
                <option key={lvl} value={lvl}>
                  {lvl}
                </option>
              ))}
            </select>
          </div>
          <div className="md:col-span-3 flex items-end">
            <button
              type="submit"
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-60"
            >
              <Plus className="h-3.5 w-3.5" />
              Create Offline Quiz
            </button>
          </div>
        </form>

        {feedback && (
          <div className="rounded-md border border-[var(--accent-forest)]/30 bg-[#354C3C]/5 px-3 py-2 text-xs text-[var(--accent-forest)]">
            {feedback}
          </div>
        )}
        {error && <ErrorState message={error} />}
      </section>

      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <MetricCard title="Assessments" value={String(assessments.length)} />
        <MetricCard title="Total Attempts" value={String(attempts.length)} />
        <MetricCard title="Passed Checks" value={String(passedCount)} />
        <MetricCard
          title="Auto-Promotion"
          value="Disabled"
          subtitle="Requires explicit confirmation"
        />
      </div>

      {assessments.length === 0 ? (
        <EmptyState
          title="No skill assessments created yet"
          description="Create an offline quiz above (e.g. PostgreSQL or Python) to test comprehension, spot weak subtopics, and track assessment attempts."
        />
      ) : (
        <div className="grid gap-5 xl:grid-cols-12">
          {/* Left selector */}
          <div className="xl:col-span-4 space-y-2.5">
            {assessments.map((ass) => {
              const active = selected?.id === ass.id;
              return (
                <button
                  key={ass.id}
                  type="button"
                  onClick={() => {
                    setSelectedId(ass.id);
                    setLatestSubmittedAttempt(null);
                  }}
                  className={`w-full text-left rounded-lg border p-3.5 space-y-1.5 transition-colors ${
                    active
                      ? "border-[var(--accent-forest)] bg-[#354C3C]/5"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                      {ass.title}
                    </span>
                    <StatusBadge
                      label={
                        ass.latest_attempt_score_pct !== null
                          ? `${ass.latest_attempt_score_pct.toFixed(0)}%`
                          : "Unattempted"
                      }
                      tone={ass.latest_attempt_passed ? "forest" : "earth"}
                    />
                  </div>
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    {ass.objective_question_count} objective · {ass.self_eval_question_count}{" "}
                    self-check · Pass &ge; {ass.passing_score_pct}% · Official Level:{" "}
                    <strong>{ass.candidate_proficiency ?? "Unrated"}</strong>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right Quiz Runner & Results */}
          <div className="xl:col-span-8 space-y-5">
            {selected && (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
                  <div>
                    <h3 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                      {selected.title}
                    </h3>
                    <p className="text-xs text-[var(--text-secondary)]">{selected.description}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <input
                      type="text"
                      placeholder="Subtopic (optional)"
                      value={ollamaSubtopic}
                      onChange={(e) => setOllamaSubtopic(e.target.value)}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleDraftOllama(selected.id)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-secondary)]"
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      Draft Questions (Local Ollama)
                    </button>
                  </div>
                </div>

                <form onSubmit={(e) => void handleSubmitAttempt(e)} className="space-y-4">
                  {selected.questions.map((q) => {
                    const ans = answersMap[q.id] ?? {
                      selected_answers: [],
                      self_eval_response: "",
                      self_eval_passed: false,
                    };
                    return (
                      <div
                        key={q.id}
                        className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                            <span className="font-semibold">
                              Q{q.question_order} ({q.question_type.replace("_", " ")})
                            </span>
                            <StatusBadge label={q.subtopic} tone="sage" />
                            <StatusBadge label={q.question_source} tone="charcoal" />
                            {!q.user_reviewed && (
                              <StatusBadge label="Unreviewed AI Draft" tone="earth" />
                            )}
                          </div>
                          {!q.user_reviewed && (
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void markQuestionReviewed(selected.id, q.id, true).then(
                                  replaceAssessment,
                                )
                              }
                              className="rounded border border-[var(--accent-forest)] px-2 py-0.5 text-[10px] font-medium text-[var(--accent-forest)]"
                            >
                              Mark Reviewed
                            </button>
                          )}
                        </div>

                        <p className="text-xs font-medium text-[var(--text-primary)]">{q.prompt}</p>

                        {q.question_type === "self_eval_short" ? (
                          <div className="space-y-2">
                            {q.rubric_text && (
                              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
                                <strong>Self-Check Rubric (Not Auto-Graded):</strong>{" "}
                                {q.rubric_text}
                              </div>
                            )}
                            <textarea
                              rows={2}
                              placeholder="Write your concise engineering explanation..."
                              value={ans.self_eval_response}
                              onChange={(e) =>
                                setAnswersMap((prev) => ({
                                  ...prev,
                                  [q.id]: { ...ans, self_eval_response: e.target.value },
                                }))
                              }
                              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs"
                            />
                            <label className="inline-flex items-center gap-2 text-xs text-[var(--text-secondary)]">
                              <input
                                type="checkbox"
                                checked={ans.self_eval_passed}
                                onChange={(e) =>
                                  setAnswersMap((prev) => ({
                                    ...prev,
                                    [q.id]: { ...ans, self_eval_passed: e.target.checked },
                                  }))
                                }
                              />
                              I verified my explanation covers the rubric points honestly.
                            </label>
                          </div>
                        ) : q.question_type === "multi_select" ? (
                          <div className="space-y-1">
                            {q.options.map((opt) => {
                              const checked = ans.selected_answers.includes(opt.key);
                              return (
                                <label
                                  key={opt.key}
                                  className="flex items-center gap-2 text-xs text-[var(--text-primary)]"
                                >
                                  <input
                                    type="checkbox"
                                    checked={checked}
                                    onChange={(e) => {
                                      const nextSel = e.target.checked
                                        ? [...ans.selected_answers, opt.key]
                                        : ans.selected_answers.filter((k) => k !== opt.key);
                                      setAnswersMap((prev) => ({
                                        ...prev,
                                        [q.id]: { ...ans, selected_answers: nextSel },
                                      }));
                                    }}
                                  />
                                  <span>
                                    <strong>{opt.key}.</strong> {opt.text}
                                  </span>
                                </label>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="space-y-1">
                            {q.options.map((opt) => (
                              <label
                                key={opt.key}
                                className="flex items-center gap-2 text-xs text-[var(--text-primary)]"
                              >
                                <input
                                  type="radio"
                                  name={`q_${q.id}`}
                                  checked={ans.selected_answers[0] === opt.key}
                                  onChange={() =>
                                    setAnswersMap((prev) => ({
                                      ...prev,
                                      [q.id]: { ...ans, selected_answers: [opt.key] },
                                    }))
                                  }
                                />
                                <span>
                                  <strong>{opt.key}.</strong> {opt.text}
                                </span>
                              </label>
                            ))}
                          </div>
                        )}
                      </div>
                    );
                  })}

                  <button
                    type="submit"
                    disabled={busy || selected.questions.length === 0}
                    className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-white disabled:opacity-60"
                  >
                    <ClipboardCheck className="h-4 w-4" />
                    Submit &amp; Grade Deterministically
                  </button>
                </form>

                {/* Attempt Scorecard + Explicit Confirm Action */}
                {(latestSubmittedAttempt || selectedAttempts[0]) && (
                  <div className="rounded-lg border border-[var(--accent-forest)]/35 bg-[#354C3C]/5 p-4 space-y-3">
                    {(() => {
                      const att = latestSubmittedAttempt ?? selectedAttempts[0];
                      return (
                        <>
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                              <CheckCircle2 className="h-4 w-4 text-[var(--accent-forest)]" />
                              <span className="font-semibold text-sm text-[var(--text-primary)]">
                                Latest Attempt #{att.id} Result:{" "}
                                {att.objective_score_pct !== null
                                  ? `${att.objective_score_pct.toFixed(1)}% (${att.objective_correct_count}/${att.objective_total_count} objective)`
                                  : "Self-eval only"}
                              </span>
                            </div>
                            <StatusBadge
                              label={att.passed_threshold ? "Threshold Met" : "Revision Needed"}
                              tone={att.passed_threshold ? "forest" : "earth"}
                            />
                          </div>

                          <p className="text-xs text-[var(--text-secondary)]">
                            {att.recommendation_rationale}
                          </p>

                          {att.weak_subtopics.length > 0 && (
                            <div className="rounded border border-amber-600/35 bg-amber-500/10 p-3 space-y-1.5">
                              <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-900 dark:text-amber-300">
                                <AlertTriangle className="h-3.5 w-3.5" />
                                Weak Subtopics Detected ({att.weak_subtopics.length})
                              </div>
                              <ul className="list-disc pl-4 text-xs text-[var(--text-secondary)]">
                                {att.weak_subtopics.map((w) => (
                                  <li key={w.subtopic}>
                                    <strong>{w.subtopic}</strong>: {w.correct_count}/{w.total_count} (
                                    {w.accuracy_pct.toFixed(0)}%) — {w.recommended_action}
                                  </li>
                                ))}
                              </ul>
                              {onScheduleWeakRevision && (
                                <button
                                  type="button"
                                  onClick={onScheduleWeakRevision}
                                  className="mt-1 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)]"
                                >
                                  Open Study Planner to Schedule Revisions
                                </button>
                              )}
                            </div>
                          )}

                          {att.recommended_level && (
                            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3 text-xs">
                              <span>
                                Suggested Level: <strong>{att.recommended_level}</strong> ·
                                Confirmed in Attempt:{" "}
                                <strong>{att.user_confirmed_level ?? "Not confirmed yet"}</strong>
                              </span>
                              {!att.user_confirmed_level && (
                                <button
                                  type="button"
                                  disabled={busy}
                                  onClick={() =>
                                    void handleConfirmLevel(att.id, att.recommended_level!)
                                  }
                                  className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                                >
                                  Confirm Skills Matrix Update to {att.recommended_level}
                                </button>
                              )}
                            </div>
                          )}
                        </>
                      );
                    })()}
                  </div>
                )}

                {/* Add Custom Question Form */}
                <form
                  onSubmit={(e) => void handleAddCustomQuestion(e, selected.id)}
                  className="grid gap-2 rounded border border-dashed border-[var(--border-subtle)] p-3 md:grid-cols-12"
                >
                  <div className="md:col-span-12 text-xs font-semibold text-[var(--text-primary)]">
                    Add Custom Offline Question
                  </div>
                  <select
                    aria-label="Custom Question Type"
                    value={qType}
                    onChange={(e) => setQType(e.target.value as QuestionType)}
                    className="md:col-span-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                  >
                    <option value="mcq">MCQ</option>
                    <option value="true_false">True / False</option>
                    <option value="self_eval_short">Self-Eval Short Answer</option>
                  </select>
                  <input
                    type="text"
                    required
                    placeholder="Subtopic (e.g. Indexing)"
                    value={qSubtopic}
                    onChange={(e) => setQSubtopic(e.target.value)}
                    className="md:col-span-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                  />
                  <input
                    type="text"
                    required
                    placeholder="Question prompt"
                    value={qPrompt}
                    onChange={(e) => setQPrompt(e.target.value)}
                    className="md:col-span-5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                  />
                  {qType === "mcq" && (
                    <>
                      <input
                        type="text"
                        placeholder="Option A text"
                        value={qOptA}
                        onChange={(e) => setQOptA(e.target.value)}
                        className="md:col-span-5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Option B text"
                        value={qOptB}
                        onChange={(e) => setQOptB(e.target.value)}
                        className="md:col-span-5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      />
                      <select
                        aria-label="Correct Option Key"
                        value={qCorrect}
                        onChange={(e) => setQCorrect(e.target.value)}
                        className="md:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                      >
                        <option value="A">Correct: A</option>
                        <option value="B">Correct: B</option>
                      </select>
                    </>
                  )}
                  {qType === "true_false" && (
                    <select
                      aria-label="Correct Boolean"
                      value={qCorrect}
                      onChange={(e) => setQCorrect(e.target.value)}
                      className="md:col-span-4 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    >
                      <option value="true">Correct: True</option>
                      <option value="false">Correct: False</option>
                    </select>
                  )}
                  {qType === "self_eval_short" && (
                    <input
                      type="text"
                      placeholder="Explicit self-check rubric points"
                      value={qRubric}
                      onChange={(e) => setQRubric(e.target.value)}
                      className="md:col-span-10 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                    />
                  )}
                  <button
                    type="submit"
                    disabled={busy}
                    className="md:col-span-2 rounded border border-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-[var(--accent-forest)]"
                  >
                    + Save Question
                  </button>
                </form>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
