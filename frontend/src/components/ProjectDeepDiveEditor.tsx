import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Clipboard,
  Download,
  Eye,
  History,
  RefreshCw,
  Save,
  ShieldAlert,
  X,
} from "lucide-react";
import {
  approveProjectDeepDive,
  getDeepDiveExportUrl,
  previewRegenerateDeepDive,
  reviewDeepDiveClaim,
  updateDeepDiveQuestion,
  updateDeepDiveSections,
  type ClaimClassification,
  type DeepDiveQuestion,
  type ProjectDeepDiveDetail,
  type ProjectDeepDiveRegeneratePreview,
} from "../api/projectDeepDives";
import { ErrorState } from "./StatePanels";
import { StatusBadge } from "./StatusBadge";

type EditorTab =
  | "pitch_30s"
  | "pitch_2m"
  | "architecture"
  | "tradeoffs"
  | "qbank"
  | "evidence"
  | "versions";

interface ProjectDeepDiveEditorProps {
  detail: ProjectDeepDiveDetail;
  onUpdated: (next: ProjectDeepDiveDetail) => void;
  onSelectVersion: (deepDiveId: number) => void;
  onRegenerateConfirmed: () => Promise<void>;
}

function claimTone(cls: ClaimClassification): "forest" | "sage" | "earth" | "charcoal" {
  switch (cls) {
    case "verified":
    case "user_confirmed":
      return "forest";
    case "inferred_needs_confirmation":
      return "earth";
    case "unsupported":
    default:
      return "charcoal";
  }
}

function statusTone(status: string): "forest" | "sage" | "earth" | "charcoal" {
  switch (status) {
    case "approved":
      return "forest";
    case "reviewed":
      return "sage";
    case "superseded":
    case "archived":
      return "charcoal";
    default:
      return "earth";
  }
}

function wordCount(text: string): number {
  return text.trim().split(/\s+/).filter(Boolean).length;
}

