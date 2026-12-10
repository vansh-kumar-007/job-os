import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import {
  FileText,
  Upload,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Download,
  ShieldCheck,
  Code2,
} from "lucide-react";
import {
  fetchResumePairDetail,
  listResumePairs,
  readFileAsBase64,
  reviewExtractedFact,
  uploadOriginalResume,
  type ResumeDocument,
  type ResumeExtractedFact,
  type ResumePairDetail,
  type ResumePairSummary,
} from "../api/resumes";
import { StatusBadge } from "../components/StatusBadge";
import { LatexCompilerStatusPanel } from "../components/LatexCompilerStatusPanel";
import { ResumePdfQaPanel } from "../components/ResumePdfQaPanel";
import { EmptyState, ErrorState } from "../components/StatePanels";

function DocMetaCard({
  doc,
  label,
}: {
  doc: ResumeDocument | null;
  label: string;
}) {
  if (!doc) {
    return (
      <div className="rounded-md border border-dashed border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 text-xs text-[var(--text-secondary)]">
        No <strong>{label}</strong> uploaded in this version yet. Upload independently above to
        attach it to this resume pair.
      </div>
    );
  }
  const pkgs = Array.isArray(doc.parsed_metadata?.packages)
    ? (doc.parsed_metadata.packages as Array<{ name: string; options?: string | null }>)
    : [];
  const docCls =
    typeof doc.parsed_metadata?.document_class === "string"
      ? doc.parsed_metadata.document_class
      : null;

  return (
    <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2.5 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold text-[var(--text-primary)]">
          {doc.file_kind === "pdf" ? (
            <FileText className="h-4 w-4 text-[var(--accent-forest)]" />
          ) : (
            <Code2 className="h-4 w-4 text-[var(--accent-forest)]" />
          )}
          <span>{doc.original_filename}</span>
          <StatusBadge label={doc.version_label} tone="forest" />
          <StatusBadge
            label={
              doc.is_scanned_suspect
                ? "Scanned — Manual Review"
                : `Extraction: ${doc.extraction_status}`
            }
            tone={doc.is_scanned_suspect ? "earth" : "sage"}
          />
        </div>
        <a
          href={`/api/v1${doc.download_url.replace(/^\/api\/v1/, "")}`}
          download={doc.original_filename}
          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1 text-xs font-medium hover:bg-[var(--bg-canvas)]"
        >
          <Download className="h-3.5 w-3.5" />
          Download Original
        </a>
      </div>

      <p className="text-[var(--text-secondary)]">
        <strong>Size:</strong> {(doc.file_size_bytes / 1024).toFixed(1)} KB ·{" "}
        <strong>MIME:</strong> {doc.mime_type}
        {doc.page_count !== null && ` · Pages: ${doc.page_count}`}
      </p>
      <p className="font-mono text-[11px] text-[var(--text-secondary)] break-all">
        <strong>SHA-256:</strong> {doc.sha256_checksum} · <strong>Path:</strong>{" "}
        {doc.stored_rel_path}
      </p>

      {doc.security_warnings.length > 0 && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 text-[11px] text-[#754B39]">
          <AlertTriangle className="inline h-3.5 w-3.5 mr-1" />
          {doc.security_warnings.join(" | ")}
        </div>
      )}

      {docCls && (
        <p className="text-[var(--text-secondary)]">
          <strong>Document Class:</strong> <code>{docCls}</code> ·{" "}
          <strong>Packages ({pkgs.length}):</strong>{" "}
          {pkgs.slice(0, 10).map((p) => p.name).join(", ") || "none"}
        </p>
      )}

      {doc.preview_urls.length > 0 && (
        <div className="space-y-1.5">
          <p className="font-medium text-[var(--text-primary)]">Visual Preview Pages (Poppler)</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            {doc.preview_urls.map((url, idx) => (
              <img
                key={url}
                src={url}
                alt={`Resume preview page ${idx + 1}`}
                className="w-full rounded border border-[var(--border-subtle)] bg-white object-contain max-h-72"
              />
            ))}
          </div>
        </div>
      )}

      {doc.extracted_text_preview && (
        <details className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2">
          <summary className="cursor-pointer font-medium text-[var(--text-primary)]">
            Inspect Extracted Text ({doc.extracted_text_preview.length} chars shown)
          </summary>
          <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-[11px] text-[var(--text-secondary)]">
            {doc.extracted_text_preview}
          </pre>
        </details>
      )}
    </div>
  );
}

