import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Briefcase,
  CheckCircle2,
  ExternalLink,
  Gauge,
  Pencil,
  Plus,
  RefreshCw,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import {
  createApplication,
  fetchApplications,
  type ApplicationItem,
  type ApplicationState,
} from "../api/applications";
import {
  evaluateJobEligibility,
  fetchJobEligibility,
  type EligibilityBundle,
  type EligibilityItemStatus,
  type EligibilityOverallStatus,
} from "../api/eligibility";
import { fetchJobDetail, type JobDetail } from "../api/jobs";
import {
  evaluateJobFit,
  fetchJobFit,
  type FitBundle,
  type PriorityRecommendation,
} from "../api/scoring";
import {
  createRequirement,
  deleteRequirement,
  extractJobRequirements,
  fetchJobRequirements,
  SUBCATEGORIES_BY_GROUP,
  updateRequirement,
  type CategoryGroup,
  type JobRequirement,
  type JobRequirementsBundle,
  type RequirementClassification,
} from "../api/requirements";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { JobLearningTracksPanel } from "../components/JobLearningTracksPanel";
import { MetricCard } from "../components/MetricCard";
import { ProjectRankingPanel } from "../components/ProjectRankingPanel";
import { ResumeIntelligencePanel } from "../components/ResumeIntelligencePanel";
import { ResumeTailoringPanel } from "../components/ResumeTailoringPanel";
import { CoverLetterPanel } from "../components/CoverLetterPanel";
import { FormAnalyzerPanel } from "../components/FormAnalyzerPanel";
import { AutofillRunnerPanel } from "../components/AutofillRunnerPanel";
import { SubmissionVerificationPanel } from "../components/SubmissionVerificationPanel";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

function classificationBadge(cls: RequirementClassification): {
  label: string;
  tone: "forest" | "sage" | "earth" | "charcoal";
} {
  if (cls === "mandatory") return { label: "Mandatory", tone: "forest" };
  if (cls === "preferred") return { label: "Preferred", tone: "sage" };
  if (cls === "optional") return { label: "Optional", tone: "charcoal" };
  return { label: "Needs Review", tone: "earth" };
}

function eligibilityOverallClasses(status: EligibilityOverallStatus): {
  label: string;
  cls: string;
} {
  if (status === "eligible") {
    return {
      label: "ELIGIBLE",
      cls: "border-emerald-700/40 bg-emerald-700/12 text-emerald-800 dark:text-emerald-300",
    };
  }
  if (status === "ineligible") {
    return {
      label: "INELIGIBLE",
      cls: "border-red-700/40 bg-red-700/12 text-red-700 dark:text-red-300",
    };
  }
  if (status === "needs_review") {
    return {
      label: "NEEDS REVIEW",
      cls: "border-amber-600/45 bg-amber-500/15 text-amber-800 dark:text-amber-300",
    };
  }
  return {
    label: "UNKNOWN",
    cls: "border-zinc-500/40 bg-zinc-500/12 text-zinc-700 dark:text-zinc-300",
  };
}

function eligibilityItemBadge(status: EligibilityItemStatus): {
  label: string;
  cls: string;
} {
  if (status === "pass") {
    return {
      label: "PASS",
      cls: "border-emerald-700/35 bg-emerald-700/12 text-emerald-800 dark:text-emerald-300",
    };
  }
  if (status === "fail") {
    return {
      label: "FAIL",
      cls: "border-red-700/40 bg-red-700/12 text-red-700 dark:text-red-300",
    };
  }
  if (status === "unknown") {
    return {
      label: "UNKNOWN / REVIEW",
      cls: "border-amber-600/45 bg-amber-500/15 text-amber-800 dark:text-amber-300",
    };
  }
  return {
    label: "NOT APPLICABLE",
    cls: "border-zinc-500/35 bg-zinc-500/10 text-zinc-600 dark:text-zinc-400",
  };
}

