import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  Check,
  Code2,
  Download,
  Edit3,
  FileCode2,
  GitCompare,
  Hammer,
  History,
  Lock,
  Play,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  baselinePreviewUrl,
  compareResumeVersions,
  compileApprovedVersion,
  fetchResumeVersionDetail,
  fetchTailoringWorkspace,
  generateTailorDraft,
  regenerateVersionDiffSummary,
  reviewTailorChange,
  tailoredVersionFileUrl,
  transitionResumeVersion,
  type ResumeTailorChange,
  type ResumeTailoredVersion,
  type ResumeTailoringWorkspace,
  type ResumeVersionComparison,
  type ResumeVersionDetail,
  type ResumeVersionStatus,
  type VersionTransitionAction,
} from "../api/resumeTailoring";
import { StatusBadge } from "./StatusBadge";
import { ResumePdfQaPanel } from "./ResumePdfQaPanel";

interface ResumeTailoringPanelProps {
  jobId: number;
}

function versionStatusTone(status?: ResumeVersionStatus): "forest" | "earth" | "charcoal" | "sage" {
  switch (status) {
    case "approved":
    case "released":
    case "qa_passed":
      return "forest";
    case "rejected":
    case "needs_revision":
      return "charcoal";
    case "qa_warning":
    case "ready_for_qa":
    case "changes_reviewed":
      return "earth";
    case "draft":
    case "superseded":
    default:
      return "sage";
  }
}

function versionStatusLabel(ver: ResumeTailoredVersion): string {
  const st = ver.version_status ?? "draft";
  if (ver.approved_pdf_sha256 && ver.pdf_hash_matches_approval === false) {
    return "HASH MISMATCH — INVALIDATED";
  }
  switch (st) {
    case "draft":
      return "DRAFT (Unapproved)";
    case "changes_reviewed":
      return "Changes Reviewed";
    case "ready_for_qa":
      return "Ready for QA";
    case "qa_passed":
      return "QA Passed";
    case "qa_warning":
      return "QA Warning";
    case "approved":
      return "APPROVED (SHA Locked)";
    case "released":
      return "RELEASED";
    case "rejected":
      return "Rejected";
    case "needs_revision":
      return "Needs Revision";
    case "superseded":
      return "Superseded";
    default:
      return st;
  }
}

