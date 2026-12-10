import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  Download,
  ExternalLink,
  FileText,
  Save,
  Sparkles,
} from "lucide-react";
import {
  approveCoverLetter,
  coverLetterFileUrl,
  editCoverLetter,
  fetchCoverLetterWorkspace,
  generateCoverLetter,
  type CoverLetterItem,
  type CoverLetterTone,
  type CoverLetterWorkspace,
} from "../api/coverLetters";
import { StatusBadge } from "./StatusBadge";

interface CoverLetterPanelProps {
  jobId: number;
}

export function CoverLetterPanel({ jobId }: CoverLetterPanelProps) {
  const [workspace, setWorkspace] = useState<CoverLetterWorkspace | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [tone, setTone] = useState<CoverLetterTone>("professional_direct");
  const [motivation, setMotivation] = useState("");
  const [includeLikely, setIncludeLikely] = useState(true);
  const [useOllama, setUseOllama] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const selectedIdRef = useRef<number | null>(null);
  const [draftEditor, setDraftEditor] = useState("");
  const [showOriginal, setShowOriginal] = useState(false);
  const [allowUngroundedAck, setAllowUngroundedAck] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [copiedNotice, setCopiedNotice] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const ws = await fetchCoverLetterWorkspace(jobId);
      setWorkspace(ws);
      if (ws.cover_letters.length > 0) {
        const curId = selectedIdRef.current;
        const active =
          ws.cover_letters.find((c) => c.id === curId) ?? ws.cover_letters[0];
        selectedIdRef.current = active.id;
        setSelectedId(active.id);
        setDraftEditor(active.active_content_md);
      } else {
        selectedIdRef.current = null;
        setSelectedId(null);
        setDraftEditor("");
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load cover letter workspace.",
      );
    } finally {
      setLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  const activeLetter: CoverLetterItem | null =
    workspace?.cover_letters.find((c) => c.id === selectedId) ??
    workspace?.cover_letters[0] ??
    null;

  function handleSelectVersion(id: number) {
    selectedIdRef.current = id;
    setSelectedId(id);
    const match = workspace?.cover_letters.find((c) => c.id === id);
    if (match) {
      setDraftEditor(match.active_content_md);
      setAllowUngroundedAck(false);
    }
  }

  async function handleGenerate() {
    setGenerating(true);
    setError(null);
    try {
      const created = await generateCoverLetter(jobId, {
        tone,
        user_motivation: motivation.trim() || undefined,
        include_likely_company_claims: includeLikely,
        exclude_unverified_company_claims: true,
        use_local_ollama: useOllama,
      });
      selectedIdRef.current = created.id;
      setSelectedId(created.id);
      setDraftEditor(created.active_content_md);
      setAllowUngroundedAck(false);
      await loadWorkspace();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to generate cover letter.",
      );
    } finally {
      setGenerating(false);
    }
  }

  async function handleSaveEdit() {
    if (!activeLetter) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await editCoverLetter(jobId, activeLetter.id, {
        user_edited_content_md: draftEditor,
      });
      setDraftEditor(updated.active_content_md);
      setAllowUngroundedAck(false);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save manual edit.");
    } finally {
      setSaving(false);
    }
  }

  async function handleApproval(approve: boolean) {
    if (!activeLetter) return;
    setSaving(true);
    setError(null);
    try {
      await approveCoverLetter(jobId, activeLetter.id, {
        approve,
        allow_ungrounded_ack: allowUngroundedAck,
        reason: approve ? undefined : rejectReason.trim() || undefined,
      });
      setRejectReason("");
      await loadWorkspace();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Cover letter decision failed.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleCopy() {
    if (!activeLetter) return;
    const textToCopy = draftEditor.trim() || activeLetter.active_content_txt;
    try {
      await navigator.clipboard.writeText(textToCopy);
      setCopiedNotice(true);
      setTimeout(() => setCopiedNotice(false), 1800);
    } catch {
      setError("Clipboard copy failed in this browser context.");
    }
  }

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileText className="h-4 w-4 text-[var(--accent-forest)]" />
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Evidence-Backed Cover Letter Generator
            </h2>
            {workspace && workspace.approved_tailored_versions_count > 0 && (
              <StatusBadge
                label={`${workspace.approved_tailored_versions_count} Approved Resume Version(s)`}
                tone="forest"
              />
            )}
            {workspace && (
              <StatusBadge
                label={`Company Research: ${workspace.verified_claims_available} Verified · ${workspace.likely_claims_available} Likely · ${workspace.unverified_claims_excluded} Unverified Excluded`}
                tone={workspace.verified_claims_available > 0 ? "forest" : "sage"}
              />
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            Grounded strictly in verified Career Vault evidence, approved resume versions,
            source-attributed company research, and explicit user motivation. Never auto-sends.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="Cover Letter Tone"
            value={tone}
            onChange={(e) => setTone(e.target.value as CoverLetterTone)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
          >
            <option value="professional_direct">Tone: Professional Direct</option>
            <option value="confident_natural">Tone: Confident Natural</option>
            <option value="concise">Tone: Concise</option>
          </select>
          <button
            type="button"
            disabled={generating}
            onClick={() => void handleGenerate()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {generating ? "Drafting..." : "Generate Cover Letter"}
          </button>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-12">
        <div className="md:col-span-8">
          <label className="block text-[11px] font-medium text-[var(--text-secondary)] mb-1">
            Explicit Motivation Note (optional — omitted cleanly if left blank)
          </label>
          <input
            type="text"
            value={motivation}
            onChange={(e) => setMotivation(e.target.value)}
            placeholder="e.g., Interested in applying reliable Python ML services to Meridian Labs' real-time pipeline."
            className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-xs"
          />
        </div>
        <div className="md:col-span-4 flex flex-col justify-end gap-1.5 text-xs text-[var(--text-secondary)]">
          <label className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={includeLikely}
              onChange={(e) => setIncludeLikely(e.target.checked)}
            />
            Include &apos;Likely&apos; claims (explicitly hedged)
          </label>
          <label className="inline-flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={useOllama}
              onChange={(e) => setUseOllama(e.target.checked)}
            />
            Optional Local Ollama Polish (Private)
          </label>
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24]">
          {error}
        </div>
      )}

      {loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading cover letters...</p>
      ) : activeLetter ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-3 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <select
                aria-label="Cover Letter Version"
                value={activeLetter.id}
                onChange={(e) => handleSelectVersion(Number(e.target.value))}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs"
              >
                {workspace?.cover_letters.map((cl) => (
                  <option key={cl.id} value={cl.id}>
                    v{cl.version_number} ({cl.tone}, {cl.review_status})
                  </option>
                ))}
              </select>
              <StatusBadge
                label={
                  activeLetter.approved_by_user
                    ? `APPROVED (${activeLetter.review_status})`
                    : `${activeLetter.review_status.toUpperCase()} (Unapproved)`
                }
                tone={activeLetter.approved_by_user ? "forest" : "earth"}
              />
              {activeLetter.user_edited_content_md && (
                <StatusBadge label="User Edited (Original Preserved)" tone="sage" />
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleCopy()}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
              >
                <Copy className="h-3 w-3" />
                {copiedNotice ? "Copied" : "Copy Text"}
              </button>
              <a
                href={coverLetterFileUrl(activeLetter.id, "md")}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
              >
                <Download className="h-3 w-3" />
                .md
              </a>
              <a
                href={coverLetterFileUrl(activeLetter.id, "txt")}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
              >
                <Download className="h-3 w-3" />
                .txt
              </a>
              <a
                href={coverLetterFileUrl(activeLetter.id, "manifest")}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
              >
                <Download className="h-3 w-3" />
                manifest.json
              </a>
            </div>
          </div>

          {activeLetter.warnings.length > 0 && (
            <div className="rounded border border-[#D4B896] bg-[#FDF6EC] px-3 py-2 text-xs text-[#7B4B24] space-y-1">
              {activeLetter.warnings.map((w, i) => (
                <div key={i} className="flex items-start gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 mt-0.5 shrink-0" />
                  <span>{w}</span>
                </div>
              ))}
            </div>
          )}

          {activeLetter.ungrounded_sentences.length > 0 && (
            <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24] space-y-1">
              <div className="font-semibold">
                Ungrounded Claims Flagged ({activeLetter.ungrounded_sentences.length}):
              </div>
              <ul className="list-disc pl-4 space-y-0.5">
                {activeLetter.ungrounded_sentences.map((s, idx) => (
                  <li key={idx}>{s}</li>
                ))}
              </ul>
              <label className="inline-flex items-center gap-1.5 pt-1 text-[11px]">
                <input
                  type="checkbox"
                  checked={allowUngroundedAck}
                  onChange={(e) => setAllowUngroundedAck(e.target.checked)}
                />
                I verified these statements manually despite ungrounded flags.
              </label>
            </div>
          )}

          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-[var(--text-primary)]">
                Editable Cover Letter Draft (Markdown / Plain Text Synced)
              </span>
              {activeLetter.user_edited_content_md && (
                <button
                  type="button"
                  onClick={() => setShowOriginal((prev) => !prev)}
                  className="text-[11px] underline text-[var(--accent-forest)]"
                >
                  {showOriginal ? "Hide Untouched Generated Original" : "View Untouched Generated Original"}
                </button>
              )}
            </div>
            <textarea
              aria-label="Cover Letter Draft Editor"
              rows={11}
              value={draftEditor}
              onChange={(e) => setDraftEditor(e.target.value)}
              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-sans text-xs text-[var(--text-primary)]"
            />
            {showOriginal && (
              <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-1">
                <div className="text-[11px] font-semibold text-[var(--text-secondary)]">
                  Immutable Original Generated Draft (sha256: {activeLetter.generated_sha256.slice(0, 12)}…)
                </div>
                <pre className="whitespace-pre-wrap text-xs text-[var(--text-secondary)]">
                  {activeLetter.generated_content_md}
                </pre>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleSaveEdit()}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] disabled:opacity-50"
                >
                  <Save className="h-3 w-3" />
                  Save Manual Edit
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleApproval(true)}
                  className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white disabled:opacity-50"
                >
                  <Check className="h-3 w-3" />
                  Approve Cover Letter
                </button>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <input
                  type="text"
                  value={rejectReason}
                  onChange={(e) => setRejectReason(e.target.value)}
                  placeholder="Rejection reason..."
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                />
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void handleApproval(false)}
                  className="rounded border border-[#C44536] px-2.5 py-1 text-xs text-[#8E2E24] disabled:opacity-50"
                >
                  Reject
                </button>
              </div>
            </div>
          </div>

          <div className="grid gap-3 md:grid-cols-2 border-t border-[var(--border-subtle)] pt-3 text-xs">
            <div className="space-y-1.5">
              <div className="font-semibold text-[var(--text-primary)]">
                Cited Candidate Evidence ({activeLetter.evidence_manifest.length})
              </div>
              <ul className="space-y-1 max-h-40 overflow-y-auto">
                {activeLetter.evidence_manifest.map((ev) => (
                  <li
                    key={ev.evidence_key}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px]"
                  >
                    <span className="font-semibold">{ev.source_title}</span>{" "}
                    <span className="text-[var(--text-secondary)]">
                      [{ev.source_type} · {ev.verification_level}]
                    </span>
                    {ev.supporting_excerpt && (
                      <div className="text-[var(--text-secondary)]">{ev.supporting_excerpt}</div>
                    )}
                  </li>
                ))}
              </ul>
            </div>

            <div className="space-y-1.5">
              <div className="font-semibold text-[var(--text-primary)]">
                Company Claim Attribution &amp; URLs ({activeLetter.company_claims.length})
              </div>
              {activeLetter.company_claims.length === 0 ? (
                <p className="text-[11px] text-[var(--text-secondary)]">
                  No company research claims recorded yet.
                </p>
              ) : (
                <ul className="space-y-1 max-h-40 overflow-y-auto">
                  {activeLetter.company_claims.map((cl) => (
                    <li
                      key={cl.claim_id}
                      className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 text-[11px] space-y-0.5"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge
                          label={cl.confidence_level}
                          tone={
                            cl.confidence_level === "Verified"
                              ? "forest"
                              : cl.confidence_level === "Likely"
                                ? "earth"
                                : "charcoal"
                          }
                        />
                        <StatusBadge
                          label={cl.included_in_draft ? "Included" : "Excluded"}
                          tone={cl.included_in_draft ? "forest" : "sage"}
                        />
                      </div>
                      <div>{cl.claim_text}</div>
                      {cl.exclusion_reason && (
                        <div className="text-[#7B4B24]">{cl.exclusion_reason}</div>
                      )}
                      <a
                        href={cl.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-[var(--accent-forest)] underline break-all"
                      >
                        <ExternalLink className="h-3 w-3 shrink-0" />
                        {cl.source_url}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </div>
      ) : (
        <p className="text-xs text-[var(--text-secondary)]">
          No cover letter generated yet for this job. Choose a tone and click{" "}
          <strong>Generate Cover Letter</strong>.
        </p>
      )}
    </section>
  );
}