function priorityBadgeProps(priority: PriorityRecommendation): {
  label: string;
  tone: "forest" | "sage" | "earth" | "charcoal";
} {
  if (priority === "high_priority") return { label: "High Priority", tone: "forest" };
  if (priority === "medium_priority") return { label: "Medium Priority", tone: "sage" };
  if (priority === "review_required") return { label: "Review Required", tone: "earth" };
  return { label: "Low Priority", tone: "charcoal" };
}

interface ReqFormState {
  category_group: CategoryGroup;
  subcategory: string;
  classification: RequirementClassification;
  display_label: string;
  value_text: string;
  value_numeric: string;
  value_unit_or_scale: string;
  source_excerpt: string;
  notes: string;
}

function emptyReqForm(): ReqFormState {
  return {
    category_group: "technical",
    subcategory: "language",
    classification: "mandatory",
    display_label: "",
    value_text: "",
    value_numeric: "",
    value_unit_or_scale: "",
    source_excerpt: "",
    notes: "",
  };
}

function reqToForm(req: JobRequirement): ReqFormState {
  return {
    category_group: req.category_group,
    subcategory: req.subcategory,
    classification: req.classification,
    display_label: req.display_label,
    value_text: req.value_text ?? "",
    value_numeric:
      req.value_numeric !== null && req.value_numeric !== undefined
        ? String(req.value_numeric)
        : "",
    value_unit_or_scale: req.value_unit_or_scale ?? "",
    source_excerpt: req.source_excerpt ?? "",
    notes: req.notes ?? "",
  };
}