export function ProjectDeepDiveEditor({
  detail,
  onUpdated,
  onSelectVersion,
  onRegenerateConfirmed,
}: ProjectDeepDiveEditorProps) {
  const [tab, setTab] = useState<EditorTab>("pitch_30s");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  // Local editable drafts preserving generated originals on backend
  const [pitch30, setPitch30] = useState(detail.effective_pitch_30s);
  const [pitch2m, setPitch2m] = useState(detail.effective_pitch_2m);
  const [archMd, setArchMd] = useState(detail.effective_architecture_md);

  // Per-question inline edits
  const [qEdits, setQEdits] = useState<Record<number, string>>({});
  const [regenPreview, setRegenPreview] =
    useState<ProjectDeepDiveRegeneratePreview | null>(null);

  useEffect(() => {
    setPitch30(detail.effective_pitch_30s);
    setPitch2m(detail.effective_pitch_2m);
    setArchMd(detail.effective_architecture_md);
    const qMap: Record<number, string> = {};
    for (const q of [...detail.tradeoff_questions, ...detail.question_bank]) {
      qMap[q.id] = q.effective_concise_answer ?? "";
    }
    setQEdits(qMap);
    setRegenPreview(null);
  }, [detail]);

  const copyText = async (txt: string, label: string) => {
    try {
      await navigator.clipboard.writeText(txt);
      setFeedback(`Copied ${label} to clipboard.`);
    } catch {
      setFeedback(`Clipboard API unavailable; highlight and copy ${label} directly.`);
    }
  };

  const handleSaveSection = async (field: "pitch_30s" | "pitch_2m" | "architecture") => {
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const payload =
        field === "pitch_30s"
          ? { edited_pitch_30s: pitch30 }
          : field === "pitch_2m"
            ? { edited_pitch_2m: pitch2m }
            : { edited_architecture_md: archMd };
      const updated = await updateDeepDiveSections(detail.id, payload);
      onUpdated(updated);
      setFeedback(
        `Saved edits to ${field.replace("_", " ")} (original AI/deterministic draft preserved safely).`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save section edits.");
    } finally {
      setBusy(false);
    }
  };

  const handleReviewClaim = async (
    claimId: number,
    userStatus: "confirmed" | "rejected",
  ) => {
    setBusy(true);
    setError(null);
    try {
      const updated = await reviewDeepDiveClaim(detail.id, claimId, {
        user_status: userStatus,
      });
      onUpdated(updated);
      setFeedback(`Claim marked '${userStatus}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not review claim.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveQuestion = async (q: DeepDiveQuestion) => {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateDeepDiveQuestion(detail.id, q.id, {
        edited_concise_answer: qEdits[q.id] ?? "",
        confirm_evidence: Boolean((qEdits[q.id] ?? "").trim()),
      });
      onUpdated(updated);
      setFeedback("Saved answer edits and marked confirmation status.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save question answer.");
    } finally {
      setBusy(false);
    }
  };

  const handleApprove = async () => {
    setBusy(true);
    setError(null);
    try {
      const updated = await approveProjectDeepDive(detail.id);
      onUpdated(updated);
      setFeedback(`Approved deep-dive v${updated.version_number} for interview prep.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not approve version.");
    } finally {
      setBusy(false);
    }
  };

  const handlePreviewRegen = async () => {
    setBusy(true);
    setError(null);
    try {
      const prev = await previewRegenerateDeepDive({
        repository_id: detail.repository_id,
        job_id: detail.job_id,
      });
      setRegenPreview(prev);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not preview regeneration.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Header & Top Action Controls */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                {detail.repository_full_name} — Deep-Dive v{detail.version_number}
              </h2>
              <StatusBadge label={detail.status} tone={statusTone(detail.status)} />
              <StatusBadge label={detail.generation_mode} tone="sage" />
              {detail.job_title && (
                <StatusBadge label={`Role Focus: ${detail.job_title}`} tone="forest" />
              )}
              {detail.is_stale && <StatusBadge label="Potentially Stale" tone="earth" />}
            </div>
            <p className="text-xs text-[var(--text-secondary)]">
              Snapshot: {detail.snapshot_id ? `#${detail.snapshot_id} (v${detail.snapshot_version})` : "None (incomplete evidence)"} ·{" "}
              {detail.claims.length} traced claims · Updated {detail.updated_at}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() =>
                void copyText(
                  `${detail.effective_pitch_30s}\n\n${detail.effective_pitch_2m}`,
                  "30s & 2m pitches",
                )
              }
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs"
            >
              <Clipboard className="h-3.5 w-3.5" />
              Copy Pitches
            </button>
            <a
              href={getDeepDiveExportUrl(detail.id, "md")}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs hover:bg-[var(--bg-canvas)]"
            >
              <Download className="h-3.5 w-3.5" />
              Export .md
            </a>
            <a
              href={getDeepDiveExportUrl(detail.id, "txt")}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs hover:bg-[var(--bg-canvas)]"
            >
              <Download className="h-3.5 w-3.5" />
              Export .txt
            </a>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handlePreviewRegen()}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Preview Regenerate
            </button>
            {detail.status !== "approved" && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleApprove()}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white"
              >
                <CheckCircle2 className="h-3.5 w-3.5" />
                Approve Version
              </button>
            )}
          </div>
        </div>

        {/* Stale Source Notice */}
        {detail.is_stale && detail.stale_reasons.length > 0 && (
          <div className="rounded border border-amber-600/40 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-200 space-y-1">
            <div className="flex items-center gap-1.5 font-semibold">
              <AlertTriangle className="h-4 w-4" />
              Source Evidence Changed After Generation
            </div>
            <ul className="list-disc pl-4">
              {detail.stale_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
            <p className="text-[11px]">
              Your existing edits and approved version remain untouched until you preview and create
              a successor version.
            </p>
          </div>
        )}

        {/* Warnings */}
        {detail.warnings.length > 0 && (
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1">
            <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
              <ShieldAlert className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
              Evidence &amp; Sanitization Notices ({detail.warnings.length})
            </div>
            <ul className="list-disc pl-4 text-[var(--text-secondary)]">
              {detail.warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}

        {/* Regeneration Preview Drawer */}
        {regenPreview && (
          <div className="rounded-md border border-[var(--accent-forest)]/45 bg-[#354C3C]/10 p-4 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <strong>
                Regeneration Preview (Approved v{regenPreview.existing_approved_version ?? "None"} ·{" "}
                {regenPreview.existing_manual_edit_count} manual edit(s) ·{" "}
                {regenPreview.existing_confirmed_claims_count} confirmed claim(s))
              </strong>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setRegenPreview(null)}
                  className="rounded border border-[var(--border-subtle)] px-2 py-1"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onRegenerateConfirmed().then(() => setRegenPreview(null))}
                  className="rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white"
                >
                  Create New Version (Keep Approved History)
                </button>
              </div>
            </div>
            <p className="text-[var(--text-secondary)]">{regenPreview.preserved_note}</p>
            <div className="grid gap-2 md:grid-cols-2">
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
                <div className="font-semibold">
                  Proposed 30s Pitch ({regenPreview.proposed_pitch_30s_words} words)
                </div>
                <p className="mt-1 text-[11px] text-[var(--text-secondary)]">
                  {regenPreview.proposed_pitch_30s}
                </p>
              </div>
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
                <div className="font-semibold">
                  Proposed 2m Pitch ({regenPreview.proposed_pitch_2m_words} words)
                </div>
                <p className="mt-1 line-clamp-4 text-[11px] text-[var(--text-secondary)]">
                  {regenPreview.proposed_pitch_2m}
                </p>
              </div>
            </div>
          </div>
        )}

        {/* Job Emphasis Card */}
        {detail.job_emphasis.job_id && (
          <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1.5">
            <div className="font-semibold text-[var(--text-primary)]">
              Role Emphasis: {detail.job_emphasis.job_title} ({detail.job_emphasis.company_name})
            </div>
            <p className="text-[11px] text-[var(--text-secondary)]">
              {detail.job_emphasis.disclaimer}
            </p>
            <div className="flex flex-wrap gap-3 text-[11px]">
              <span>
                <strong>Supported:</strong>{" "}
                {detail.job_emphasis.supported_requirements.join(", ") || "None verified"}
              </span>
              <span>
                <strong>Not Covered Here:</strong>{" "}
                {detail.job_emphasis.unsupported_requirements.join(", ") || "None"}
              </span>
            </div>
          </div>
        )}

        {feedback && (
          <div className="rounded border border-[var(--accent-forest)]/30 bg-[#354C3C]/5 px-3 py-2 text-xs text-[var(--accent-forest)]">
            {feedback}
          </div>
        )}
        {error && <ErrorState message={error} />}
      </section>

      {/* Section Tabs */}
      <div
        role="tablist"
        aria-label="Deep-Dive Sections"
        className="flex flex-wrap gap-1 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1 text-xs"
      >
        {(
          [
            ["pitch_30s", "30s Pitch"],
            ["pitch_2m", "2m Explanation"],
            ["architecture", "Architecture"],
            ["tradeoffs", `Trade-Offs (${detail.tradeoff_questions.length})`],
            ["qbank", `Question Bank (${detail.question_bank.length})`],
            ["evidence", `Claims (${detail.claims.length})`],
            ["versions", `Versions (${detail.version_history.length})`],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            type="button"
            role="tab"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
              tab === k
                ? "bg-[var(--accent-forest)] text-white"
                : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Section Content */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        {tab === "pitch_30s" && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-[var(--text-primary)]">
                Spoken 30-Second Pitch ({wordCount(pitch30)} words · target ~55–75)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void copyText(pitch30, "30-second pitch")}
                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1"
                >
                  Copy 30s
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveSection("pitch_30s")}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white"
                >
                  <Save className="h-3.5 w-3.5" />
                  Save 30s Edit
                </button>
              </div>
            </div>
            <textarea
              aria-label="30-Second Project Pitch"
              rows={4}
              value={pitch30}
              onChange={(e) => setPitch30(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
            />
            {detail.edited_pitch_30s && (
              <details className="text-xs text-[var(--text-secondary)]">
                <summary className="cursor-pointer font-medium">
                  View Original Generated 30s Baseline
                </summary>
                <p className="mt-1 rounded border border-[var(--border-subtle)] p-2">
                  {detail.generated_pitch_30s}
                </p>
              </details>
            )}
          </div>
        )}

        {tab === "pitch_2m" && (
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-[var(--text-primary)]">
                Spoken 2-Minute Explanation ({wordCount(pitch2m)} words · target ~200–260)
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void copyText(pitch2m, "2-minute explanation")}
                  className="rounded border border-[var(--border-subtle)] px-2.5 py-1"
                >
                  Copy 2m
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleSaveSection("pitch_2m")}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white"
                >
                  <Save className="h-3.5 w-3.5" />
                  Save 2m Edit
                </button>
              </div>
            </div>
            <textarea
              aria-label="2-Minute Project Explanation"
              rows={9}
              value={pitch2m}
              onChange={(e) => setPitch2m(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
            />
            {detail.edited_pitch_2m && (
              <details className="text-xs text-[var(--text-secondary)]">
                <summary className="cursor-pointer font-medium">
                  View Original Generated 2m Baseline
                </summary>
                <p className="mt-1 rounded border border-[var(--border-subtle)] p-2">
                  {detail.generated_pitch_2m}
                </p>
              </details>
            )}
          </div>
        )}

        {tab === "architecture" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="font-semibold text-[var(--text-primary)]">
                Verified Architecture Walkthrough (Markdown Editable)
              </span>
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleSaveSection("architecture")}
                className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1 font-medium text-white"
              >
                <Save className="h-3.5 w-3.5" />
                Save Architecture Edit
              </button>
            </div>
            <textarea
              aria-label="Architecture Walkthrough Markdown"
              rows={11}
              value={archMd}
              onChange={(e) => setArchMd(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-xs"
            />
            {detail.architecture_mermaid && (
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <strong>Verified Component Mermaid Diagram</strong>
                  <button
                    type="button"
                    onClick={() =>
                      void copyText(detail.architecture_mermaid ?? "", "Mermaid diagram")
                    }
                    className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                  >
                    Copy Mermaid
                  </button>
                </div>
                <pre className="overflow-x-auto text-[11px] text-[var(--text-secondary)]">
                  {detail.architecture_mermaid}
                </pre>
              </div>
            )}
          </div>
        )}

        {(tab === "tradeoffs" || tab === "qbank") && (
          <div className="space-y-4">
            {(tab === "tradeoffs" ? detail.tradeoff_questions : detail.question_bank).map((q) => (
              <div
                key={q.id}
                className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-[var(--text-primary)]">
                    {q.question_order}. {q.question_text}
                  </span>
                  <div className="flex gap-1.5">
                    <StatusBadge label={q.category} tone="sage" />
                    <StatusBadge
                      label={q.evidence_status}
                      tone={
                        q.evidence_status === "verified" || q.evidence_status === "user_confirmed"
                          ? "forest"
                          : "earth"
                      }
                    />
                  </div>
                </div>

                {q.missing_info_prompt && !q.is_manually_edited && (
                  <div className="rounded border border-amber-600/35 bg-amber-500/10 p-2 text-[11px] text-amber-900 dark:text-amber-200">
                    <strong>Missing Evidence / Needs Your Confirmation:</strong>{" "}
                    {q.missing_info_prompt}
                  </div>
                )}

                <textarea
                  aria-label={`Answer for question ${q.id}`}
                  rows={3}
                  placeholder="Write or refine your authentic interview answer..."
                  value={qEdits[q.id] ?? ""}
                  onChange={(e) => setQEdits((prev) => ({ ...prev, [q.id]: e.target.value }))}
                  className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 text-xs"
                />

                {q.technical_reasoning && (
                  <p className="text-[var(--text-secondary)]">
                    <strong>Reasoning:</strong> {q.technical_reasoning}
                  </p>
                )}
                {q.tradeoff_explanation && (
                  <p className="text-[var(--text-secondary)]">
                    <strong>Trade-Off:</strong> {q.tradeoff_explanation}
                  </p>
                )}
                {q.caveat_or_limitation && (
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    <strong>Caveat:</strong> {q.caveat_or_limitation}
                  </p>
                )}
                {q.follow_up_questions.length > 0 && (
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    <strong>Likely Follow-Ups:</strong> {q.follow_up_questions.join(" · ")}
                  </p>
                )}

                <div className="flex justify-end">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleSaveQuestion(q)}
                    className="rounded border border-[var(--accent-forest)] px-2.5 py-1 font-medium text-[var(--accent-forest)]"
                  >
                    Save Answer
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === "evidence" && (
          <div className="space-y-3">
            {detail.claims.map((cl) => (
              <div
                key={cl.id}
                className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 text-xs space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <StatusBadge label={cl.classification} tone={claimTone(cl.classification)} />
                    <StatusBadge label={cl.section_key} tone="sage" />
                    {cl.is_metric_claim && <StatusBadge label="Metric" tone="charcoal" />}
                    {cl.is_ownership_claim && <StatusBadge label="Ownership" tone="charcoal" />}
                    <span className="text-[11px] text-[var(--text-secondary)]">
                      Status: <strong>{cl.user_status}</strong>
                    </span>
                  </div>
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleReviewClaim(cl.id, "confirmed")}
                      className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-forest)]"
                    >
                      <Check className="h-3 w-3" />
                      Confirm
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleReviewClaim(cl.id, "rejected")}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px]"
                    >
                      <X className="h-3 w-3" />
                      Reject
                    </button>
                  </div>
                </div>
                <p className="font-medium text-[var(--text-primary)]">{cl.claim_text}</p>
                {cl.evidence_refs.length > 0 && (
                  <div className="text-[11px] text-[var(--text-secondary)]">
                    Sources:{" "}
                    {cl.evidence_refs.map((r, idx) => (
                      <span key={idx} className="mr-2">
                        [{r.source_type}] {r.title}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {tab === "versions" && (
          <div className="space-y-4 text-xs">
            <div className="space-y-2">
              <h3 className="flex items-center gap-1.5 font-semibold text-sm text-[var(--text-primary)]">
                <History className="h-4 w-4 text-[var(--accent-forest)]" />
                Deep-Dive Version History
              </h3>
              {detail.version_history.map((v) => (
                <div
                  key={v.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2"
                >
                  <div>
                    <strong>v{v.version_number}</strong> · <StatusBadge label={v.status} tone={statusTone(v.status)} />{" "}
                    {v.job_title ? `· Role: ${v.job_title}` : ""}{" "}
                    {v.is_stale ? "· [Stale]" : ""}
                  </div>
                  <button
                    type="button"
                    onClick={() => onSelectVersion(v.id)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-0.5"
                  >
                    <Eye className="h-3 w-3" />
                    {v.id === detail.id ? "Viewing" : "Inspect"}
                  </button>
                </div>
              ))}
            </div>
            <div className="border-t border-[var(--border-subtle)] pt-3 space-y-1">
              <h4 className="font-semibold text-[var(--text-secondary)]">Append-Only Audit Trail</h4>
              {detail.audit_logs.map((a) => (
                <div key={a.id} className="text-[11px] text-[var(--text-secondary)]">
                  <code>{a.action}</code> ({a.actor}) · {a.created_at}
                </div>
              ))}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
