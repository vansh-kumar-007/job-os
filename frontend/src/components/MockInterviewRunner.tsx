import { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Edit3,
  Eye,
  History,
  PauseCircle,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  SkipForward,
  Sparkles,
  StopCircle,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from "lucide-react";
import type { JobItem } from "../api/jobs";
import {
  abandonMockInterviewSession,
  approveCloudMockEvaluation,
  completeMockInterviewSession,
  evaluateMockInterviewQuestion,
  fetchMockInterviewSession,
  listMockInterviewSessions,
  markIdealAnswerFeedback,
  pauseMockInterviewSession,
  resumeMockInterviewSession,
  revealIdealAnswer,
  reviseMockInterviewAnswer,
  skipMockInterviewQuestion,
  startMockInterviewSession,
  submitMockInterviewAnswer,
  submitMockSelfReview,
  type DifficultyLevel,
  type EvaluationSource,
  type ExpectedAnswerFormat,
  type InterviewMode,
  type InterviewStyle,
  type MockInterviewQuestionPublic,
  type MockInterviewSessionDetail,
  type MockInterviewSessionSummary,
  type PendingCloudApprovalInfo,
  type QuestionCategory,
} from "../api/mockInterviews";
import type { PortfolioProjectOverview } from "../api/projectDeepDives";
import { EmptyState, ErrorState, LoadingState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

export type MockInterviewView = "setup" | "active" | "history";

interface Props {
  view: MockInterviewView;
  onChangeView: (next: MockInterviewView) => void;
  jobs: JobItem[];
  projects: PortfolioProjectOverview[];
}

const MODE_OPTIONS: { value: InterviewMode; label: string; description: string }[] = [
  {
    value: "mixed_technical",
    label: "Mixed Technical Interview",
    description: "Balanced rotation across DSA, Python, SQL, ML, and Technical Fundamentals.",
  },
  {
    value: "technical_fundamentals",
    label: "Technical Fundamentals",
    description: "OOP, DBMS, OS, Computer Networks, REST APIs, caching, and debugging.",
  },
  {
    value: "dsa",
    label: "Data Structures & Algorithms",
    description: "Arrays, strings, hashing, stacks, sliding window, trees, graphs, and complexity.",
  },
  {
    value: "python",
    label: "Python",
    description: "Mutability, object copying, hashing contracts, generators, decorators, and GIL.",
  },
  {
    value: "sql",
    label: "SQL",
    description: "Joins, execution order, NULL three-valued logic, window functions, and indexes.",
  },
  {
    value: "ml",
    label: "Machine Learning",
    description: "Leakage prevention, imbalance metrics, regularization, bias-variance, and RAG.",
  },
  {
    value: "hr_behavioral",
    label: "HR & Behavioral (STAR)",
    description: "Self-intro, ownership, debugging setbacks, teamwork, and role motivation.",
  },
  {
    value: "project_deep_dive",
    label: "Project Deep-Dive Interview",
    description: "Reuses your P9.01 evidence-backed project deep-dives & technical trade-off Q&As.",
  },
];

const MIXED_CATEGORY_CHOICES: { value: QuestionCategory; label: string }[] = [
  { value: "dsa", label: "DSA" },
  { value: "python", label: "Python" },
  { value: "sql", label: "SQL" },
  { value: "ml", label: "ML" },
  { value: "technical", label: "Technical" },
  { value: "hr", label: "HR" },
];

function statusTone(status: string): "forest" | "sage" | "earth" | "charcoal" {
  if (status === "completed") return "forest";
  if (status === "in_progress") return "sage";
  if (status === "paused") return "earth";
  return "charcoal";
}

function editorGuidance(fmt: ExpectedAnswerFormat): {
  badge: string;
  placeholder: string;
  isCode: boolean;
} {
  if (fmt === "code_dsa" || fmt === "code_python" || fmt === "code_sql") {
    return {
      badge: fmt === "code_sql" ? "SQL Query Editor" : "Code + Complexity Editor",
      placeholder:
        fmt === "code_sql"
          ? "-- Write your SQL query and explain edge cases (NULLs, duplicates, indexes)..."
          : "# Explain intuition, write clean code, and state time/space complexity + edge cases...",
      isCode: true,
    };
  }
  if (fmt === "star_hr") {
    return {
      badge: "STAR Behavioral Editor",
      placeholder:
        "Situation: ...\nTask: ...\nAction (your own technical steps): ...\nResult (verified outcome only): ...",
      isCode: false,
    };
  }
  if (fmt === "structured_ml") {
    return {
      badge: "Structured ML Reasoning",
      placeholder:
        "1. Core Diagnosis / Mechanism:\n2. Assumptions & Failure Modes:\n3. Validation / Metrics Choice:\n4. Production Safeguard:",
      isCode: false,
    };
  }
  return {
    badge: "Structured Technical Response",
    placeholder:
      "Cover core mechanism, design trade-offs, failure modes, and concrete examples...",
    isCode: false,
  };
}

export function MockInterviewRunner({ view, onChangeView, jobs, projects }: Props) {
  // Configuration state
  const [mode, setMode] = useState<InterviewMode>("mixed_technical");
  const [difficulty, setDifficulty] = useState<DifficultyLevel>("intermediate");
  const [questionCount, setQuestionCount] = useState<number>(5);
  const [style, setStyle] = useState<InterviewStyle>("professional");
  const [jobId, setJobId] = useState<string>("");
  const [repositoryId, setRepositoryId] = useState<string>("");
  const [focusTopicsInput, setFocusTopicsInput] = useState<string>("");
  const [mixedCategories, setMixedCategories] = useState<QuestionCategory[]>([
    "dsa",
    "python",
    "sql",
    "ml",
    "technical",
  ]);
  const [sessionNotes, setSessionNotes] = useState<string>("");

  // Live session & history state
  const [sessions, setSessions] = useState<MockInterviewSessionSummary[]>([]);
  const [activeSession, setActiveSession] = useState<MockInterviewSessionDetail | null>(null);
  const [answerText, setAnswerText] = useState<string>("");
  const [answerNotes, setAnswerNotes] = useState<string>("");

  // Revision editor state
  const [revisingQuestionId, setRevisingQuestionId] = useState<number | null>(null);
  const [revisionText, setRevisionText] = useState<string>("");
  const [revisionReason, setRevisionReason] = useState<string>("");

  // P9.03 Evaluation, cloud consent & self-review state
  const [providerNotice, setProviderNotice] = useState<string | null>(null);
  const [pendingCloud, setPendingCloud] = useState<{
    sessionId: number;
    sqId: number;
    info: PendingCloudApprovalInfo;
  } | null>(null);
  const [selfReviewSqId, setSelfReviewSqId] = useState<number | null>(null);
  const [selfReviewScores, setSelfReviewScores] = useState<Record<string, number>>({});
  const [selfReviewNotes, setSelfReviewNotes] = useState<string>("");

  const [loadingHistory, setLoadingHistory] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    try {
      const rows = await listMockInterviewSessions();
      setSessions(Array.isArray(rows) ? rows : []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load interview history.");
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const toggleMixedCat = (cat: QuestionCategory) => {
    setMixedCategories((prev) =>
      prev.includes(cat) ? prev.filter((c) => c !== cat) : [...prev, cat],
    );
  };

  const handleStart = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const focusTopics = focusTopicsInput
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const started = await startMockInterviewSession({
        mode,
        difficulty,
        question_count: questionCount,
        style,
        job_id: jobId ? Number(jobId) : null,
        repository_id: repositoryId ? Number(repositoryId) : null,
        focus_topics: focusTopics,
        mixed_categories: mode === "mixed_technical" ? mixedCategories : [],
        notes: sessionNotes.trim() || null,
      });
      setActiveSession(started);
      setAnswerText("");
      setAnswerNotes("");
      onChangeView("active");
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start mock interview session.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenSession = async (sessionId: number) => {
    setSubmitting(true);
    setError(null);
    try {
      const detail = await fetchMockInterviewSession(sessionId);
      setActiveSession(detail);
      setAnswerText("");
      setAnswerNotes("");
      onChangeView("active");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load interview session.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitAnswer = async () => {
    if (!activeSession || !activeSession.current_question) return;
    if (!answerText.trim()) {
      setError("Write an answer before submitting (or click Skip Question).");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const updated = await submitMockInterviewAnswer(activeSession.id, {
        session_question_id: activeSession.current_question.id,
        answer_text: answerText,
        user_notes: answerNotes.trim() || null,
        advance: true,
      });
      setActiveSession(updated);
      setAnswerText("");
      setAnswerNotes("");
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit answer.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleLifecycleAction = async (
    action: "skip" | "pause" | "resume" | "complete" | "abandon",
  ) => {
    if (!activeSession) return;
    setSubmitting(true);
    setError(null);
    try {
      let updated: MockInterviewSessionDetail;
      if (action === "skip") updated = await skipMockInterviewQuestion(activeSession.id);
      else if (action === "pause") updated = await pauseMockInterviewSession(activeSession.id);
      else if (action === "resume") updated = await resumeMockInterviewSession(activeSession.id);
      else if (action === "complete") updated = await completeMockInterviewSession(activeSession.id);
      else updated = await abandonMockInterviewSession(activeSession.id);
      setActiveSession(updated);
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} session.`);
    } finally {
      setSubmitting(false);
    }
  };

  const startRevision = (q: MockInterviewQuestionPublic) => {
    if (!q.answer) return;
    setRevisingQuestionId(q.id);
    setRevisionText(q.answer.current_answer_text);
    setRevisionReason("");
  };

  const saveRevision = async (sqId: number) => {
    if (!activeSession || !revisionText.trim()) return;
    setSubmitting(true);
    setError(null);
    try {
      const updated = await reviseMockInterviewAnswer(activeSession.id, sqId, {
        answer_text: revisionText,
        revision_reason: revisionReason.trim() || null,
      });
      setActiveSession(updated);
      setRevisingQuestionId(null);
      setRevisionText("");
      setRevisionReason("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save answer revision.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleEvaluate = async (
    sqId: number,
    evalMode: "deterministic" | "ollama" | "gemini_free",
  ) => {
    if (!activeSession) return;
    setSubmitting(true);
    setError(null);
    setProviderNotice(null);
    setPendingCloud(null);
    try {
      const res = await evaluateMockInterviewQuestion(activeSession.id, sqId, {
        mode: evalMode,
      });
      setActiveSession(res.session);
      setProviderNotice(res.provider_notice);
      if (res.status === "awaiting_approval" && res.pending_cloud_approval) {
        setPendingCloud({
          sessionId: activeSession.id,
          sqId,
          info: res.pending_cloud_approval,
        });
      }
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleApproveCloud = async () => {
    if (!pendingCloud || !pendingCloud.info.approval_token) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await approveCloudMockEvaluation(
        pendingCloud.sessionId,
        pendingCloud.sqId,
        pendingCloud.info.run_id,
        {
          approval_token: pendingCloud.info.approval_token,
          confirm_external_data_warning: true,
        },
      );
      setActiveSession(res.session);
      setProviderNotice(res.provider_notice);
      setPendingCloud(null);
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cloud approval failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevealIdeal = async (sqId: number) => {
    if (!activeSession) return;
    setSubmitting(true);
    setError(null);
    try {
      await revealIdealAnswer(activeSession.id, sqId);
      const refreshed = await fetchMockInterviewSession(activeSession.id);
      setActiveSession(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not unlock ideal answer.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleIdealUseful = async (sqId: number, useful: boolean) => {
    if (!activeSession) return;
    setSubmitting(true);
    try {
      await markIdealAnswerFeedback(activeSession.id, sqId, useful);
      const refreshed = await fetchMockInterviewSession(activeSession.id);
      setActiveSession(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record feedback.");
    } finally {
      setSubmitting(false);
    }
  };

  const openSelfReview = (cq: MockInterviewQuestionPublic) => {
    const dims = cq.evaluation?.dimension_scores ?? [];
    const initScores: Record<string, number> = {};
    for (const d of dims) {
      initScores[d.dimension_key] = d.score_0_to_5;
    }
    setSelfReviewScores(initScores);
    setSelfReviewNotes("");
    setSelfReviewSqId(cq.id);
  };

  const saveSelfReview = async (sqId: number) => {
    if (!activeSession) return;
    setSubmitting(true);
    setError(null);
    try {
      await submitMockSelfReview(activeSession.id, sqId, {
        dimension_scores: selfReviewScores,
        strengths: [],
        improvements: [],
        notes: selfReviewNotes.trim() || null,
      });
      const refreshed = await fetchMockInterviewSession(activeSession.id);
      setActiveSession(refreshed);
      setSelfReviewSqId(null);
      void loadHistory();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save self-review.");
    } finally {
      setSubmitting(false);
    }
  };

  const sourceLabel = (src: EvaluationSource): string => {
    if (src === "deterministic") return "Deterministic Rubric";
    if (src === "local_llm") return "Local Ollama Estimate";
    if (src === "cloud_llm_with_consent") return "Cloud Gemini (Consented)";
    if (src === "self_review") return "Self-Review";
    return src;
  };

  return (
    <div className="space-y-5">
      {error && <ErrorState message={error} />}

      {/* ---------------- VIEW 1: START MOCK INTERVIEW CONFIGURATION ---------------- */}
      {view === "setup" && (
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="lg:col-span-7 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
            <div>
              <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
                Configure 1-Question-at-a-Time Mock Interview
              </h2>
              <p className="mt-1 text-xs text-[var(--text-secondary)]">
                Questions are served strictly one at a time. Upcoming prompts and reference answers remain
                concealed until your response is recorded.
              </p>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-primary)]">
                Interview Mode
              </label>
              <select
                aria-label="Interview Mode"
                value={mode}
                onChange={(e) => setMode(e.target.value as InterviewMode)}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
              >
                {MODE_OPTIONS.map((m) => (
                  <option key={m.value} value={m.value}>
                    {m.label}
                  </option>
                ))}
              </select>
              <p className="mt-1 text-[11px] text-[var(--text-secondary)]">
                {MODE_OPTIONS.find((m) => m.value === mode)?.description}
              </p>
            </div>

            {mode === "mixed_technical" && (
              <div>
                <div className="text-xs font-medium text-[var(--text-primary)]">
                  Mixed Session Topics (Balanced Distribution)
                </div>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {MIXED_CATEGORY_CHOICES.map((c) => {
                    const checked = mixedCategories.includes(c.value);
                    return (
                      <label
                        key={c.value}
                        className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1 text-xs cursor-pointer ${
                          checked
                            ? "border-[var(--accent-forest)] bg-[#354C3C]/10 text-[var(--text-primary)]"
                            : "border-[var(--border-subtle)] text-[var(--text-secondary)]"
                        }`}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleMixedCat(c.value)}
                        />
                        {c.label}
                      </label>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label className="block text-xs font-medium text-[var(--text-primary)]">
                  Difficulty
                </label>
                <select
                  aria-label="Difficulty"
                  value={difficulty}
                  onChange={(e) => setDifficulty(e.target.value as DifficultyLevel)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2 text-xs"
                >
                  <option value="beginner">Beginner</option>
                  <option value="intermediate">Intermediate</option>
                  <option value="advanced">Advanced</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--text-primary)]">
                  Question Count
                </label>
                <input
                  aria-label="Question Count"
                  type="number"
                  min={1}
                  max={15}
                  value={questionCount}
                  onChange={(e) =>
                    setQuestionCount(Math.max(1, Math.min(15, Number(e.target.value) || 5)))
                  }
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--text-primary)]">
                  Interviewer Style
                </label>
                <select
                  aria-label="Interviewer Style"
                  value={style}
                  onChange={(e) => setStyle(e.target.value as InterviewStyle)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2 text-xs"
                >
                  <option value="supportive">Supportive</option>
                  <option value="professional">Professional</option>
                  <option value="challenging">Challenging</option>
                </select>
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-medium text-[var(--text-primary)]">
                  Optional Target Job Context
                </label>
                <select
                  aria-label="Target Job Context"
                  value={jobId}
                  onChange={(e) => setJobId(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2 text-xs"
                >
                  <option value="">General Preparation (All Topics)</option>
                  {jobs.map((j) => (
                    <option key={j.id} value={j.id}>
                      {j.title} ({j.company_name ?? "Unknown"})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-[var(--text-primary)]">
                  Optional Project (for Project / Mixed Mode)
                </label>
                <select
                  aria-label="Project Context"
                  value={repositoryId}
                  onChange={(e) => setRepositoryId(e.target.value)}
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-2 text-xs"
                >
                  <option value="">Not Project-Specific</option>
                  {projects.map((p) => (
                    <option key={p.repository_id} value={p.repository_id}>
                      {p.name}
                      {p.latest_deep_dive_status ? ` (DD: ${p.latest_deep_dive_status})` : " (No Deep-Dive)"}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-primary)]">
                Optional Focus Topics (comma-separated, e.g., sql, sliding window, regularization)
              </label>
              <input
                type="text"
                value={focusTopicsInput}
                onChange={(e) => setFocusTopicsInput(e.target.value)}
                placeholder="e.g., graphs, window functions, data leakage"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[var(--text-primary)]">
                Session Intent Note (optional)
              </label>
              <input
                type="text"
                value={sessionNotes}
                onChange={(e) => setSessionNotes(e.target.value)}
                placeholder="e.g., Pre-screening drill for Backend Python + SQL loop"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
              />
            </div>

            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleStart()}
              className="inline-flex items-center gap-2 rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-white disabled:opacity-60"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {submitting ? "Starting Interview..." : "Start Mock Interview"}
            </button>
          </div>

          <div className="lg:col-span-5 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <h3 className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
              Session Guarantees & Quick Resume
            </h3>
            <ul className="space-y-2 text-xs text-[var(--text-secondary)] list-disc pl-4">
              <li>
                <strong>Strict 1-question progression:</strong> Upcoming questions are withheld by the
                backend until you answer or explicitly skip the active question.
              </li>
              <li>
                <strong>Immutable original submissions:</strong> Your first submitted answer is always
                preserved alongside any later auditable revisions.
              </li>
              <li>
                <strong>Standalone ready:</strong> Technical, DSA, Python, SQL, ML, and HR modes run 100%
                offline without requiring a GitHub repository or external AI service.
              </li>
              <li>
                <strong>Job &amp; Skill-Gap alignment:</strong> Selecting a target job automatically
                prioritizes relevant requirements and Phase 8 skill gaps.
              </li>
            </ul>

            {sessions.some((s) => s.status === "in_progress" || s.status === "paused") && (
              <div className="pt-2 border-t border-[var(--border-subtle)] space-y-2">
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  Unfinished Sessions
                </div>
                {sessions
                  .filter((s) => s.status === "in_progress" || s.status === "paused")
                  .slice(0, 3)
                  .map((s) => (
                    <div
                      key={s.id}
                      className="flex items-center justify-between gap-2 rounded border border-[var(--border-subtle)] p-2.5 text-xs"
                    >
                      <div>
                        <div className="font-medium text-[var(--text-primary)]">
                          Session #{s.id} · {s.mode.replace(/_/g, " ")}
                        </div>
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          Question {s.current_question_order}/{s.actual_question_count} · {s.status}
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleOpenSession(s.id)}
                        className="rounded border border-[var(--accent-forest)] px-2.5 py-1 text-[11px] font-medium text-[var(--accent-forest)]"
                      >
                        Open
                      </button>
                    </div>
                  ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ---------------- VIEW 2: ACTIVE 1-QUESTION-AT-A-TIME RUNNER ---------------- */}
      {view === "active" && (
        <>
          {!activeSession ? (
            <EmptyState
              title="No active mock interview selected"
              description="Configure a new session or open an in-progress/completed interview from Interview History."
              actionLabel="Configure New Interview"
              onAction={() => onChangeView("setup")}
            />
          ) : (
            <div className="space-y-5">
              {/* Session Header & Lifecycle Bar */}
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                      Session #{activeSession.id} — {activeSession.mode.replace(/_/g, " ")}
                    </span>
                    <StatusBadge
                      label={activeSession.status.replace(/_/g, " ")}
                      tone={statusTone(activeSession.status)}
                    />
                    <StatusBadge label={activeSession.difficulty} tone="charcoal" />
                    <StatusBadge label={`style: ${activeSession.style}`} tone="sage" />
                  </div>
                  <div className="text-xs text-[var(--text-secondary)]">
                    Progress: Question{" "}
                    <strong>{Math.min(activeSession.current_question_order, activeSession.actual_question_count)}</strong>{" "}
                    of <strong>{activeSession.actual_question_count}</strong> ·{" "}
                    {activeSession.answered_count} answered · {activeSession.skipped_count} skipped
                    {activeSession.job_title ? ` · Job: ${activeSession.job_title}` : ""}
                    {activeSession.repository_name ? ` · Project: ${activeSession.repository_name}` : ""}
                  </div>
                </div>

                <div className="flex flex-wrap gap-2">
                  {activeSession.status === "in_progress" && (
                    <>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleLifecycleAction("pause")}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)]"
                      >
                        <PauseCircle className="h-3.5 w-3.5" />
                        Pause
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleLifecycleAction("complete")}
                        className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)]"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Finish Early
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleLifecycleAction("abandon")}
                        className="inline-flex items-center gap-1 rounded border border-[#A25C43]/40 px-2.5 py-1.5 text-xs text-[#A25C43]"
                      >
                        <XCircle className="h-3.5 w-3.5" />
                        Abandon
                      </button>
                    </>
                  )}
                  {activeSession.status === "paused" && (
                    <>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleLifecycleAction("resume")}
                        className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Resume Session
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => void handleLifecycleAction("abandon")}
                        className="inline-flex items-center gap-1 rounded border border-[#A25C43]/40 px-2.5 py-1.5 text-xs text-[#A25C43]"
                      >
                        <StopCircle className="h-3.5 w-3.5" />
                        Abandon
                      </button>
                    </>
                  )}
                  {(activeSession.status === "completed" ||
                    activeSession.status === "abandoned") && (
                    <button
                      type="button"
                      onClick={() => onChangeView("setup")}
                      className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Start Another Session
                    </button>
                  )}
                </div>
              </div>

              {/* Single Active Question Stage (STRICT 1-QUESTION VIEW) */}
              {activeSession.status === "paused" && (
                <div className="rounded-lg border border-amber-600/30 bg-amber-500/10 p-4 text-xs text-[var(--text-primary)]">
                  Session is currently <strong>paused</strong>. Click <strong>Resume Session</strong> above
                  to unlock the answer editor for Question #
                  {activeSession.current_question?.question_order ?? activeSession.current_question_order}.
                </div>
              )}

              {activeSession.current_question && activeSession.status === "in_progress" && (
                <div className="rounded-lg border-2 border-[var(--accent-forest)]/40 bg-[var(--bg-surface)] p-5 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-[var(--accent-forest)] px-2.5 py-0.5 text-xs font-semibold text-white">
                        Question {activeSession.current_question.question_order} of{" "}
                        {activeSession.actual_question_count}
                      </span>
                      <StatusBadge
                        label={activeSession.current_question.category.toUpperCase()}
                        tone="forest"
                      />
                      <StatusBadge
                        label={activeSession.current_question.topic}
                        tone="sage"
                      />
                      <StatusBadge
                        label={activeSession.current_question.difficulty}
                        tone="earth"
                      />
                    </div>
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      {editorGuidance(activeSession.current_question.expected_answer_format).badge}
                    </span>
                  </div>

                  <div className="text-sm font-medium leading-relaxed text-[var(--text-primary)] whitespace-pre-wrap">
                    {activeSession.current_question.question_text}
                  </div>

                  {activeSession.current_question.constraints_text && (
                    <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs text-[var(--text-secondary)]">
                      <strong>Constraints / Guidance:</strong>{" "}
                      {activeSession.current_question.constraints_text}
                    </div>
                  )}

                  <div className="text-[11px] italic text-[var(--text-secondary)]">
                    Interviewer Cue: {activeSession.current_question.style_cue}
                    {activeSession.current_question.selection_reason
                      ? ` · Selected via: ${activeSession.current_question.selection_reason}`
                      : ""}
                  </div>

                  {(() => {
                    const guide = editorGuidance(
                      activeSession.current_question.expected_answer_format,
                    );
                    return (
                      <div className="space-y-2.5">
                        <textarea
                          aria-label="Your Interview Answer"
                          rows={guide.isCode ? 10 : 7}
                          value={answerText}
                          onChange={(e) => setAnswerText(e.target.value)}
                          placeholder={guide.placeholder}
                          className={`w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs ${
                            guide.isCode ? "font-mono" : ""
                          }`}
                        />
                        <input
                          type="text"
                          value={answerNotes}
                          onChange={(e) => setAnswerNotes(e.target.value)}
                          placeholder="Optional self-reflection or follow-up thought notes..."
                          className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs"
                        />
                      </div>
                    );
                  })()}

                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleLifecycleAction("skip")}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)]"
                    >
                      <SkipForward className="h-3.5 w-3.5" />
                      Skip Question
                    </button>
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleSubmitAnswer()}
                      className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-white disabled:opacity-60"
                    >
                      <Send className="h-3.5 w-3.5" />
                      {submitting ? "Saving Answer..." : "Submit Answer & Continue"}
                    </button>
                  </div>
                </div>
              )}

              {providerNotice && (
                <div className="rounded border border-[var(--accent-forest)]/30 bg-[#354C3C]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
                  {providerNotice}
                </div>
              )}

              {pendingCloud && (
                <div className="rounded-lg border-2 border-amber-600/40 bg-amber-500/10 p-4 space-y-2 text-xs">
                  <div className="flex items-center gap-2 font-semibold text-[var(--text-primary)]">
                    <ShieldAlert className="h-4 w-4 text-amber-700" />
                    Explicit Cloud Privacy Approval Required (Gemini Free Tier)
                  </div>
                  <p className="text-[var(--text-secondary)]">
                    {pendingCloud.info.provider_terms_notice ??
                      "Review sanitized payload below before sending externally. Secrets and detected personal identifiers are redacted."}
                  </p>
                  <pre className="max-h-40 overflow-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 text-[11px] font-mono">
                    {JSON.stringify(pendingCloud.info.sanitized_payload, null, 2)}
                  </pre>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={() => void handleApproveCloud()}
                      className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                    >
                      Approve &amp; Evaluate with Gemini Free
                    </button>
                    <button
                      type="button"
                      onClick={() => setPendingCloud(null)}
                      className="rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs text-[var(--text-secondary)]"
                    >
                      Cancel (Keep Local)
                    </button>
                  </div>
                </div>
              )}

              {/* Answered Questions Transcript (Never exposes pending upcoming questions) */}
              {activeSession.completed_questions.length > 0 && (
                <div className="space-y-3">
                  <h3 className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                    Submitted Responses, Rubrics &amp; Ideal Answers (
                    {activeSession.completed_questions.length})
                  </h3>
                  {activeSession.completed_questions.map((cq) => (
                    <div
                      key={cq.id}
                      className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-xs font-semibold text-[var(--text-primary)]">
                            Q{cq.question_order}. {cq.topic}
                          </span>
                          <StatusBadge label={cq.category.toUpperCase()} tone="charcoal" />
                          <StatusBadge
                            label={cq.state}
                            tone={cq.state === "answered" ? "forest" : "earth"}
                          />
                          {cq.evaluation && cq.evaluation.overall_score_pct !== null && (
                            <StatusBadge
                              label={`Score: ${cq.evaluation.overall_score_pct}% (${cq.evaluation.weighted_score_0_to_5}/5)`}
                              tone={
                                cq.evaluation.overall_score_pct >= 75
                                  ? "forest"
                                  : cq.evaluation.overall_score_pct >= 55
                                    ? "sage"
                                    : "earth"
                              }
                            />
                          )}
                          {cq.evaluation && (
                            <StatusBadge
                              label={sourceLabel(cq.evaluation.evaluation_source)}
                              tone="sage"
                            />
                          )}
                        </div>
                        {cq.state === "answered" &&
                          cq.answer &&
                          activeSession.status !== "abandoned" && (
                            <button
                              type="button"
                              onClick={() => startRevision(cq)}
                              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] text-[var(--text-secondary)]"
                            >
                              <Edit3 className="h-3 w-3" />
                              Revise Answer
                            </button>
                          )}
                      </div>

                      <div className="text-xs text-[var(--text-secondary)] whitespace-pre-wrap">
                        {cq.question_text}
                      </div>

                      {cq.answer ? (
                        <div className="space-y-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
                          <div className="font-medium text-[var(--text-primary)]">
                            Submitted Answer
                            {cq.answer.revision_count > 0
                              ? ` (revised ${cq.answer.revision_count}x · original preserved)`
                              : ""}
                          </div>
                          <div className="whitespace-pre-wrap text-[var(--text-primary)] font-mono">
                            {cq.answer.current_answer_text}
                          </div>
                          {cq.answer.revision_count > 0 && (
                            <details className="text-[11px] text-[var(--text-secondary)]">
                              <summary className="cursor-pointer font-medium">
                                View Immutable Original Submission
                              </summary>
                              <div className="mt-1 whitespace-pre-wrap rounded border border-[var(--border-subtle)] p-2">
                                {cq.answer.original_answer_text}
                              </div>
                            </details>
                          )}
                        </div>
                      ) : (
                        <div className="text-xs italic text-[var(--text-secondary)]">
                          Question skipped without submitted answer.
                        </div>
                      )}

                      {/* P9.03 Evaluation & Post-Submission Ideal Answer Controls */}
                      {cq.state === "answered" && cq.evaluation && (
                        <div className="space-y-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
                          <div className="text-[11px] text-[var(--text-secondary)]">
                            <strong>Disclosure:</strong> {cq.evaluation.is_estimate_disclaimer}
                          </div>

                          {/* Dimension Score Grid */}
                          <div className="grid gap-2 sm:grid-cols-2">
                            {cq.evaluation.dimension_scores.map((dim) => (
                              <div
                                key={dim.dimension_key}
                                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 space-y-0.5"
                              >
                                <div className="flex items-center justify-between gap-2 font-medium text-[var(--text-primary)]">
                                  <span>{dim.label}</span>
                                  <span>
                                    {dim.score_0_to_5}/5 (w={Math.round(dim.weight * 100)}%)
                                  </span>
                                </div>
                                <div className="text-[11px] text-[var(--text-secondary)]">
                                  {dim.rationale}
                                </div>
                              </div>
                            ))}
                          </div>

                          {/* Strengths / Missing Concepts / Improvements */}
                          <div className="grid gap-2 sm:grid-cols-2">
                            {cq.evaluation.strengths.length > 0 && (
                              <div className="space-y-1">
                                <div className="font-semibold text-[var(--text-primary)]">
                                  Strengths
                                </div>
                                <ul className="list-disc pl-4 text-[11px] text-[var(--text-secondary)]">
                                  {cq.evaluation.strengths.map((s) => (
                                    <li key={s}>{s}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                            {cq.evaluation.missing_concepts.length > 0 && (
                              <div className="space-y-1">
                                <div className="font-semibold text-[#A25C43]">
                                  Missing Key Concepts
                                </div>
                                <ul className="list-disc pl-4 text-[11px] text-[var(--text-secondary)]">
                                  {cq.evaluation.missing_concepts.map((m) => (
                                    <li key={m}>{m}</li>
                                  ))}
                                </ul>
                              </div>
                            )}
                          </div>

                          {cq.evaluation.misconceptions.length > 0 && (
                            <div className="rounded border border-[#A25C43]/30 bg-[#A25C43]/5 p-2 text-[11px] text-[#A25C43]">
                              <strong>Detected Pitfalls / Misconceptions:</strong>{" "}
                              {cq.evaluation.misconceptions.join(" · ")}
                            </div>
                          )}

                          {cq.evaluation.improvements.length > 0 && (
                            <div className="text-[11px] text-[var(--text-secondary)]">
                              <strong>Actionable Improvements:</strong>{" "}
                              {cq.evaluation.improvements.join(" | ")}
                            </div>
                          )}

                          {cq.evaluation.better_structure_hint && (
                            <div className="text-[11px] text-[var(--text-secondary)]">
                              <strong>Recommended Answer Structure:</strong>{" "}
                              {cq.evaluation.better_structure_hint}
                            </div>
                          )}

                          {/* Multi-Provider & Ideal Reveal Toolbar */}
                          <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[var(--border-subtle)]">
                            {!cq.evaluation.reference_revealed && (
                              <button
                                type="button"
                                disabled={submitting}
                                onClick={() => void handleRevealIdeal(cq.id)}
                                className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1 text-[11px] font-medium text-white"
                              >
                                <Eye className="h-3 w-3" />
                                Reveal Ideal Answer &amp; Breakdown
                              </button>
                            )}
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void handleEvaluate(cq.id, "ollama")}
                              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                            >
                              Analyze with Local Ollama
                            </button>
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void handleEvaluate(cq.id, "gemini_free")}
                              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                            >
                              Request Cloud Gemini (Consent)
                            </button>
                            <button
                              type="button"
                              onClick={() => openSelfReview(cq)}
                              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                            >
                              Self-Review Score
                            </button>
                          </div>

                          {/* Self-Review Inline Form */}
                          {selfReviewSqId === cq.id && (
                            <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--bg-surface)] p-3 space-y-2">
                              <div className="font-medium text-[var(--text-primary)]">
                                Record Candidate Self-Evaluation (Stored distinctly as self_review)
                              </div>
                              <div className="grid gap-2 sm:grid-cols-2">
                                {cq.evaluation.dimension_scores.map((d) => (
                                  <label
                                    key={d.dimension_key}
                                    className="flex items-center justify-between gap-2 text-[11px]"
                                  >
                                    <span>{d.label}</span>
                                    <input
                                      type="number"
                                      min={0}
                                      max={5}
                                      step={0.5}
                                      value={selfReviewScores[d.dimension_key] ?? d.score_0_to_5}
                                      onChange={(e) =>
                                        setSelfReviewScores((prev) => ({
                                          ...prev,
                                          [d.dimension_key]: Number(e.target.value),
                                        }))
                                      }
                                      className="w-16 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-0.5 text-xs"
                                    />
                                  </label>
                                ))}
                              </div>
                              <input
                                type="text"
                                value={selfReviewNotes}
                                onChange={(e) => setSelfReviewNotes(e.target.value)}
                                placeholder="Self-reflection note comparing your answer against key concepts..."
                                className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
                              />
                              <div className="flex gap-2">
                                <button
                                  type="button"
                                  onClick={() => void saveSelfReview(cq.id)}
                                  className="rounded bg-[var(--accent-forest)] px-3 py-1 text-[11px] font-medium text-white"
                                >
                                  Save Self-Review
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setSelfReviewSqId(null)}
                                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)]"
                                >
                                  Cancel
                                </button>
                              </div>
                            </div>
                          )}

                          {/* Post-Submission Ideal Answer Reveal Card */}
                          {cq.evaluation.reference_revealed && cq.evaluation.revealed_reference && (
                            <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--bg-surface)] p-3 space-y-2">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="font-semibold text-[var(--text-primary)]">
                                  Ideal Reference Walkthrough (Unlocked Post-Submission)
                                </div>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => void handleIdealUseful(cq.id, true)}
                                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] ${
                                      cq.evaluation.reference_useful === true
                                        ? "border-[var(--accent-forest)] bg-[#354C3C]/10"
                                        : "border-[var(--border-subtle)]"
                                    }`}
                                  >
                                    <ThumbsUp className="h-3 w-3" />
                                    Helpful
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => void handleIdealUseful(cq.id, false)}
                                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] ${
                                      cq.evaluation.reference_useful === false
                                        ? "border-[#A25C43] bg-[#A25C43]/10"
                                        : "border-[var(--border-subtle)]"
                                    }`}
                                  >
                                    <ThumbsDown className="h-3 w-3" />
                                    Unclear
                                  </button>
                                </div>
                              </div>

                              {cq.evaluation.revealed_reference.truthfulness_note && (
                                <div className="rounded bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-[var(--text-primary)]">
                                  {cq.evaluation.revealed_reference.truthfulness_note}
                                </div>
                              )}

                              {cq.evaluation.revealed_reference.summary && (
                                <div className="text-xs text-[var(--text-primary)] whitespace-pre-wrap">
                                  {cq.evaluation.revealed_reference.summary}
                                </div>
                              )}

                              {cq.evaluation.revealed_reference.structure.length > 0 && (
                                <ul className="list-disc pl-4 text-[11px] text-[var(--text-secondary)]">
                                  {cq.evaluation.revealed_reference.structure.map((st) => (
                                    <li key={st}>{st}</li>
                                  ))}
                                </ul>
                              )}

                              {cq.evaluation.revealed_reference.reference_code && (
                                <pre className="overflow-x-auto rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[11px] font-mono text-[var(--text-primary)]">
                                  {cq.evaluation.revealed_reference.reference_code}
                                </pre>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {revisingQuestionId === cq.id && (
                        <div className="space-y-2 rounded border border-[var(--accent-forest)]/40 bg-[var(--bg-canvas)] p-3">
                          <div className="text-xs font-medium text-[var(--text-primary)]">
                            Record Auditable Revision (Original submission stays immutable)
                          </div>
                          <textarea
                            rows={5}
                            value={revisionText}
                            onChange={(e) => setRevisionText(e.target.value)}
                            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 text-xs font-mono"
                          />
                          <input
                            type="text"
                            value={revisionReason}
                            onChange={(e) => setRevisionReason(e.target.value)}
                            placeholder="Optional revision note (e.g., clarified O(n) edge case)..."
                            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs"
                          />
                          <div className="flex gap-2">
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => void saveRevision(cq.id)}
                              className="rounded bg-[var(--accent-forest)] px-3 py-1 text-xs font-medium text-white"
                            >
                              Save Revision
                            </button>
                            <button
                              type="button"
                              onClick={() => setRevisingQuestionId(null)}
                              className="rounded border border-[var(--border-subtle)] px-3 py-1 text-xs text-[var(--text-secondary)]"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}

      {/* ---------------- VIEW 3: INTERVIEW HISTORY ---------------- */}
      {view === "history" && (
        <div className="space-y-3">
          {loadingHistory ? (
            <LoadingState message="Loading mock interview history..." />
          ) : sessions.length === 0 ? (
            <EmptyState
              title="No mock interview sessions recorded yet"
              description="Start your first 1-question-at-a-time mock interview to track answers across technical, DSA, Python, SQL, ML, HR, and Project modes."
              actionLabel="Start First Session"
              onAction={() => onChangeView("setup")}
            />
          ) : (
            <div className="space-y-2.5">
              {sessions.map((s) => (
                <div
                  key={s.id}
                  className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <History className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
                      <span className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                        Session #{s.id} · {s.mode.replace(/_/g, " ")}
                      </span>
                      <StatusBadge label={s.status} tone={statusTone(s.status)} />
                      <StatusBadge label={s.difficulty} tone="charcoal" />
                      {s.avg_score_pct !== undefined && s.avg_score_pct !== null && (
                        <StatusBadge
                          label={`Avg: ${s.avg_score_pct}%`}
                          tone={s.avg_score_pct >= 75 ? "forest" : s.avg_score_pct >= 55 ? "sage" : "earth"}
                        />
                      )}
                    </div>
                    <div className="text-xs text-[var(--text-secondary)]">
                      {s.answered_count}/{s.actual_question_count} answered · {s.skipped_count} skipped ·
                      Style: {s.style}
                      {s.job_title ? ` · Job: ${s.job_title}` : ""}
                      {s.repository_name ? ` · Repo: ${s.repository_name}` : ""}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleOpenSession(s.id)}
                    className="rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
                  >
                    {s.status === "in_progress" || s.status === "paused"
                      ? "Resume / Continue"
                      : "Review Session"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