export function JobDetailPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const numericJobId = Number(jobId);

  const [job, setJob] = useState<JobDetail | null>(null);
  const [reqBundle, setReqBundle] = useState<JobRequirementsBundle | null>(null);
  const [eligBundle, setEligBundle] = useState<EligibilityBundle | null>(null);
  const [evaluatingElig, setEvaluatingElig] = useState(false);
  const [fitBundle, setFitBundle] = useState<FitBundle | null>(null);
  const [evaluatingFit, setEvaluatingFit] = useState(false);
  const [applications, setApplications] = useState<ApplicationItem[]>([]);
  const [initialAppState, setInitialAppState] = useState<ApplicationState>("shortlisted");
  const [creatingApp, setCreatingApp] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Requirement filters
  const [classFilter, setClassFilter] = useState<RequirementClassification | "">("");
  const [groupFilter, setGroupFilter] = useState<CategoryGroup | "">("");

  // Add/Edit requirement form
  const [showReqForm, setShowReqForm] = useState(false);
  const [editingReqId, setEditingReqId] = useState<number | null>(null);
  const [reqForm, setReqForm] = useState<ReqFormState>(emptyReqForm);
  const [savingReq, setSavingReq] = useState(false);
  const [extracting, setExtracting] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<JobRequirement | null>(null);

  const loadAll = useCallback(async () => {
    if (!Number.isFinite(numericJobId) || numericJobId <= 0) {
      setError("Invalid job identifier.");
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [jobData, bundle, eligData, fitData, appList] = await Promise.all([
        fetchJobDetail(numericJobId),
        fetchJobRequirements(numericJobId, {
          classification: classFilter,
          category_group: groupFilter,
        }),
        fetchJobEligibility(numericJobId).catch(() => null),
        fetchJobFit(numericJobId).catch(() => null),
        fetchApplications({ job_id: numericJobId }).catch(() => []),
      ]);
      setJob(jobData);
      setReqBundle(bundle);
      setEligBundle(eligData);
      setFitBundle(fitData);
      setApplications(appList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load job workbench.");
    } finally {
      setLoading(false);
    }
  }, [numericJobId, classFilter, groupFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleExtract = async () => {
    setExtracting(true);
    setFeedback(null);
    try {
      await extractJobRequirements(numericJobId, true);
      setFeedback({
        kind: "ok",
        text: "Re-extracted unconfirmed requirements while preserving your confirmed edits and original JD.",
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Extraction failed.",
      });
    } finally {
      setExtracting(false);
    }
  };

  const handleEvaluateEligibility = async () => {
    setEvaluatingElig(true);
    setFeedback(null);
    try {
      const report = await evaluateJobEligibility(numericJobId);
      setFeedback({
        kind: "ok",
        text: `Deterministic eligibility check completed: ${report.overall_status.toUpperCase()} (${report.passed_count} pass, ${report.failed_count} fail, ${report.unknown_count} unknown/review).`,
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Eligibility check failed.",
      });
    } finally {
      setEvaluatingElig(false);
    }
  };

  const handleEvaluateFit = async () => {
    setEvaluatingFit(true);
    setFeedback(null);
    try {
      const report = await evaluateJobFit(numericJobId);
      setFeedback({
        kind: "ok",
        text: `Job Fit Score calculated: ${report.fit_score}/100 (coverage ${report.data_confidence_pct}%, eligibility: ${report.eligibility_status_snapshot.toUpperCase()}).`,
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Job Fit scoring failed.",
      });
    } finally {
      setEvaluatingFit(false);
    }
  };

  const handleCreateApplication = async (allowNewAttempt = false) => {
    setCreatingApp(true);
    setFeedback(null);
    try {
      const created = await createApplication({
        job_id: numericJobId,
        initial_status: initialAppState,
        application_url: job?.canonical_url ?? null,
        allow_new_attempt: allowNewAttempt,
      });
      setFeedback({
        kind: "ok",
        text: `Application #${created.attempt_number} created in ${created.status_label} state.`,
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to create application.",
      });
    } finally {
      setCreatingApp(false);
    }
  };

  const openAddForm = () => {
    setEditingReqId(null);
    setReqForm(emptyReqForm());
    setShowReqForm(true);
    setFeedback(null);
  };

  const openEditForm = (req: JobRequirement) => {
    setEditingReqId(req.id);
    setReqForm(reqToForm(req));
    setShowReqForm(true);
    setFeedback(null);
  };

  const handleSaveReq = async (e: FormEvent) => {
    e.preventDefault();
    setSavingReq(true);
    setFeedback(null);
    const numVal = reqForm.value_numeric.trim() ? Number.parseFloat(reqForm.value_numeric) : null;
    try {
      if (editingReqId === null) {
        await createRequirement(numericJobId, {
          category_group: reqForm.category_group,
          subcategory: reqForm.subcategory,
          classification: reqForm.classification,
          display_label: reqForm.display_label.trim(),
          value_text: reqForm.value_text.trim() || null,
          value_numeric: Number.isFinite(numVal) ? numVal : null,
          value_unit_or_scale: reqForm.value_unit_or_scale.trim() || null,
          source_excerpt: reqForm.source_excerpt.trim() || null,
          notes: reqForm.notes.trim() || null,
        });
        setFeedback({ kind: "ok", text: "Added structured requirement cleanly." });
      } else {
        await updateRequirement(numericJobId, editingReqId, {
          category_group: reqForm.category_group,
          subcategory: reqForm.subcategory,
          classification: reqForm.classification,
          display_label: reqForm.display_label.trim(),
          value_text: reqForm.value_text.trim() || null,
          value_numeric: Number.isFinite(numVal) ? numVal : null,
          value_unit_or_scale: reqForm.value_unit_or_scale.trim() || null,
          user_confirmed: true,
          notes: reqForm.notes.trim() || null,
        });
        setFeedback({ kind: "ok", text: "Requirement updated and confirmed." });
      }
      setShowReqForm(false);
      setEditingReqId(null);
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save requirement.",
      });
    } finally {
      setSavingReq(false);
    }
  };

  const handleQuickConfirm = async (req: JobRequirement) => {
    try {
      await updateRequirement(numericJobId, req.id, { user_confirmed: !req.user_confirmed });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to update confirmation.",
      });
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const reqId = deleteTarget.id;
    setDeleteTarget(null);
    try {
      await deleteRequirement(numericJobId, reqId);
      setFeedback({
        kind: "ok",
        text: "Removed requirement (original job description untouched).",
      });
      await loadAll();
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete requirement.",
      });
    }
  };

  if (loading) return <LoadingState message="Loading Job Workbench..." />;
  if (error || !job) {
    return (
      <ErrorState
        title="Job Workbench Unavailable"
        message={error ?? "Job record not found."}
        onRetry={() => void loadAll()}
      />
    );
  }

  const summary = reqBundle?.summary ?? {
    total: 0,
    mandatory: 0,
    preferred: 0,
    optional: 0,
    needs_review: 0,
    confirmed: 0,
    by_group: { technical: 0, educational: 0, experience: 0, other: 0 },
  };
  const requirements = reqBundle?.requirements ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <Link
            to="/jobs"
            className="inline-flex items-center gap-1 text-xs font-medium text-[var(--text-secondary)] hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Job Discovery
          </Link>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            {job.title}
          </h1>
          <p className="text-sm text-[var(--text-secondary)]">
            {job.company_name}
            {job.location ? ` · ${job.location}` : ""} · {job.work_mode} ·{" "}
            {job.employment_type.replace("_", " ")}
          </p>
          {((job.source_links && job.source_links.length > 0) || job.sources.length > 0) && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <span className="text-[var(--text-secondary)]">Sources:</span>
              {job.source_links && job.source_links.length > 0
                ? job.source_links.map((sl) => (
                    <a
                      key={`${sl.source_provider}-${sl.external_job_id}`}
                      href={sl.apply_url ?? sl.source_job_url ?? sl.attribution_url ?? "#"}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] text-[var(--text-primary)] hover:underline"
                    >
                      {sl.attribution_text ?? sl.source_provider} ({sl.external_job_id})
                      <ExternalLink className="h-2.5 w-2.5" />
                    </a>
                  ))
                : job.sources.map((s) => (
                    <span
                      key={s.id}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
                    >
                      {s.source_name}
                    </span>
                  ))}
            </div>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {job.primary_apply_url && (
            <a
              href={job.primary_apply_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded bg-[#354C3C]/15 border border-[#354C3C]/35 px-3 py-1.5 text-xs font-medium text-[#354C3C] hover:bg-[#354C3C]/22"
            >
              Apply via Source <ExternalLink className="h-3 w-3" />
            </a>
          )}
          {job.canonical_url && job.canonical_url !== job.primary_apply_url && (
            <a
              href={job.canonical_url}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
            >
              Posting URL <ExternalLink className="h-3 w-3" />
            </a>
          )}
          <button
            type="button"
            disabled={extracting}
            onClick={() => void handleExtract()}
            className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)] disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${extracting ? "animate-spin" : ""}`} />
            Re-extract Unconfirmed
          </button>
          <button
            type="button"
            onClick={openAddForm}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Requirement
          </button>
          <Link
            to="/learning"
            className="inline-flex items-center gap-1.5 rounded border border-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[var(--accent-forest)]"
          >
            Cross-Job Skill Gaps &amp; Tracks
          </Link>
        </div>
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-md border px-4 py-2.5 text-sm ${
            feedback.kind === "ok"
              ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
              : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      {/* Metrics Strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          title="Total Requirements"
          value={String(summary.total)}
          subtitle={`${summary.confirmed} user-confirmed`}
        />
        <MetricCard
          title="Mandatory"
          value={String(summary.mandatory)}
          badge={<StatusBadge label="Required" tone="forest" />}
        />
        <MetricCard
          title="Preferred / Optional"
          value={String(summary.preferred + summary.optional)}
          badge={<StatusBadge label="Bonus" tone="sage" />}
        />
        <MetricCard
          title="Needs Review"
          value={String(summary.needs_review)}
          subtitle="Ambiguous or unconfirmed phrasing"
          badge={<StatusBadge label="Review" tone="earth" />}
        />
      </div>

      {/* Deterministic Eligibility Report */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Deterministic Eligibility Evaluation
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Rule-based check against your Profile, Education, and Skills Matrix. Missing
              fields remain Unknown rather than causing false rejection.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {eligBundle?.latest && (
              <span
                className={`inline-flex items-center rounded-md border px-2.5 py-1 text-xs font-semibold ${
                  eligibilityOverallClasses(eligBundle.latest.overall_status).cls
                }`}
              >
                {eligibilityOverallClasses(eligBundle.latest.overall_status).label}
              </span>
            )}
            <button
              type="button"
              disabled={evaluatingElig}
              onClick={() => void handleEvaluateEligibility()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              {evaluatingElig
                ? "Evaluating..."
                : eligBundle?.latest
                  ? "Recalculate Eligibility"
                  : "Run Eligibility Check"}
            </button>
          </div>
        </div>

        {!eligBundle?.latest ? (
          <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
            No eligibility check recorded yet. Review structured requirements below, then click{" "}
            <strong>Run Eligibility Check</strong>.
          </p>
        ) : (
          <div className="space-y-3">
            {eligBundle.latest.is_stale && (
              <div className="rounded border border-amber-600/45 bg-amber-500/15 px-3 py-2 text-xs text-amber-800 dark:text-amber-300">
                Your Candidate Profile or Job Requirements changed after this evaluation (
                {eligBundle.latest.evaluated_at.slice(0, 10)}). Click{" "}
                <strong>Recalculate Eligibility</strong> to create a fresh snapshot.
              </div>
            )}

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded border border-emerald-700/30 bg-emerald-700/10 px-3 py-2">
                <span className="font-semibold text-emerald-800 dark:text-emerald-300">
                  Passed: {eligBundle.latest.passed_count}
                </span>
              </div>
              <div className="rounded border border-red-700/30 bg-red-700/10 px-3 py-2">
                <span className="font-semibold text-red-700 dark:text-red-300">
                  Definite Fail: {eligBundle.latest.failed_count}
                </span>
              </div>
              <div className="rounded border border-amber-600/35 bg-amber-500/12 px-3 py-2">
                <span className="font-semibold text-amber-800 dark:text-amber-300">
                  Unknown / Review: {eligBundle.latest.unknown_count}
                </span>
              </div>
              <div className="rounded border border-zinc-500/30 bg-zinc-500/10 px-3 py-2">
                <span className="font-semibold text-zinc-700 dark:text-zinc-300">
                  Non-Mandatory / N/A: {eligBundle.latest.not_applicable_count}
                </span>
              </div>
            </div>

            {eligBundle.latest.missing_profile_fields.length > 0 && (
              <p className="text-xs text-[var(--text-secondary)]">
                <strong>Missing candidate fields (not treated as fail):</strong>{" "}
                {eligBundle.latest.missing_profile_fields.join(", ")}
              </p>
            )}

            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {eligBundle.latest.items.map((item) => {
                const st = eligibilityItemBadge(item.item_status);
                return (
                  <div
                    key={item.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        [{item.category.toUpperCase()}] {item.criterion_label}
                      </span>
                      <span
                        className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold ${st.cls}`}
                      >
                        {st.label}
                      </span>
                    </div>
                    <p className="text-[var(--text-secondary)]">{item.reason}</p>
                    {item.action_required && (
                      <p className="text-amber-800 dark:text-amber-300">
                        Action: {item.action_required}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            {eligBundle.history.length > 1 && (
              <p className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                Audit history: {eligBundle.history.length} saved eligibility evaluations (rule{" "}
                {eligBundle.latest.rule_version}).
              </p>
            )}
          </div>
        )}
      </section>

      {/* Explainable Job-Fit Score Section (Kept Strictly Separate From Eligibility) */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Explainable Job-Fit Score &amp; Readiness
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Deterministic weighted alignment across technical skills, verified evidence, and
              preferences — kept separate from mandatory Eligibility.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {fitBundle?.latest && (
              <StatusBadge
                label={priorityBadgeProps(fitBundle.latest.priority_recommendation).label}
                tone={priorityBadgeProps(fitBundle.latest.priority_recommendation).tone}
              />
            )}
            <button
              type="button"
              disabled={evaluatingFit}
              onClick={() => void handleEvaluateFit()}
              className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              <Gauge className="h-3.5 w-3.5" />
              {evaluatingFit
                ? "Scoring..."
                : fitBundle?.latest
                  ? "Recalculate Fit Score"
                  : "Calculate Fit Score"}
            </button>
          </div>
        </div>

        {!fitBundle?.latest ? (
          <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
            No Job Fit Score calculated yet. Click <strong>Calculate Fit Score</strong> to inspect
            traceable <code>+/-</code> factor contributions and data coverage.
          </p>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <MetricCard
                title="Eligibility Status"
                value={eligibilityOverallClasses(fitBundle.latest.eligibility_status_snapshot).label}
                subtitle="Independent mandatory gate"
              />
              <MetricCard
                title="Job Fit Score"
                value={`${fitBundle.latest.fit_score} / 100`}
                subtitle={`${fitBundle.latest.raw_earned_points} / ${fitBundle.latest.evaluated_max_points} pts (${fitBundle.latest.formula_version})`}
              />
              <MetricCard
                title="Data Confidence"
                value={`${fitBundle.latest.data_confidence_pct}%`}
                subtitle={fitBundle.latest.priority_reason}
              />
            </div>

            <div className="space-y-2">
              {fitBundle.latest.factors.map((factor) => {
                const signColor = factor.is_unknown
                  ? "text-zinc-600 dark:text-zinc-400"
                  : factor.polarity === "positive"
                    ? "text-emerald-800 dark:text-emerald-300"
                    : "text-[#754B39]";
                const prefix = factor.is_unknown
                  ? "?"
                  : factor.polarity === "positive"
                    ? "+"
                    : "-";
                return (
                  <div
                    key={factor.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className={`font-semibold ${signColor}`}>
                        [{prefix}] {factor.factor_label}
                      </span>
                      <span className="font-mono-tabular text-[var(--text-primary)]">
                        {factor.is_unknown
                          ? `Unknown (0 / ${factor.max_weight} wt excluded)`
                          : `+${factor.normalized_contribution}% norm (${factor.earned_points} / ${factor.max_weight} pts)`}
                      </span>
                    </div>
                    <p className="text-[var(--text-secondary)]">{factor.explanation}</p>
                    {factor.supporting_evidence.length > 0 && (
                      <p className="text-[11px] text-[#354C3C]">
                        Evidence: {factor.supporting_evidence.join(" · ")}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

            <p className="text-[11px] text-[var(--text-secondary)]">
              {fitBundle.latest.disclaimer_note}
            </p>
          </div>
        )}
      </section>

      {/* Application Lifecycle Panel */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)] flex items-center gap-2">
              <Briefcase className="h-4 w-4 text-[#354C3C]" />
              Application Lifecycle
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Saved jobs remain independent until you explicitly start a tracked application.
            </p>
          </div>
          <Link
            to="/applications"
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
          >
            Open Application Tracker
          </Link>
        </div>

        {applications.length === 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs">
            <span className="font-medium text-[var(--text-primary)]">
              Saved Job — Not Yet Tracked as an Application
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Initial Application State"
                value={initialAppState}
                onChange={(e) => setInitialAppState(e.target.value as ApplicationState)}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-primary)]"
              >
                <option value="discovered">Discovered</option>
                <option value="shortlisted">Shortlisted</option>
                <option value="preparing">Preparing</option>
                <option value="ready_to_apply">Ready to Apply</option>
                <option value="applied">Applied</option>
              </select>
              <button
                type="button"
                disabled={creatingApp}
                onClick={() => void handleCreateApplication(false)}
                className="inline-flex items-center gap-1 rounded bg-[#354C3C] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
              >
                {creatingApp ? "Starting..." : "Start Application"}
              </button>
            </div>
          </div>
        ) : (
          <div className="space-y-2">
            {applications.map((appItem) => (
              <div
                key={appItem.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2.5 text-xs"
              >
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-[var(--text-primary)]">
                      Attempt #{appItem.attempt_number}
                    </span>
                    <StatusBadge
                      label={appItem.status_label}
                      tone={appItem.is_terminal ? "earth" : "forest"}
                    />
                    {appItem.outcome_disposition !== "none" && (
                      <StatusBadge
                        label={appItem.outcome_disposition.replace("_", " ")}
                        tone="sage"
                      />
                    )}
                  </div>
                  <p className="text-[var(--text-secondary)]">
                    Last activity: {appItem.last_activity_at.slice(0, 10)}
                    {appItem.next_action ? ` · Next: ${appItem.next_action}` : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {appItem.is_terminal && appItem.id === applications[0]?.id && (
                    <button
                      type="button"
                      disabled={creatingApp}
                      onClick={() => void handleCreateApplication(true)}
                      className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
                    >
                      Start Re-application
                    </button>
                  )}
                  <Link
                    to="/applications"
                    className="rounded bg-[#354C3C] px-2.5 py-1 text-[11px] font-medium text-[#E9E2D0]"
                  >
                    Manage in Tracker
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Add/Edit Requirement Modal Card */}
      {showReqForm && (
        <form
          onSubmit={handleSaveReq}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              {editingReqId === null ? "Add Structured Requirement" : "Edit Requirement"}
            </h2>
            <button
              type="button"
              onClick={() => setShowReqForm(false)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Category Group *
              <select
                value={reqForm.category_group}
                onChange={(e) => {
                  const grp = e.target.value as CategoryGroup;
                  setReqForm((prev) => ({
                    ...prev,
                    category_group: grp,
                    subcategory: SUBCATEGORIES_BY_GROUP[grp][0].value,
                  }));
                }}
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="technical">Technical</option>
                <option value="educational">Educational</option>
                <option value="experience">Experience</option>
                <option value="other">Other</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Subcategory *
              <select
                value={reqForm.subcategory}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, subcategory: e.target.value }))
                }
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                {SUBCATEGORIES_BY_GROUP[reqForm.category_group].map((sub) => (
                  <option key={sub.value} value={sub.value}>
                    {sub.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Classification *
              <select
                value={reqForm.classification}
                onChange={(e) =>
                  setReqForm((prev) => ({
                    ...prev,
                    classification: e.target.value as RequirementClassification,
                  }))
                }
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="mandatory">Mandatory</option>
                <option value="preferred">Preferred</option>
                <option value="optional">Optional</option>
                <option value="needs_review">Needs Review</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)] md:col-span-2">
              Requirement Label *
              <input
                type="text"
                required
                value={reqForm.display_label}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, display_label: e.target.value }))
                }
                placeholder="e.g., Python, Minimum CGPA 7.0/10, 2027 Batch"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Value / Text
              <input
                type="text"
                value={reqForm.value_text}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, value_text: e.target.value }))
                }
                placeholder="e.g., 7.0, 2027, CS/IT"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Numeric Threshold
              <input
                type="number"
                step="0.01"
                value={reqForm.value_numeric}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, value_numeric: e.target.value }))
                }
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Scale / Unit
              <input
                type="text"
                value={reqForm.value_unit_or_scale}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, value_unit_or_scale: e.target.value }))
                }
                placeholder="e.g., 10.0, years"
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Source Excerpt
              <input
                type="text"
                value={reqForm.source_excerpt}
                onChange={(e) =>
                  setReqForm((prev) => ({ ...prev, source_excerpt: e.target.value }))
                }
                className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
          </div>
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Notes
            <input
              type="text"
              value={reqForm.notes}
              onChange={(e) => setReqForm((prev) => ({ ...prev, notes: e.target.value }))}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
            />
          </label>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingReq}
              className="rounded bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {savingReq ? "Saving..." : "Save Requirement"}
            </button>
          </div>
        </form>
      )}

      {/* Structured Requirements Panel + Raw JD Side-by-Side */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        <section className="xl:col-span-7 space-y-4">
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap gap-3">
            <select
              aria-label="Filter requirements by classification"
              value={classFilter}
              onChange={(e) =>
                setClassFilter(e.target.value as RequirementClassification | "")
              }
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value="">All Classifications</option>
              <option value="mandatory">Mandatory</option>
              <option value="preferred">Preferred</option>
              <option value="optional">Optional</option>
              <option value="needs_review">Needs Review</option>
            </select>

            <select
              aria-label="Filter requirements by group"
              value={groupFilter}
              onChange={(e) => setGroupFilter(e.target.value as CategoryGroup | "")}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs text-[var(--text-primary)]"
            >
              <option value="">All Categories</option>
              <option value="educational">Educational ({summary.by_group.educational ?? 0})</option>
              <option value="experience">Experience ({summary.by_group.experience ?? 0})</option>
              <option value="technical">Technical ({summary.by_group.technical ?? 0})</option>
              <option value="other">Other ({summary.by_group.other ?? 0})</option>
            </select>
          </div>

          {requirements.length === 0 ? (
            <EmptyState
              title="No matching requirements"
              description="Adjust filters or extract/add structured requirements from the job description."
            />
          ) : (
            <ul className="space-y-3">
              {requirements.map((req) => {
                const badge = classificationBadge(req.classification);
                return (
                  <li
                    key={req.id}
                    className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-semibold text-[var(--text-primary)]">
                            {req.display_label}
                          </span>
                          <StatusBadge label={badge.label} tone={badge.tone} />
                          <span className="rounded bg-[#292D28]/10 px-2 py-0.5 text-[11px] text-[var(--text-secondary)]">
                            {req.category_group} / {req.subcategory}
                          </span>
                          {req.user_confirmed && (
                            <StatusBadge label="Confirmed" tone="forest" />
                          )}
                        </div>
                        {req.matched_skill_name && (
                          <p className="mt-1 text-xs text-[#354C3C]">
                            Linked to Skills Matrix: <strong>{req.matched_skill_name}</strong> (
                            {req.matched_skill_level})
                          </p>
                        )}
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          title={req.user_confirmed ? "Mark unconfirmed" : "Confirm requirement"}
                          aria-label={`Confirm ${req.display_label}`}
                          onClick={() => void handleQuickConfirm(req)}
                          className={`rounded p-1.5 ${
                            req.user_confirmed
                              ? "text-[#354C3C]"
                              : "text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
                          }`}
                        >
                          <CheckCircle2 className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Edit ${req.display_label}`}
                          onClick={() => openEditForm(req)}
                          className="rounded p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          aria-label={`Delete ${req.display_label}`}
                          onClick={() => setDeleteTarget(req)}
                          className="rounded p-1.5 text-[#754B39] hover:bg-[#754B39]/10"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                    {req.source_excerpt && (
                      <p className="rounded bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)]">
                        <strong>Provenance ({req.source_section}, conf: {req.extraction_confidence}):</strong>{" "}
                        {req.source_excerpt}
                      </p>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="xl:col-span-5">
          <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Original Job Description (Verbatim)
            </h2>
            {job.workspace_jd_path && (
              <p className="font-mono-tabular text-xs text-[#354C3C]">
                Archived: {job.workspace_jd_path}
              </p>
            )}
            <pre className="max-h-[34rem] overflow-y-auto whitespace-pre-wrap rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-sans text-xs text-[var(--text-primary)]">
              {job.jd_raw_text}
            </pre>
          </div>
        </section>
      </div>

      <ResumeIntelligencePanel jobId={numericJobId} />

      <ResumeTailoringPanel jobId={numericJobId} />

      <CoverLetterPanel jobId={numericJobId} />

      <FormAnalyzerPanel jobId={numericJobId} applicationId={applications[0]?.id ?? null} />

      <AutofillRunnerPanel applicationId={applications[0]?.id ?? null} />

      <SubmissionVerificationPanel
        applicationId={applications[0]?.id ?? null}
        onApplicationUpdated={() => void loadAll()}
      />

      <ProjectRankingPanel jobId={numericJobId} />

      <JobLearningTracksPanel jobId={numericJobId} />

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Requirement?"
        description={`Remove "${deleteTarget?.display_label ?? ""}" from structured requirements? Your original raw job description remains untouched.`}
        confirmLabel="Delete Requirement"
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