export function ResumeTailoringPanel({ jobId }: ResumeTailoringPanelProps) {
  const [workspace, setWorkspace] = useState<ResumeTailoringWorkspace | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [compiling, setCompiling] = useState(false);
  const [useLocalOllama, setUseLocalOllama] = useState(false);
  const [showDiff, setShowDiff] = useState(false);
  const [editingChangeId, setEditingChangeId] = useState<number | null>(null);
  const [editDraftText, setEditDraftText] = useState("");
  const [savingChangeId, setSavingChangeId] = useState<number | null>(null);
  const [inspectedVersionId, setInspectedVersionId] = useState<number | null>(null);
  const [versionDetail, setVersionDetail] = useState<ResumeVersionDetail | null>(null);
  const [loadingVersionDetail, setLoadingVersionDetail] = useState(false);
  const [ackWarnings, setAckWarnings] = useState(false);
  const [transitionReason, setTransitionReason] = useState("");
  const [transitioning, setTransitioning] = useState(false);
  const [compareAId, setCompareAId] = useState<number | "">("");
  const [compareBId, setCompareBId] = useState<number | "">("");
  const [comparison, setComparison] = useState<ResumeVersionComparison | null>(null);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchTailoringWorkspace(jobId);
      setWorkspace(data);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load LaTeX tailoring workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  async function handleGenerateDraft() {
    setGenerating(true);
    setError(null);
    try {
      await generateTailorDraft(jobId, { use_local_ollama: useLocalOllama });
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate tailoring plan.");
    } finally {
      setGenerating(false);
    }
  }

  async function handleReview(
    change: ResumeTailorChange,
    decision: "approved" | "edited_approved" | "rejected",
    editedText?: string,
  ) {
    setSavingChangeId(change.id);
    setError(null);
    try {
      await reviewTailorChange(jobId, change.tailor_run_id, change.id, {
        decision,
        user_edited_text: editedText,
      });
      setEditingChangeId(null);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save change decision.");
    } finally {
      setSavingChangeId(null);
    }
  }

  async function handleCompile(runId: number) {
    setCompiling(true);
    setError(null);
    try {
      await compileApprovedVersion(jobId, runId, {});
      await loadWorkspace();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to build & compile tailored version.",
      );
    } finally {
      setCompiling(false);
    }
  }

  async function handleInspectVersion(versionId: number) {
    if (inspectedVersionId === versionId && versionDetail) {
      setInspectedVersionId(null);
      setVersionDetail(null);
      return;
    }
    setInspectedVersionId(versionId);
    setLoadingVersionDetail(true);
    setAckWarnings(false);
    setTransitionReason("");
    setError(null);
    try {
      const detail = await fetchResumeVersionDetail(jobId, versionId);
      setVersionDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load version details.");
    } finally {
      setLoadingVersionDetail(false);
    }
  }

  async function handleRegenerateSummary(versionId: number) {
    setTransitioning(true);
    setError(null);
    try {
      await regenerateVersionDiffSummary(jobId, versionId);
      const detail = await fetchResumeVersionDetail(jobId, versionId);
      setVersionDetail(detail);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to regenerate diff summary.");
    } finally {
      setTransitioning(false);
    }
  }

  async function handleVersionTransition(
    version: ResumeTailoredVersion,
    action: VersionTransitionAction,
  ) {
    setTransitioning(true);
    setError(null);
    try {
      const detail = await transitionResumeVersion(jobId, version.id, {
        action,
        reason: transitionReason.trim() || undefined,
        acknowledge_warnings: ackWarnings,
        acknowledged_warnings: ackWarnings ? version.qa_warnings : [],
      });
      setVersionDetail(detail);
      setAckWarnings(false);
      setTransitionReason("");
      await loadWorkspace();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : `Version transition (${action}) blocked.`,
      );
    } finally {
      setTransitioning(false);
    }
  }

  async function handleCompareVersions() {
    if (!compareAId || !compareBId || compareAId === compareBId) {
      setError("Select two distinct versions to compare.");
      return;
    }
    setComparing(true);
    setError(null);
    try {
      const res = await compareResumeVersions(jobId, Number(compareAId), Number(compareBId));
      setComparison(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Version comparison failed.");
    } finally {
      setComparing(false);
    }
  }

  const latestRun = workspace?.latest_run ?? null;
  const approvedCount =
    latestRun?.changes.filter(
      (c) => c.change_status === "approved" || c.change_status === "edited_approved",
    ).length ?? 0;
  const latestVersion = workspace?.versions[0] ?? null;

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileCode2 className="h-4 w-4 text-[var(--accent-forest)]" />
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Format-Preserving LaTeX Tailoring
            </h2>
            {latestRun?.preamble_sha256 && (
              <StatusBadge label="Preamble Locked" tone="forest" />
            )}
            {workspace && !workspace.baseline_found && (
              <StatusBadge label="Baseline .tex Missing" tone="earth" />
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Edits only approved content spans inside a separate copy. Never alters your original
            master resume, documentclass, packages, fonts, or margins.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={useLocalOllama}
              onChange={(e) => setUseLocalOllama(e.target.checked)}
            />
            Local Ollama Polish (Private)
          </label>
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerateDraft()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {generating ? "Planning Edits..." : "Generate Tailored Plan"}
          </button>
        </div>
      </div>

      {workspace && !workspace.baseline_found && (
        <div className="rounded border border-[#D4B896] bg-[#FAF6EF] px-3 py-2.5 text-xs text-[#6E4925] flex flex-wrap items-center justify-between gap-2">
          <span>
            No original <code>.tex</code> baseline resume is uploaded in your Career Vault yet.
            Upload your <code>.tex</code> (and <code>.pdf</code>) first — JOB OS never fabricates
            a replacement template.
          </span>
          <Link to="/resumes" className="font-medium underline text-[var(--accent-forest)]">
            Open Resume Vault
          </Link>
        </div>
      )}

      {error && (
        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24]">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading LaTeX tailoring workbench...</p>
      ) : latestRun ? (
        <div className="space-y-4">
          {latestRun.warnings.length > 0 && (
            <div className="rounded border border-[#D4B896] bg-[#FDF6EC] px-3 py-2 text-xs text-[#7B4B24] space-y-1">
              {latestRun.warnings.map((w, idx) => (
                <div key={idx} className="flex items-start gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1 font-medium text-[var(--text-primary)]">
                <Lock className="h-3.5 w-3.5 text-[#2E5A36]" />
                Run #{latestRun.id} ({latestRun.status.replace("_", " ")})
              </span>
              <span className="font-mono-tabular text-[var(--text-secondary)]">
                Approved: {approvedCount}/{latestRun.changes.length}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {latestRun.unified_diff_preview && (
                <button
                  type="button"
                  onClick={() => setShowDiff((v) => !v)}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-secondary)]"
                >
                  <Code2 className="h-3.5 w-3.5" />
                  {showDiff ? "Hide Unified Diff" : "View Unified Diff"}
                </button>
              )}
              <button
                type="button"
                disabled={compiling || approvedCount === 0}
                onClick={() => void handleCompile(latestRun.id)}
                className="inline-flex items-center gap-1.5 rounded bg-[#2B4633] px-3 py-1 text-xs font-medium text-white disabled:opacity-50"
              >
                <Hammer className="h-3.5 w-3.5" />
                {compiling ? "Building Version..." : "Approve & Compile PDF Version"}
              </button>
            </div>
          </div>

          {showDiff && latestRun.unified_diff_preview && (
            <pre className="max-h-72 overflow-auto rounded border border-[var(--border-subtle)] bg-[#1B1D1B] p-3 font-mono-tabular text-[11px] text-[#E6ECE5]">
              {latestRun.unified_diff_preview}
            </pre>
          )}

          {latestRun.changes.length > 0 && (
            <ul className="space-y-2.5">
              {latestRun.changes.map((ch) => {
                const isEditing = editingChangeId === ch.id;
                return (
                  <li
                    key={ch.id}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-semibold text-[var(--text-primary)]">
                          {ch.section_name} ({ch.span_id})
                        </span>
                        <StatusBadge
                          label={ch.change_status.replace("_", " ")}
                          tone={
                            ch.change_status === "approved" ||
                            ch.change_status === "edited_approved"
                              ? "forest"
                              : ch.change_status === "rejected"
                                ? "earth"
                                : "charcoal"
                          }
                        />
                        <StatusBadge label={ch.evidence_source_type} tone="sage" />
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <button
                          type="button"
                          disabled={savingChangeId === ch.id}
                          onClick={() => void handleReview(ch, "approved")}
                          className="inline-flex items-center gap-1 rounded border border-[#354C3C] px-2 py-1 text-xs text-[#2B4633] hover:bg-[#EDF3EE] disabled:opacity-50"
                        >
                          <Check className="h-3 w-3" />
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setEditingChangeId(ch.id);
                            setEditDraftText(ch.effective_text);
                          }}
                          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                        >
                          <Edit3 className="h-3 w-3" />
                          Edit
                        </button>
                        <button
                          type="button"
                          disabled={savingChangeId === ch.id}
                          onClick={() => void handleReview(ch, "rejected")}
                          className="inline-flex items-center gap-1 rounded border border-[#C44536] px-2 py-1 text-xs text-[#8E2E24] hover:bg-[#FDF2F2] disabled:opacity-50"
                        >
                          <X className="h-3 w-3" />
                          Reject
                        </button>
                      </div>
                    </div>

                    <div className="grid gap-2 md:grid-cols-2 text-xs">
                      <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
                        <div className="text-[11px] font-medium text-[var(--text-secondary)]">
                          Original LaTeX Span
                        </div>
                        <pre className="mt-1 whitespace-pre-wrap font-mono-tabular text-[11px] text-[var(--text-primary)]">
                          {ch.original_text}
                        </pre>
                      </div>
                      <div className="rounded border border-[#8DA792] bg-[#F4F8F4] p-2">
                        <div className="text-[11px] font-medium text-[#2B4633]">
                          {ch.user_edited_text ? "Effective (User-Edited)" : "Proposed (Evidence-Backed)"}
                        </div>
                        <pre className="mt-1 whitespace-pre-wrap font-mono-tabular text-[11px] text-[#1D3022]">
                          {ch.effective_text}
                        </pre>
                      </div>
                    </div>

                    {isEditing && (
                      <div className="space-y-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
                        <label className="block text-[11px] font-medium text-[var(--text-primary)]">
                          Edit LaTeX Span (keeps original AI proposal recorded separately)
                        </label>
                        <textarea
                          rows={3}
                          value={editDraftText}
                          onChange={(e) => setEditDraftText(e.target.value)}
                          className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 font-mono-tabular text-xs text-[var(--text-primary)]"
                        />
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={savingChangeId === ch.id}
                            onClick={() => void handleReview(ch, "edited_approved", editDraftText)}
                            className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white"
                          >
                            Save &amp; Approve Edit
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingChangeId(null)}
                            className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-secondary)]"
                          >
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}

                    <p className="text-[11px] text-[var(--text-secondary)]">
                      <strong>Verified Proof:</strong> {ch.evidence_summary} ·{" "}
                      <strong>Why:</strong> {ch.rationale}
                    </p>
                  </li>
                );
              })}
            </ul>
          )}

          {workspace && workspace.versions.length > 0 && (
            <div className="space-y-3 border-t border-[var(--border-subtle)] pt-3">
              <h3 className="font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                Built Tailored Resume Versions (Companies Workspace Archive)
              </h3>
              <ul className="space-y-2">
                {workspace.versions.map((ver) => {
                  const st = ver.version_status ?? "draft";
                  const hashTampered = Boolean(
                    ver.approved_pdf_sha256 && ver.pdf_hash_matches_approval === false,
                  );
                  const isInspected = inspectedVersionId === ver.id;
                  const needsWarnAck =
                    ver.latest_qa_status === "passed_with_warnings" ||
                    ver.page_overflow_warning ||
                    ver.qa_warnings.length > 0;
                  return (
                    <li
                      key={ver.id}
                      className={`rounded border p-3 text-xs space-y-2 ${
                        st === "approved" || st === "released"
                          ? "border-[var(--accent-forest)] bg-[#F3F8F5]"
                          : hashTampered
                            ? "border-[#C44536] bg-[#FDF2F2]"
                            : "border-[var(--border-subtle)] bg-[var(--bg-canvas)]"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-semibold text-[var(--text-primary)]">
                            Version v{ver.version_number}
                          </span>
                          <StatusBadge
                            label={versionStatusLabel(ver)}
                            tone={hashTampered ? "charcoal" : versionStatusTone(ver.version_status)}
                          />
                          <StatusBadge
                            label={ver.compile_status}
                            tone={ver.compile_status === "succeeded" ? "forest" : "earth"}
                          />
                          {ver.latest_qa_status && (
                            <StatusBadge
                              label={`QA: ${ver.latest_qa_status}${ver.qa_stale_due_to_hash ? " (STALE)" : ""}`}
                              tone={
                                ver.latest_qa_status === "passed" && !ver.qa_stale_due_to_hash
                                  ? "forest"
                                  : ver.latest_qa_status === "failed" || ver.latest_qa_status === "blocked"
                                    ? "charcoal"
                                    : "earth"
                              }
                            />
                          )}
                          {ver.preamble_preserved && (
                            <StatusBadge label="Template Unchanged" tone="forest" />
                          )}
                          {ver.page_overflow_warning && (
                            <StatusBadge label="Page Overflow Warning" tone="earth" />
                          )}
                          <span className="font-mono-tabular text-[var(--text-secondary)]">
                            Pages: {ver.baseline_page_count ?? "?"} -&gt;{" "}
                            {ver.tailored_page_count ?? "?"}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="button"
                            onClick={() => void handleInspectVersion(ver.id)}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                          >
                            <ShieldCheck className="h-3 w-3" />
                            {isInspected ? "Hide Traceability & Approval" : "Inspect Diff & Approval"}
                          </button>
                          <a
                            href={tailoredVersionFileUrl(ver.id, "tex")}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                          >
                            <Download className="h-3 w-3" />
                            .tex
                          </a>
                          <a
                            href={tailoredVersionFileUrl(ver.id, "diff")}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                          >
                            <Download className="h-3 w-3" />
                            diff.patch
                          </a>
                          <a
                            href={tailoredVersionFileUrl(ver.id, "summary")}
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                          >
                            <Download className="h-3 w-3" />
                            diff_summary.md
                          </a>
                          {ver.compiled_pdf_rel_path && (
                            <a
                              href={tailoredVersionFileUrl(ver.id, "pdf")}
                              className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2 py-1 text-xs font-medium text-white"
                            >
                              <Download className="h-3 w-3" />
                              .pdf
                            </a>
                          )}
                        </div>
                      </div>

                      <p className="font-mono-tabular text-[11px] text-[var(--text-secondary)]">
                        Stored cleanly: {ver.version_folder_rel_path} · Original SHA256 intact (
                        {ver.baseline_tex_sha256.slice(0, 12)}…) · Parent:{" "}
                        {ver.parent_version_id ? `Version #${ver.parent_version_id}` : "Baseline Master Resume"}
                        {ver.live_pdf_sha256 ? ` · PDF SHA256: ${ver.live_pdf_sha256.slice(0, 12)}…` : ""}
                      </p>

                      {hashTampered && (
                        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-2.5 py-1.5 text-[11px] font-medium text-[#8E2E24]">
                          Approval invalidated: compiled PDF or .tex SHA-256 on disk changed after approval. Re-run QA and formally approve again.
                        </div>
                      )}

                      {ver.decision_reason && (
                        <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[11px] text-[var(--text-secondary)]">
                          <strong>Decision Note:</strong> {ver.decision_reason}
                        </div>
                      )}

                      {ver.qa_warnings.length > 0 && (
                        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-2.5 py-1.5 text-[11px] text-[#8E2E24]">
                          {ver.qa_warnings.join(" | ")}
                        </div>
                      )}

                      {isInspected && (
                        <div className="mt-2 space-y-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3">
                          {loadingVersionDetail || !versionDetail ? (
                            <p className="text-xs text-[var(--text-secondary)]">
                              Loading diff summary, lineage, and approval audit trail...
                            </p>
                          ) : (
                            <>
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-semibold text-[var(--text-primary)]">
                                  Human-Readable Diff &amp; Traceability Summary (v{ver.version_number})
                                </span>
                                <button
                                  type="button"
                                  disabled={transitioning}
                                  onClick={() => void handleRegenerateSummary(ver.id)}
                                  className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
                                >
                                  Regenerate Summary
                                </button>
                              </div>

                              <div className="grid gap-2 sm:grid-cols-3 text-[11px]">
                                <div className="rounded border border-[var(--border-subtle)] p-2">
                                  <div className="text-[var(--text-secondary)]">Sections Modified</div>
                                  <div className="font-medium text-[var(--text-primary)]">
                                    {versionDetail.diff_summary.sections_modified.length > 0
                                      ? versionDetail.diff_summary.sections_modified.join(", ")
                                      : "None"}
                                  </div>
                                </div>
                                <div className="rounded border border-[var(--border-subtle)] p-2">
                                  <div className="text-[var(--text-secondary)]">Skills Added / Removed</div>
                                  <div className="font-medium text-[var(--text-primary)]">
                                    +{versionDetail.diff_summary.skills_added.join(", ") || "0"} / -
                                    {versionDetail.diff_summary.skills_removed.join(", ") || "0"}
                                  </div>
                                </div>
                                <div className="rounded border border-[var(--border-subtle)] p-2">
                                  <div className="text-[var(--text-secondary)]">Change Decisions</div>
                                  <div className="font-medium text-[var(--text-primary)]">
                                    {(versionDetail.diff_summary.proposed_vs_rejected.approved ?? 0) +
                                      (versionDetail.diff_summary.proposed_vs_rejected.edited_approved ?? 0)}{" "}
                                    applied · {versionDetail.diff_summary.proposed_vs_rejected.rejected ?? 0} rejected ·{" "}
                                    {versionDetail.diff_summary.proposed_vs_rejected.pending ?? 0} pending
                                  </div>
                                </div>
                              </div>

                              {versionDetail.diff_summary.bullets_changed.length > 0 && (
                                <ul className="space-y-1.5 text-[11px]">
                                  {versionDetail.diff_summary.bullets_changed.map((b) => (
                                    <li
                                      key={b.change_id}
                                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2 space-y-1"
                                    >
                                      <div className="font-semibold text-[var(--text-primary)]">
                                        [{b.section_name}] {b.span_kind} ({b.change_status})
                                      </div>
                                      <div className="text-[#8E2E24]">- {b.original_text}</div>
                                      <div className="text-[var(--accent-forest)]">+ {b.applied_text}</div>
                                      <div className="text-[var(--text-secondary)]">
                                        Proof: {b.evidence_summary}
                                      </div>
                                    </li>
                                  ))}
                                </ul>
                              )}

                              <div className="space-y-2 border-t border-[var(--border-subtle)] pt-2">
                                <div className="font-semibold text-[var(--text-primary)]">
                                  Formal Release Approval Controls
                                </div>
                                {needsWarnAck && (
                                  <label className="flex items-start gap-2 text-[11px] text-[#7B4B24] bg-[#FDF6EC] rounded border border-[#D4B896] p-2">
                                    <input
                                      type="checkbox"
                                      checked={ackWarnings}
                                      onChange={(e) => setAckWarnings(e.target.checked)}
                                    />
                                    <span>
                                      I acknowledge the QA / page-overflow warnings and approve locking this compiled PDF hash.
                                    </span>
                                  </label>
                                )}
                                <input
                                  type="text"
                                  value={transitionReason}
                                  onChange={(e) => setTransitionReason(e.target.value)}
                                  placeholder="Optional approval note or required reason for reject / revision request..."
                                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
                                />
                                <div className="flex flex-wrap gap-2">
                                  <button
                                    type="button"
                                    disabled={transitioning || st === "superseded"}
                                    onClick={() => void handleVersionTransition(ver, "mark_ready_for_qa")}
                                    className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-primary)] disabled:opacity-50"
                                  >
                                    Mark Ready for QA
                                  </button>
                                  <button
                                    type="button"
                                    disabled={transitioning || st === "superseded" || st === "rejected"}
                                    onClick={() => void handleVersionTransition(ver, "approve")}
                                    className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                                  >
                                    Approve Version (Lock PDF SHA-256)
                                  </button>
                                  <button
                                    type="button"
                                    disabled={transitioning || st !== "approved"}
                                    onClick={() => void handleVersionTransition(ver, "release")}
                                    className="rounded bg-[#264653] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                                  >
                                    Release Version
                                  </button>
                                  <button
                                    type="button"
                                    disabled={transitioning || st === "superseded"}
                                    onClick={() => void handleVersionTransition(ver, "request_revision")}
                                    className="rounded border border-[#D4B896] px-2.5 py-1 text-xs text-[#7B4B24] disabled:opacity-50"
                                  >
                                    Needs Revision
                                  </button>
                                  <button
                                    type="button"
                                    disabled={transitioning || st === "superseded"}
                                    onClick={() => void handleVersionTransition(ver, "reject")}
                                    className="rounded border border-[#C44536] px-2.5 py-1 text-xs text-[#8E2E24] disabled:opacity-50"
                                  >
                                    Reject Version
                                  </button>
                                </div>
                              </div>

                              <div className="space-y-1.5 border-t border-[var(--border-subtle)] pt-2">
                                <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
                                  <History className="h-3.5 w-3.5" />
                                  Append-Only Approval Event History ({versionDetail.events.length})
                                </div>
                                <ul className="space-y-1 text-[11px] font-mono-tabular">
                                  {versionDetail.events.map((ev) => (
                                    <li
                                      key={ev.id}
                                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
                                    >
                                      <span className="font-semibold">{ev.event_type}</span>:{" "}
                                      {ev.from_status ?? "none"} -&gt; {ev.to_status} · by {ev.actor}
                                      {ev.pdf_sha256 ? ` · sha256:${ev.pdf_sha256.slice(0, 10)}` : ""}
                                      {ev.reason ? ` · "${ev.reason}"` : ""}
                                    </li>
                                  ))}
                                </ul>
                              </div>
                            </>
                          )}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>

              {workspace.versions.length >= 2 && (
                <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <GitCompare className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
                    <span className="font-semibold text-[var(--text-primary)]">
                      Compare Two Tailored Versions
                    </span>
                    <select
                      aria-label="Compare Version A"
                      value={compareAId}
                      onChange={(e) => setCompareAId(e.target.value ? Number(e.target.value) : "")}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                    >
                      <option value="">Select Version A</option>
                      {workspace.versions.map((v) => (
                        <option key={v.id} value={v.id}>
                          v{v.version_number} ({v.version_status ?? "draft"})
                        </option>
                      ))}
                    </select>
                    <span>vs</span>
                    <select
                      aria-label="Compare Version B"
                      value={compareBId}
                      onChange={(e) => setCompareBId(e.target.value ? Number(e.target.value) : "")}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                    >
                      <option value="">Select Version B</option>
                      {workspace.versions.map((v) => (
                        <option key={v.id} value={v.id}>
                          v{v.version_number} ({v.version_status ?? "draft"})
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={comparing}
                      onClick={() => void handleCompareVersions()}
                      className="rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                    >
                      {comparing ? "Comparing..." : "Compare Versions"}
                    </button>
                  </div>

                  {comparison && (
                    <div className="space-y-2 text-xs">
                      <p className="text-[var(--text-secondary)]">{comparison.changes_summary}</p>
                      <pre className="max-h-56 overflow-auto rounded border border-[var(--border-subtle)] bg-[#141715] p-2.5 text-[11px] text-[#E6ECE8]">
                        {comparison.unified_tex_diff || "Identical tailored .tex content between selected versions."}
                      </pre>
                    </div>
                  )}
                </div>
              )}

              {latestVersion &&
                workspace.baseline_pdf_doc_id &&
                (workspace.baseline_preview_count > 0 || latestVersion.preview_rel_paths.length > 0) && (
                  <div className="grid gap-3 md:grid-cols-2">
                    <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1.5">
                      <div className="text-xs font-medium text-[var(--text-primary)]">
                        Original Master Resume (Page 1 Preview)
                      </div>
                      {workspace.baseline_preview_count > 0 ? (
                        <img
                          src={baselinePreviewUrl(workspace.baseline_pdf_doc_id, 1)}
                          alt="Original Baseline Resume Page 1"
                          className="w-full rounded border border-[var(--border-subtle)]"
                        />
                      ) : (
                        <p className="text-xs text-[var(--text-secondary)]">No baseline preview.</p>
                      )}
                    </div>
                    <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 space-y-1.5">
                      <div className="text-xs font-medium text-[var(--text-primary)]">
                        Tailored Resume v{latestVersion.version_number} (Page 1 Preview)
                      </div>
                      {latestVersion.preview_rel_paths.length > 0 ? (
                        <img
                          src={tailoredVersionFileUrl(latestVersion.id, "preview", 1)}
                          alt="Tailored Resume Page 1"
                          className="w-full rounded border border-[var(--border-subtle)]"
                        />
                      ) : (
                        <p className="text-xs text-[var(--text-secondary)]">
                          No tailored PDF preview generated yet ({latestVersion.compile_status}).
                        </p>
                      )}
                    </div>
                  </div>
                )}
            </div>
          )}

          {latestVersion?.compiled_pdf_rel_path && (
            <ResumePdfQaPanel
              targetKind="tailored_version"
              targetId={latestVersion.id}
              jobId={jobId}
              targetLabel={`Tailored Version v${latestVersion.version_number}`}
              onQaCompleted={() => void loadWorkspace()}
            />
          )}
        </div>
      ) : null}
    </section>
  );
}
