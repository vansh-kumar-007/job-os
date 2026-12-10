import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpenCheck,
  CheckCircle2,
  Download,
  FileCheck2,
  Link2,
  Play,
  Plus,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import {
  addCustomDictionaryTerm,
  deleteCustomDictionaryTerm,
  fetchPdfQaHistory,
  listCustomDictionary,
  qaReportDownloadUrl,
  runPdfQa,
  type CustomDictionaryTerm,
  type PageLimitPolicy,
  type PdfQaHistory,
  type QAOverallStatus,
} from "../api/resumeQa";
import { StatusBadge } from "./StatusBadge";

function qaStatusTone(status: QAOverallStatus): "forest" | "sage" | "earth" | "charcoal" {
  switch (status) {
    case "passed":
      return "forest";
    case "passed_with_warnings":
      return "sage";
    case "failed":
    case "blocked":
      return "earth";
    default:
      return "charcoal";
  }
}

interface ResumePdfQaPanelProps {
  targetKind: "tailored_version" | "resume_document";
  targetId: number | null;
  jobId?: number | null;
  targetLabel?: string;
  onQaCompleted?: () => void;
}

export function ResumePdfQaPanel({
  targetKind,
  targetId,
  jobId,
  targetLabel,
  onQaCompleted,
}: ResumePdfQaPanelProps) {
  const [history, setHistory] = useState<PdfQaHistory | null>(null);
  const [dictionary, setDictionary] = useState<CustomDictionaryTerm[]>([]);
  const [pagePolicy, setPagePolicy] = useState<PageLimitPolicy>("max_one_page");
  const [strictPageLimit, setStrictPageLimit] = useState(false);
  const [checkExternalLinks, setCheckExternalLinks] = useState(false);
  const [newWord, setNewWord] = useState("");
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!targetId) {
      setHistory(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [h, d] = await Promise.all([
        fetchPdfQaHistory(targetKind, targetId),
        listCustomDictionary().catch(() => []),
      ]);
      setHistory(h);
      setDictionary(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load PDF QA results.");
    } finally {
      setLoading(false);
    }
  }, [targetKind, targetId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  async function handleRunQa() {
    if (!targetId) return;
    setRunning(true);
    setError(null);
    try {
      await runPdfQa({
        target_kind: targetKind,
        tailored_version_id: targetKind === "tailored_version" ? targetId : undefined,
        resume_document_id: targetKind === "resume_document" ? targetId : undefined,
        job_id: jobId ?? undefined,
        page_limit_policy: pagePolicy,
        strict_page_limit: strictPageLimit,
        check_external_links: checkExternalLinks,
      });
      await loadData();
      onQaCompleted?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF QA execution failed.");
    } finally {
      setRunning(false);
    }
  }

  async function handleAcceptWord(word: string) {
    const cleaned = word.trim();
    if (!cleaned) return;
    setError(null);
    try {
      await addCustomDictionaryTerm({ term: cleaned, category: "user_custom" });
      setNewWord("");
      const updated = await listCustomDictionary();
      setDictionary(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add custom dictionary term.");
    }
  }

  async function handleDeleteWord(termId: number) {
    try {
      await deleteCustomDictionaryTerm(termId);
      setDictionary((prev) => prev.filter((t) => t.id !== termId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete dictionary term.");
    }
  }

  const latest = history?.latest_run ?? null;

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <FileCheck2 className="h-4 w-4 text-[var(--accent-forest)]" />
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Resume PDF Quality Assurance (QA Suite)
            </h2>
            {latest && (
              <StatusBadge
                label={latest.overall_status.replaceAll("_", " ")}
                tone={qaStatusTone(latest.overall_status)}
              />
            )}
            {latest?.is_stale_hash && (
              <StatusBadge label="Stale Hash — Re-run Required" tone="earth" />
            )}
          </div>
          <p className="text-xs text-[var(--text-secondary)]">
            {targetLabel ? `${targetLabel} · ` : ""}
            Validates readable text layer, hyperlinks, configurable page limit, offline spelling,
            and non-ATS JD keyword presence without altering source PDFs.
          </p>
        </div>

        <button
          type="button"
          disabled={!targetId || running}
          onClick={() => void handleRunQa()}
          className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-white disabled:opacity-50"
        >
          <Play className="h-3.5 w-3.5" />
          {running ? "Running PDF QA..." : "Run PDF QA"}
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs">
        <label className="flex items-center gap-1.5 text-[var(--text-secondary)]">
          Page Policy:
          <select
            aria-label="Page Limit Policy"
            value={pagePolicy}
            onChange={(e) => setPagePolicy(e.target.value as PageLimitPolicy)}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs text-[var(--text-primary)]"
          >
            <option value="exact_one_page">Exactly 1 page</option>
            <option value="max_one_page">Max 1 page</option>
            <option value="max_two_pages">Max 2 pages</option>
            <option value="no_strict_limit">No strict limit</option>
          </select>
        </label>
        <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
          <input
            type="checkbox"
            checked={strictPageLimit}
            onChange={(e) => setStrictPageLimit(e.target.checked)}
          />
          Strict Page Blocker
        </label>
        <label className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
          <input
            type="checkbox"
            checked={checkExternalLinks}
            onChange={(e) => setCheckExternalLinks(e.target.checked)}
          />
          Check External URLs (SSRF/Robots Safe)
        </label>
      </div>

      {error && (
        <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24]">
          {error}
        </div>
      )}

      {!targetId ? (
        <p className="text-xs text-[var(--text-secondary)]">
          Select or compile a PDF resume version first to run PDF QA diagnostics.
        </p>
      ) : loading ? (
        <p className="text-xs text-[var(--text-secondary)]">Loading PDF QA history...</p>
      ) : !latest ? (
        <p className="text-xs text-[var(--text-secondary)]">
          No PDF QA run recorded for the current PDF yet. Click <strong>Run PDF QA</strong> to
          validate document integrity, links, spelling, and keyword coverage.
        </p>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="font-mono-tabular text-[var(--text-secondary)]">
              Run #{latest.id} · Pages: {latest.page_count ?? "?"} · SHA256:{" "}
              {latest.pdf_sha256.slice(0, 12)}…
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {latest.json_report_rel_path && (
                <a
                  href={qaReportDownloadUrl(latest.id, "json")}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                >
                  <Download className="h-3 w-3" />
                  JSON Report
                </a>
              )}
              {latest.markdown_report_rel_path && (
                <a
                  href={qaReportDownloadUrl(latest.id, "markdown")}
                  className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--text-primary)]"
                >
                  <Download className="h-3 w-3" />
                  Markdown Report
                </a>
              )}
            </div>
          </div>

          {latest.blocking_errors.length > 0 && (
            <div className="rounded border border-[#C44536] bg-[#FDF2F2] px-3 py-2 text-xs text-[#8E2E24] space-y-1">
              <div className="flex items-center gap-1.5 font-semibold">
                <ShieldAlert className="h-3.5 w-3.5" />
                Blocking QA Errors ({latest.blocking_errors.length})
              </div>
              {latest.blocking_errors.map((errMsg, idx) => (
                <p key={idx}>• {errMsg}</p>
              ))}
            </div>
          )}

          <div className="grid gap-2 md:grid-cols-2">
            {latest.checks.map((chk) => (
              <div
                key={chk.check_key}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[var(--text-primary)]">{chk.title}</span>
                  <StatusBadge
                    label={chk.status}
                    tone={
                      chk.status === "passed"
                        ? "forest"
                        : chk.status === "warning"
                          ? "sage"
                          : chk.status === "not_applicable"
                            ? "charcoal"
                            : "earth"
                    }
                  />
                </div>
                <p className="text-[var(--text-secondary)]">{chk.summary}</p>
                {chk.details.length > 0 && (
                  <ul className="space-y-0.5 text-[11px] text-[#7B4B24]">
                    {chk.details.slice(0, 4).map((d, idx) => (
                      <li key={idx}>• {d}</li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>

          {latest.hyperlinks.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <Link2 className="h-3.5 w-3.5" />
                Extracted Hyperlinks ({latest.hyperlinks.length})
              </div>
              <ul className="space-y-1 text-xs">
                {latest.hyperlinks.map((lk, idx) => (
                  <li
                    key={idx}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                  >
                    <span className="font-mono-tabular text-[11px] text-[var(--text-primary)] break-all">
                      p.{lk.page_number} · {lk.destination_url}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <StatusBadge
                        label={lk.validation_status.replaceAll("_", " ")}
                        tone={
                          lk.validation_status === "valid_syntax" ||
                          lk.validation_status === "reachable" ||
                          lk.validation_status === "internal_dest"
                            ? "forest"
                            : lk.validation_status === "malformed" ||
                                lk.validation_status === "broken_not_found" ||
                                lk.validation_status === "ssrf_blocked"
                              ? "earth"
                              : "sage"
                        }
                      />
                      {lk.failure_reason && (
                        <span className="text-[11px] text-[#8E2E24]">{lk.failure_reason}</span>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {latest.spelling_findings.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <BookOpenCheck className="h-3.5 w-3.5" />
                Offline Spelling Suggestions ({latest.spelling_findings.length})
              </div>
              <ul className="space-y-1.5 text-xs">
                {latest.spelling_findings.map((sp, idx) => (
                  <li
                    key={`${sp.word}-${idx}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
                  >
                    <div>
                      <span className="font-mono-tabular font-semibold text-[var(--text-primary)]">
                        {sp.word}
                      </span>{" "}
                      <span className="text-[11px] text-[var(--text-secondary)]">
                        (p.{sp.page_number}, {sp.kind.replaceAll("_", " ")})
                      </span>
                      {sp.suggestions.length > 0 && (
                        <span className="ml-2 text-[11px] text-[#2B4633]">
                          Suggestions: {sp.suggestions.join(", ")}
                        </span>
                      )}
                      <div className="text-[11px] text-[var(--text-secondary)] italic">
                        “…{sp.context_excerpt}…”
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => void handleAcceptWord(sp.word)}
                      className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-[11px] text-[var(--accent-forest)] hover:bg-[var(--bg-surface)]"
                    >
                      <CheckCircle2 className="h-3 w-3" />
                      Accept to Dictionary
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {latest.coverage_report && (
            <div className="rounded border border-[#D4B896] bg-[#FAF6EF] p-3 space-y-2 text-xs text-[#6E4925]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">
                  JD Keyword Coverage Report ({latest.coverage_report.matched_count}/
                  {latest.coverage_report.total_requirements} —{" "}
                  {latest.coverage_report.coverage_pct}%)
                </span>
                <StatusBadge label="Non-ATS Text Presence" tone="charcoal" />
              </div>
              <p>{latest.coverage_report.disclaimer}</p>
              {latest.coverage_report.evidenced_but_missing_from_pdf.length > 0 && (
                <p>
                  <strong>Verified Evidence Missing in PDF:</strong>{" "}
                  {latest.coverage_report.evidenced_but_missing_from_pdf.join(", ")}
                </p>
              )}
              {latest.coverage_report.in_pdf_without_verified_evidence.length > 0 && (
                <p className="text-[#8E2E24]">
                  <AlertTriangle className="inline h-3.5 w-3.5 mr-1" />
                  <strong>In PDF Without Verified Evidence:</strong>{" "}
                  {latest.coverage_report.in_pdf_without_verified_evidence.join(", ")}
                </p>
              )}
              {latest.coverage_report.missing_keywords.length > 0 && (
                <p>
                  <strong>Missing JD Keywords (never add without evidence):</strong>{" "}
                  {latest.coverage_report.missing_keywords.join(", ")}
                </p>
              )}
            </div>
          )}

          {latest.extracted_text_preview && (
            <details className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-xs">
              <summary className="cursor-pointer font-medium text-[var(--text-primary)]">
                Extracted PDF Text Preview ({latest.text_char_count} chars)
              </summary>
              <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-sans text-[11px] text-[var(--text-secondary)]">
                {latest.extracted_text_preview}
              </pre>
            </details>
          )}
        </div>
      )}

      <div className="border-t border-[var(--border-subtle)] pt-3 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="font-medium text-[var(--text-primary)]">
            Custom Spelling Vocabulary ({dictionary.length})
          </span>
          <div className="flex items-center gap-1.5">
            <input
              type="text"
              placeholder="Add custom word (e.g. LangGraph)"
              value={newWord}
              onChange={(e) => setNewWord(e.target.value)}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs text-[var(--text-primary)]"
            />
            <button
              type="button"
              onClick={() => void handleAcceptWord(newWord)}
              className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-1 text-xs text-[var(--accent-forest)]"
            >
              <Plus className="h-3 w-3" />
              Add Term
            </button>
          </div>
        </div>
        {dictionary.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {dictionary.map((d) => (
              <span
                key={d.id}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
              >
                {d.term}
                <button
                  type="button"
                  aria-label={`Delete dictionary word ${d.term}`}
                  onClick={() => void handleDeleteWord(d.id)}
                  className="text-[var(--text-secondary)] hover:text-[#8E2E24]"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