export function ResumeVaultPage() {
  const [pairs, setPairs] = useState<ResumePairSummary[]>([]);
  const [selectedPair, setSelectedPair] = useState<ResumePairDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [attachToSelected, setAttachToSelected] = useState(true);
  const [versionTitle, setVersionTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [editedLabels, setEditedLabels] = useState<Record<number, string>>({});

  const loadVault = useCallback(async (preferPairId?: number) => {
    setLoading(true);
    setError(null);
    try {
      const list = await listResumePairs();
      setPairs(list);
      const targetId = preferPairId ?? list[0]?.id;
      if (targetId) {
        const detail = await fetchResumePairDetail(targetId);
        setSelectedPair(detail);
      } else {
        setSelectedPair(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Resume Vault.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadVault();
  }, [loadVault]);

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>, expectedKind: "pdf" | "tex") {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setUploading(true);
    setError(null);
    setFeedback(null);
    try {
      const b64 = await readFileAsBase64(file);
      const detail = await uploadOriginalResume({
        filename: file.name,
        content_base64: b64,
        file_kind: expectedKind,
        pair_id: attachToSelected && selectedPair ? selectedPair.id : undefined,
        title: versionTitle.trim() || undefined,
      });
      setVersionTitle("");
      setFeedback(
        `Stored immutable ${expectedKind.toUpperCase()} original (${detail.version_label}) in Career_Vault/Master_Resume.`,
      );
      await loadVault(detail.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to upload ${expectedKind} resume.`);
    } finally {
      setUploading(false);
    }
  }

  async function handleFactDecision(fact: ResumeExtractedFact, decision: "approve" | "reject") {
    setError(null);
    setFeedback(null);
    try {
      const edited = editedLabels[fact.id]?.trim();
      const updated = await reviewExtractedFact(fact.id, {
        decision,
        edited_label:
          decision === "approve" && edited && edited !== fact.label ? edited : undefined,
      });
      setFeedback(`Fact "${updated.label}" marked ${updated.review_status.replace("_", " ")}.`);
      if (selectedPair) {
        const detail = await fetchResumePairDetail(selectedPair.id);
        setSelectedPair(detail);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update extracted fact.");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            Resume Vault — Master PDF &amp; LaTeX Originals
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Store immutable original resumes in <code>D:\JobOS_Data\Career_Vault\Master_Resume</code>,
            inspect PDF vs .tex consistency statically without executing LaTeX, and review facts before
            promoting to your profile.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
          <ShieldCheck className="h-4 w-4 text-[var(--accent-forest)]" />
          <span>Non-executing TeX parser · Originals never overwritten</span>
        </div>
      </div>

      {/* Upload Controls */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <div>
            <label
              htmlFor="resume-version-title"
              className="block text-xs font-medium text-[var(--text-secondary)] mb-1"
            >
              Version Title (optional)
            </label>
            <input
              id="resume-version-title"
              type="text"
              placeholder="e.g., Master 2026 Backend Resume"
              value={versionTitle}
              onChange={(e) => setVersionTitle(e.target.value)}
              className="w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-[var(--text-primary)] pt-5">
            <input
              type="checkbox"
              checked={attachToSelected}
              onChange={(e) => setAttachToSelected(e.target.checked)}
            />
            Attach missing companion file to selected version (auto-creates new version if occupied)
          </label>
          <div className="flex flex-wrap items-end justify-end gap-2">
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3.5 py-2 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90">
              <Upload className="h-3.5 w-3.5" />
              {uploading ? "Uploading..." : "Upload Original PDF"}
              <input
                type="file"
                accept=".pdf,application/pdf"
                disabled={uploading}
                onChange={(e) => void handleFileUpload(e, "pdf")}
                className="hidden"
              />
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3.5 py-2 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]">
              <Upload className="h-3.5 w-3.5" />
              Upload Original .tex
              <input
                type="file"
                accept=".tex,text/x-tex"
                disabled={uploading}
                onChange={(e) => void handleFileUpload(e, "tex")}
                className="hidden"
              />
            </label>
          </div>
        </div>

        {feedback && (
          <div className="rounded border border-[#354C3C]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[#354C3C]">
            {feedback}
          </div>
        )}
        {error && <ErrorState title="Resume Vault Error" message={error} />}
      </section>

      {loading ? (
        <p className="text-sm text-[var(--text-secondary)]">Loading Resume Vault...</p>
      ) : pairs.length === 0 ? (
        <EmptyState
          title="No Original Resumes Uploaded Yet"
          description="Upload your original resume PDF and/or editable .tex source above. Original files are stored immutably outside Git with SHA-256 checksums."
        />
      ) : (
        <>
          {/* Version Selector */}
          <div className="flex flex-wrap items-center gap-2">
            {pairs.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => void loadVault(p.id)}
                className={`rounded-md border px-3 py-1.5 text-xs font-medium transition ${
                  selectedPair?.id === p.id
                    ? "border-[var(--accent-forest)] bg-[var(--accent-forest)] text-white"
                    : "border-[var(--border-subtle)] bg-[var(--bg-surface)] text-[var(--text-primary)]"
                }`}
              >
                {p.version_label}: {p.title}
              </button>
            ))}
          </div>

          {selectedPair && (
            <div className="space-y-6">
              {/* Side-by-side PDF & TEX cards */}
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                <DocMetaCard doc={selectedPair.pdf_document} label="Original Resume PDF" />
                <DocMetaCard doc={selectedPair.tex_document} label="Original LaTeX (.tex)" />
              </div>

              {/* PDF vs TEX Consistency Report */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
                    PDF vs LaTeX Source Consistency Check
                  </h2>
                  <StatusBadge
                    label={selectedPair.consistency_status.replace("_", " ")}
                    tone={selectedPair.consistency_status === "consistent" ? "forest" : "sage"}
                  />
                </div>
                {typeof selectedPair.consistency_report?.token_jaccard === "number" && (
                  <p className="text-[var(--text-secondary)]">
                    <strong>Token Similarity (Jaccard):</strong>{" "}
                    {Math.round(Number(selectedPair.consistency_report.token_jaccard) * 100)}% ·{" "}
                    <strong>.tex Text Recall in PDF:</strong>{" "}
                    {Math.round(Number(selectedPair.consistency_report.tex_in_pdf_recall ?? 0) * 100)}%
                  </p>
                )}
                <p className="text-[11px] text-[var(--text-secondary)]">
                  {String(
                    selectedPair.consistency_report?.visual_comparison_note ??
                      selectedPair.consistency_report?.note ??
                      "Upload both PDF and .tex to compare sections and links.",
                  )}
                </p>
              </section>

              {/* Extracted Facts Review Queue */}
              <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
                <div>
                  <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
                    Extracted Candidate Facts Review ({selectedPair.extracted_facts.length})
                  </h2>
                  <p className="text-xs text-[var(--text-secondary)]">
                    Unreviewed or rejected facts never alter your Career Vault. Approving a skill
                    adds it as <code>user_declared</code> without auto-promoting verification.
                  </p>
                </div>

                {selectedPair.extracted_facts.length === 0 ? (
                  <p className="text-xs text-[var(--text-secondary)]">
                    No facts extracted for this version (or scanned PDF flagged for manual entry).
                  </p>
                ) : (
                  <div className="space-y-2">
                    {selectedPair.extracted_facts.map((fact) => (
                      <div
                        key={fact.id}
                        className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                      >
                        <div className="flex-1 min-w-[240px] space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <StatusBadge label={fact.fact_type} tone="forest" />
                            <StatusBadge
                              label={`${fact.source_kind.toUpperCase()} p.${fact.page_number ?? 1}`}
                              tone="charcoal"
                            />
                            {fact.section_name && (
                              <span className="text-[11px] text-[var(--text-secondary)]">
                                Section: {fact.section_name}
                              </span>
                            )}
                            <StatusBadge
                              label={fact.review_status}
                              tone={fact.review_status === "approved" || fact.review_status === "edited_approved" ? "forest" : "sage"}
                            />
                          </div>
                          {fact.review_status === "pending_review" ? (
                            <input
                              type="text"
                              aria-label={`Fact label ${fact.id}`}
                              value={editedLabels[fact.id] ?? fact.label}
                              onChange={(e) =>
                                setEditedLabels((prev) => ({ ...prev, [fact.id]: e.target.value }))
                              }
                              className="w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs"
                            />
                          ) : (
                            <p className="font-medium text-[var(--text-primary)]">{fact.label}</p>
                          )}
                          {fact.source_excerpt && (
                            <p className="text-[11px] text-[var(--text-secondary)] italic">
                              Source: “{fact.source_excerpt}”
                            </p>
                          )}
                        </div>
                        {fact.review_status === "pending_review" && (
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => void handleFactDecision(fact, "approve")}
                              className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Approve
                            </button>
                            <button
                              type="button"
                              onClick={() => void handleFactDecision(fact, "reject")}
                              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-surface)]"
                            >
                              <XCircle className="h-3.5 w-3.5" />
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}
        </>
      )}

      <ResumePdfQaPanel
        targetKind="resume_document"
        targetId={selectedPair?.pdf_document?.id ?? null}
        targetLabel={selectedPair?.pdf_document?.original_filename ?? "Original PDF"}
      />

      <LatexCompilerStatusPanel />
    </div>
  );
}
