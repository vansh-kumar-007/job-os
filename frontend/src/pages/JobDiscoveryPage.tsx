import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Globe, FileText, Trash2, AlertTriangle, ExternalLink } from "lucide-react";
import {
  browseJobs,
  createJob,
  deleteJob,
  fetchJobDetail,
  parseJobText,
  previewJobUrl,
  type EmploymentType,
  type JobDetail,
  type JobImportPreview,
  type JobItem,
  type SalaryPeriod,
  type WorkMode,
} from "../api/jobs";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { PaginationBar } from "../components/list/PaginationBar";
import { EmptyState, ErrorState, TableSkeleton } from "../components/StatePanels";
import { AtsBoardPanel } from "../components/AtsBoardPanel";
import { CsvImportPanel } from "../components/CsvImportPanel";
import { DedupReviewPanel } from "../components/DedupReviewPanel";
import { FeedSourcesPanel } from "../components/FeedSourcesPanel";
import { StatusBadge } from "../components/StatusBadge";

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

interface ReviewFormState {
  title: string;
  company_name: string;
  canonical_url: string;
  location: string;
  work_mode: WorkMode;
  employment_type: EmploymentType;
  yoe_min: string;
  yoe_max: string;
  min_cgpa: string;
  grad_years: string;
  allowed_degrees: string;
  extracted_skills: string;
  salary_disclosed: boolean;
  salary_min: string;
  salary_max: string;
  salary_currency: string;
  salary_period: SalaryPeriod;
  jd_raw_text: string;
  allow_duplicate: boolean;
}

function previewToReviewForm(preview: JobImportPreview, fallbackRaw?: string): ReviewFormState {
  const d = preview.draft;
  return {
    title: d.title ?? "",
    company_name: d.company_name ?? "",
    canonical_url: d.canonical_url ?? "",
    location: d.location ?? "",
    work_mode: d.work_mode,
    employment_type: d.employment_type,
    yoe_min: d.yoe_min !== null ? String(d.yoe_min) : "",
    yoe_max: d.yoe_max !== null ? String(d.yoe_max) : "",
    min_cgpa: d.min_cgpa !== null ? String(d.min_cgpa) : "",
    grad_years: d.eligible_grad_years.join(", "),
    allowed_degrees: d.allowed_degrees.join(", "),
    extracted_skills: d.extracted_skills.join(", "),
    salary_disclosed: d.salary_disclosed,
    salary_min: d.salary_min !== null ? String(d.salary_min) : "",
    salary_max: d.salary_max !== null ? String(d.salary_max) : "",
    salary_currency: d.salary_currency ?? "",
    salary_period: d.salary_period ?? "unspecified",
    jd_raw_text: d.jd_raw_text || fallbackRaw || "",
    allow_duplicate: false,
  };
}

export function JobDiscoveryPage() {
  const [jobs, setJobs] = useState<JobItem[]>([]);
  const [selectedJob, setSelectedJob] = useState<JobDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Import panel tabs
  const [importTab, setImportTab] = useState<"url" | "paste">("paste");
  const [urlInput, setUrlInput] = useState("");
  const [rawPasteInput, setRawPasteInput] = useState("");
  const [pasteSourceUrl, setPasteSourceUrl] = useState("");
  const [previewLoading, setPreviewLoading] = useState(false);

  // Parsed review draft
  const [previewResult, setPreviewResult] = useState<JobImportPreview | null>(null);
  const [reviewForm, setReviewForm] = useState<ReviewFormState | null>(null);
  const [savingJob, setSavingJob] = useState(false);

  // URL-synced Filters, Sorting & Pagination
  const [searchParams, setSearchParams] = useSearchParams();
  const [searchQuery, setSearchQuery] = useState(() => searchParams.get("q") ?? "");
  const [workModeFilter, setWorkModeFilter] = useState<WorkMode | "">(
    () => (searchParams.get("work_mode") as WorkMode | "") ?? "",
  );
  const [eligibilityFilter, setEligibilityFilter] = useState(
    () => searchParams.get("eligibility") ?? "",
  );
  const [fitTierFilter, setFitTierFilter] = useState(() => searchParams.get("fit_tier") ?? "");
  const [skillFilter, setSkillFilter] = useState(() => searchParams.get("skill") ?? "");
  const [sourceFilter, setSourceFilter] = useState(
    () => searchParams.get("source_provider") ?? "",
  );
  const [jobStatusFilter, setJobStatusFilter] = useState(
    () => searchParams.get("job_status") ?? "",
  );
  const [sortBy, setSortBy] = useState(() => searchParams.get("sort_by") ?? "created_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">(
    () => (searchParams.get("sort_order") === "asc" ? "asc" : "desc"),
  );
  const [page, setPage] = useState(() => Math.max(1, Number(searchParams.get("page") || "1")));
  const [pageSize, setPageSize] = useState(20);
  const [totalJobs, setTotalJobs] = useState(0);
  const [deleteTarget, setDeleteTarget] = useState<JobItem | null>(null);

  const hasActiveFilters = Boolean(
    searchQuery.trim() ||
      workModeFilter ||
      eligibilityFilter ||
      fitTierFilter ||
      skillFilter.trim() ||
      sourceFilter ||
      jobStatusFilter,
  );

  const clearJobFilters = () => {
    setSearchQuery("");
    setWorkModeFilter("");
    setEligibilityFilter("");
    setFitTierFilter("");
    setSkillFilter("");
    setSourceFilter("");
    setJobStatusFilter("");
    setSortBy("created_at");
    setSortOrder("desc");
    setPage(1);
    setSearchParams({}, { replace: true });
  };

  useEffect(() => {
    const next = new URLSearchParams();
    if (searchQuery.trim()) next.set("q", searchQuery.trim());
    if (workModeFilter) next.set("work_mode", workModeFilter);
    if (eligibilityFilter) next.set("eligibility", eligibilityFilter);
    if (fitTierFilter) next.set("fit_tier", fitTierFilter);
    if (skillFilter.trim()) next.set("skill", skillFilter.trim());
    if (sourceFilter) next.set("source_provider", sourceFilter);
    if (jobStatusFilter) next.set("job_status", jobStatusFilter);
    if (sortBy !== "created_at") next.set("sort_by", sortBy);
    if (sortOrder !== "desc") next.set("sort_order", sortOrder);
    if (page > 1) next.set("page", String(page));
    setSearchParams(next, { replace: true });
  }, [
    searchQuery,
    workModeFilter,
    eligibilityFilter,
    fitTierFilter,
    skillFilter,
    sourceFilter,
    jobStatusFilter,
    sortBy,
    sortOrder,
    page,
    setSearchParams,
  ]);

  const [showAtsPanel, setShowAtsPanel] = useState(false);
  const [showFeedsPanel, setShowFeedsPanel] = useState(false);
  const [showCsvPanel, setShowCsvPanel] = useState(false);
  const [showDedupPanel, setShowDedupPanel] = useState(false);

  const loadJobs = useCallback(
    async (selectId?: number | null) => {
      setLoading(true);
      setError(null);
      try {
        const res = await browseJobs({
          q: searchQuery,
          work_mode: workModeFilter,
          eligibility: eligibilityFilter || undefined,
          fit_tier: fitTierFilter || undefined,
          skill: skillFilter || undefined,
          source_provider: sourceFilter || undefined,
          job_status: jobStatusFilter || undefined,
          sort_by: sortBy,
          sort_order: sortOrder,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        });
        setJobs(res.items);
        setTotalJobs(res.total);
        const list = res.items;
        const targetId =
          selectId !== undefined ? selectId : selectedJob?.id ?? list[0]?.id ?? null;
        if (targetId && list.some((item) => item.id === targetId)) {
          const detail = await fetchJobDetail(targetId);
          setSelectedJob(detail);
        } else if (list.length === 0) {
          setSelectedJob(null);
        } else if (targetId === null && list.length > 0) {
          const detail = await fetchJobDetail(list[0].id);
          setSelectedJob(detail);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load saved jobs.");
      } finally {
        setLoading(false);
      }
    },
    [
      searchQuery,
      workModeFilter,
      eligibilityFilter,
      fitTierFilter,
      skillFilter,
      sourceFilter,
      jobStatusFilter,
      sortBy,
      sortOrder,
      page,
      pageSize,
      selectedJob?.id,
    ],
  );

  useEffect(() => {
    void loadJobs();
  }, [loadJobs]);

  const handlePreviewUrl = async (e: FormEvent) => {
    e.preventDefault();
    setPreviewLoading(true);
    setFeedback(null);
    try {
      const res = await previewJobUrl(urlInput.trim());
      setPreviewResult(res);
      if (res.fetch_status === "fetched") {
        setReviewForm(previewToReviewForm(res));
      } else {
        // Explicit honest fallback to manual JD paste
        setPasteSourceUrl(res.draft.canonical_url ?? urlInput.trim());
        setImportTab("paste");
        setReviewForm(null);
        setFeedback({
          kind: "err",
          text:
            res.warnings[0] ??
            "URL could not be fetched directly. Please copy and paste the raw job description below.",
        });
      }
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "URL preview failed.",
      });
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleParseText = async (e: FormEvent) => {
    e.preventDefault();
    setPreviewLoading(true);
    setFeedback(null);
    try {
      const res = await parseJobText({
        jd_raw_text: rawPasteInput,
        source_url: pasteSourceUrl.trim() || null,
      });
      setPreviewResult(res);
      setReviewForm(previewToReviewForm(res, rawPasteInput));
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to parse raw job description.",
      });
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleSaveReviewedJob = async (e: FormEvent) => {
    e.preventDefault();
    if (!reviewForm || !previewResult) return;
    setSavingJob(true);
    setFeedback(null);

    const parsedYears = splitCsv(reviewForm.grad_years)
      .map((y) => Number.parseInt(y, 10))
      .filter((n) => Number.isFinite(n));

    try {
      const saved = await createJob({
        title: reviewForm.title.trim(),
        company_name: reviewForm.company_name.trim(),
        canonical_url: reviewForm.canonical_url.trim() || null,
        location: reviewForm.location.trim() || null,
        work_mode: reviewForm.work_mode,
        employment_type: reviewForm.employment_type,
        yoe_min: reviewForm.yoe_min.trim() ? Number.parseFloat(reviewForm.yoe_min) : null,
        yoe_max: reviewForm.yoe_max.trim() ? Number.parseFloat(reviewForm.yoe_max) : null,
        salary_disclosed: reviewForm.salary_disclosed,
        salary_min:
          reviewForm.salary_disclosed && reviewForm.salary_min.trim()
            ? Number.parseFloat(reviewForm.salary_min)
            : null,
        salary_max:
          reviewForm.salary_disclosed && reviewForm.salary_max.trim()
            ? Number.parseFloat(reviewForm.salary_max)
            : null,
        salary_currency: reviewForm.salary_disclosed
          ? reviewForm.salary_currency.trim() || null
          : null,
        salary_period: reviewForm.salary_period,
        min_cgpa: reviewForm.min_cgpa.trim() ? Number.parseFloat(reviewForm.min_cgpa) : null,
        eligible_grad_years: parsedYears,
        allowed_degrees: splitCsv(reviewForm.allowed_degrees),
        extracted_skills: splitCsv(reviewForm.extracted_skills),
        jd_raw_text: reviewForm.jd_raw_text,
        jd_parsed: { sections: previewResult.draft.sections },
        import_method: previewResult.import_method,
        allow_duplicate: reviewForm.allow_duplicate,
      });
      setPreviewResult(null);
      setReviewForm(null);
      setRawPasteInput("");
      setUrlInput("");
      setPasteSourceUrl("");
      setFeedback({
        kind: "ok",
        text: saved.workspace_jd_path
          ? `Saved "${saved.title}" at ${saved.company_name} and archived JD at ${saved.workspace_jd_path}.`
          : `Saved "${saved.title}" at ${saved.company_name}. Raw JD preserved verbatim.`,
      });
      await loadJobs(saved.id);
      setSelectedJob(saved);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save job posting.",
      });
    } finally {
      setSavingJob(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    const label = `${deleteTarget.title} (${deleteTarget.company_name})`;
    setDeleteTarget(null);
    try {
      await deleteJob(id);
      setFeedback({ kind: "ok", text: `Deleted job "${label}".` });
      await loadJobs(selectedJob?.id === id ? null : selectedJob?.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete job.",
      });
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
          Manual Job Import &amp; JD Workbench
        </h1>
        <p className="mt-1 text-sm text-[var(--text-secondary)]">
          Import roles via permitted public URL fetch or direct raw JD paste. Deterministic parsing
          preserves the original description intact and lets you review every field before saving.
        </p>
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

      {/* Import Console */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center gap-2 border-b border-[var(--border-subtle)] pb-3">
          <button
            type="button"
            onClick={() => setImportTab("paste")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium ${
              importTab === "paste"
                ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
                : "border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            Method B: Paste Raw JD
          </button>
          <button
            type="button"
            onClick={() => setImportTab("url")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium ${
              importTab === "url"
                ? "bg-[var(--accent-forest)] text-[#E9E2D0]"
                : "border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
            }`}
          >
            <Globe className="h-3.5 w-3.5" />
            Method A: Fetch Permitted URL
          </button>
        </div>

        {importTab === "url" ? (
          <form onSubmit={handlePreviewUrl} className="space-y-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Public Job Posting URL (robots.txt &amp; SSRF guarded)
              <input
                type="url"
                required
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="https://boards.greenhouse.io/company/jobs/12345"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <p className="text-xs text-[var(--text-secondary)]">
              Protected login walls, CAPTCHAs, or sites disallowing automated fetch are never
              bypassed; JOB OS will switch cleanly to raw JD paste.
            </p>
            <button
              type="submit"
              disabled={previewLoading}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {previewLoading ? "Fetching..." : "Fetch & Preview"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleParseText} className="space-y-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Optional Source / Canonical Job URL
              <input
                type="url"
                value={pasteSourceUrl}
                onChange={(e) => setPasteSourceUrl(e.target.value)}
                placeholder="https://company.com/careers/role"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Raw Job Description Text *
              <textarea
                rows={6}
                required
                value={rawPasteInput}
                onChange={(e) => setRawPasteInput(e.target.value)}
                placeholder="Paste the complete job title, company, location, responsibilities, qualifications, and compensation (if disclosed)..."
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <button
              type="submit"
              disabled={previewLoading}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {previewLoading ? "Parsing..." : "Parse JD for Review"}
            </button>
          </form>
        )}
      </section>

      {/* Official Public ATS Boards (Greenhouse, Lever Global/EU, Ashby) */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              Method C: Official Public ATS Boards (Greenhouse · Lever · Ashby)
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Fetch live public postings from company ATS feeds with strict preview-before-import
              and idempotent re-sync.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowAtsPanel((prev) => !prev)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
          >
            {showAtsPanel ? "Hide ATS Connectors" : "Open ATS Connectors"}
          </button>
        </div>

        {showAtsPanel && <AtsBoardPanel onJobsImported={() => void loadJobs()} />}
      </section>

      {/* Permitted Free Job Feeds (Remotive, Himalayas, Jobicy, The Muse, Adzuna India) */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              Method D: Permitted Free Job Feeds (Remotive · Himalayas · Jobicy · The Muse · Adzuna)
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Manual, rate-limited search across free public feeds preserving source attribution and
              required external Apply links.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowFeedsPanel((prev) => !prev)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
          >
            {showFeedsPanel ? "Hide Public Feeds" : "Open Public Feeds"}
          </button>
        </div>

        {showFeedsPanel && <FeedSourcesPanel onJobsImported={() => void loadJobs()} />}
      </section>

      {/* Bulk CSV Job Importer (P4.03) */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-serif-heading text-base font-semibold text-[var(--text-primary)]">
              Method E: Bulk CSV Import
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Import job rows from portals without open APIs with column mapping, dry-run
              validation, duplicate checks, and formula-safe summary reports.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowCsvPanel((prev) => !prev)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
          >
            {showCsvPanel ? "Hide CSV Importer" : "Open CSV Importer"}
          </button>
        </div>

        {showCsvPanel && <CsvImportPanel onJobsImported={() => void loadJobs()} />}
      </section>

      {/* Deduplication Review Queue */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              Multi-Signal Deduplication &amp; Merge Review
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Inspect cross-source duplicate candidates, compare signals and blockers side by side,
              and merge safely without losing sources or application history.
            </p>
          </div>
          <button
            type="button"
            onClick={() => setShowDedupPanel((prev) => !prev)}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
          >
            {showDedupPanel ? "Hide Deduplication Queue" : "Open Deduplication Queue"}
          </button>
        </div>

        {showDedupPanel && <DedupReviewPanel onResolved={() => void loadJobs()} />}
      </section>

      {/* Review & Edit Parsed Draft Before Saving */}
      {reviewForm && previewResult && (
        <form
          onSubmit={handleSaveReviewedJob}
          className="rounded-lg border-2 border-[var(--accent-forest)]/45 bg-[var(--bg-surface)] p-5 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
                Review Parsed Job Draft Before Saving
              </h2>
              <p className="text-xs text-[var(--text-secondary)]">
                Verify extracted fields. Unmentioned values are left blank rather than guessed.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge
                label={`Confidence: ${previewResult.extraction_confidence}`}
                tone={
                  previewResult.extraction_confidence === "high"
                    ? "forest"
                    : previewResult.extraction_confidence === "medium"
                      ? "sage"
                      : "earth"
                }
              />
              <button
                type="button"
                onClick={() => {
                  setReviewForm(null);
                  setPreviewResult(null);
                }}
                className="text-xs text-[var(--text-secondary)] hover:underline"
              >
                Discard Draft
              </button>
            </div>
          </div>

          {previewResult.missing_fields.length > 0 && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs text-[var(--text-secondary)]">
              <strong>Not disclosed / missing in source text:</strong>{" "}
              {previewResult.missing_fields.join(", ")}
            </div>
          )}

          {previewResult.company_match && (
            <div className="rounded border border-[#354C3C]/35 bg-[#354C3C]/10 px-3 py-2 text-xs text-[var(--text-primary)]">
              {previewResult.company_match.exact_match ? (
                <span>
                  Matches existing company workspace:{" "}
                  <strong>{previewResult.company_match.exact_match.name}</strong> (
                  <code>{previewResult.company_match.exact_match.workspace_rel_path}</code>). Saving
                  links this role and archives the JD into <code>01_Job_Description/</code>.
                </span>
              ) : previewResult.company_match.similar_matches.length > 0 ? (
                <span>
                  Similar existing company found:{" "}
                  <strong>{previewResult.company_match.similar_matches[0].name}</strong> (
                  <code>{previewResult.company_match.similar_matches[0].workspace_rel_path}</code>
                  ). Verify company name spelling if you want them linked together.
                </span>
              ) : (
                <span>
                  Saving automatically creates the company record and local{" "}
                  <code>Companies/</code> workspace folders cleanly on disk.
                </span>
              )}
            </div>
          )}

          {previewResult.duplicate_candidates.length > 0 && (
            <div className="rounded border border-[#754B39]/50 bg-[#754B39]/12 p-3 text-xs text-[#754B39] space-y-2">
              <div className="flex items-center gap-1.5 font-semibold">
                <AlertTriangle className="h-4 w-4" />
                Potential Duplicate Job Detected
              </div>
              {previewResult.duplicate_candidates.map((dup) => (
                <p key={dup.id}>
                  Existing #{dup.id}: <strong>{dup.title}</strong> at {dup.company_name} (
                  {dup.match_reason})
                </p>
              ))}
              <label className="inline-flex items-center gap-2 font-medium">
                <input
                  type="checkbox"
                  checked={reviewForm.allow_duplicate}
                  onChange={(e) =>
                    setReviewForm((prev) =>
                      prev ? { ...prev, allow_duplicate: e.target.checked } : prev,
                    )
                  }
                />
                Save as a separate record anyway
              </label>
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Role Title *
              <input
                type="text"
                required
                value={reviewForm.title}
                onChange={(e) =>
                  setReviewForm((prev) => (prev ? { ...prev, title: e.target.value } : prev))
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Company Name *
              <input
                type="text"
                required
                value={reviewForm.company_name}
                onChange={(e) =>
                  setReviewForm((prev) =>
                    prev ? { ...prev, company_name: e.target.value } : prev,
                  )
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Location
              <input
                type="text"
                value={reviewForm.location}
                onChange={(e) =>
                  setReviewForm((prev) => (prev ? { ...prev, location: e.target.value } : prev))
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Work Mode
              <select
                value={reviewForm.work_mode}
                onChange={(e) =>
                  setReviewForm((prev) =>
                    prev ? { ...prev, work_mode: e.target.value as WorkMode } : prev,
                  )
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="unknown">Unspecified</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">On-site</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Employment Type
              <select
                value={reviewForm.employment_type}
                onChange={(e) =>
                  setReviewForm((prev) =>
                    prev
                      ? { ...prev, employment_type: e.target.value as EmploymentType }
                      : prev,
                  )
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="unknown">Unspecified</option>
                <option value="full_time">Full-time</option>
                <option value="internship">Internship</option>
                <option value="intern_to_fte">Intern to FTE</option>
                <option value="contract">Contract</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Minimum CGPA (Optional)
              <input
                type="number"
                step="0.1"
                value={reviewForm.min_cgpa}
                onChange={(e) =>
                  setReviewForm((prev) => (prev ? { ...prev, min_cgpa: e.target.value } : prev))
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)] md:col-span-2">
              Extracted Skills (Comma-Separated)
              <input
                type="text"
                value={reviewForm.extracted_skills}
                onChange={(e) =>
                  setReviewForm((prev) =>
                    prev ? { ...prev, extracted_skills: e.target.value } : prev,
                  )
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Grad Years (CSV)
              <input
                type="text"
                value={reviewForm.grad_years}
                onChange={(e) =>
                  setReviewForm((prev) =>
                    prev ? { ...prev, grad_years: e.target.value } : prev,
                  )
                }
                placeholder="e.g., 2026, 2027"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
          </div>

          <label className="inline-flex items-center gap-2 text-xs font-medium text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={reviewForm.salary_disclosed}
              onChange={(e) =>
                setReviewForm((prev) =>
                  prev ? { ...prev, salary_disclosed: e.target.checked } : prev,
                )
              }
            />
            Compensation explicitly disclosed
          </label>

          {reviewForm.salary_disclosed && (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Salary Min
                <input
                  type="number"
                  value={reviewForm.salary_min}
                  onChange={(e) =>
                    setReviewForm((prev) =>
                      prev ? { ...prev, salary_min: e.target.value } : prev,
                    )
                  }
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
                />
              </label>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Salary Max
                <input
                  type="number"
                  value={reviewForm.salary_max}
                  onChange={(e) =>
                    setReviewForm((prev) =>
                      prev ? { ...prev, salary_max: e.target.value } : prev,
                    )
                  }
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
                />
              </label>
              <label className="block text-xs font-medium text-[var(--text-secondary)]">
                Currency (INR/USD)
                <input
                  type="text"
                  value={reviewForm.salary_currency}
                  onChange={(e) =>
                    setReviewForm((prev) =>
                      prev ? { ...prev, salary_currency: e.target.value } : prev,
                    )
                  }
                  className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm"
                />
              </label>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingJob}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {savingJob ? "Saving..." : "Confirm & Save Job"}
            </button>
          </div>
        </form>
      )}

      {/* Saved Jobs Filter, Sort & Split View */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-4 lg:grid-cols-6">
          <input
            type="search"
            aria-label="Search saved jobs"
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setPage(1);
            }}
            placeholder="Search role, company, skill..."
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          />
          <select
            aria-label="Filter by work mode"
            value={workModeFilter}
            onChange={(e) => {
              setWorkModeFilter(e.target.value as WorkMode | "");
              setPage(1);
            }}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Work Modes</option>
            <option value="remote">Remote</option>
            <option value="hybrid">Hybrid</option>
            <option value="onsite">On-site</option>
            <option value="unknown">Unspecified</option>
          </select>
          <select
            aria-label="Filter by eligibility"
            value={eligibilityFilter}
            onChange={(e) => {
              setEligibilityFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Eligibility</option>
            <option value="eligible">Eligible</option>
            <option value="needs_review">Needs Review</option>
            <option value="ineligible">Ineligible</option>
            <option value="unassessed">Unassessed</option>
          </select>
          <select
            aria-label="Filter by fit tier"
            value={fitTierFilter}
            onChange={(e) => {
              setFitTierFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Fit Tiers</option>
            <option value="high">High Fit (&gt;=75)</option>
            <option value="medium">Medium Fit (50–74)</option>
            <option value="low">Low Fit (&lt;50)</option>
          </select>
          <input
            type="text"
            aria-label="Filter by skill"
            value={skillFilter}
            onChange={(e) => {
              setSkillFilter(e.target.value);
              setPage(1);
            }}
            placeholder="Skill (e.g., Python)..."
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          />
          <select
            aria-label="Filter by job status"
            value={jobStatusFilter}
            onChange={(e) => {
              setJobStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">Active Postings</option>
            <option value="active">Open &amp; Not Expired</option>
            <option value="expired">Expired / Archived</option>
          </select>
          <select
            aria-label="Filter by source provider"
            value={sourceFilter}
            onChange={(e) => {
              setSourceFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Sources</option>
            <option value="remotive">Remotive</option>
            <option value="himalayas">Himalayas</option>
            <option value="jobicy">Jobicy</option>
            <option value="adzuna_in">Adzuna India</option>
            <option value="ats_greenhouse">ATS Greenhouse</option>
            <option value="ats_lever">ATS Lever</option>
            <option value="ats_ashby">ATS Ashby</option>
            <option value="csv_import">CSV Import</option>
            <option value="manual_jd">Manual Import</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--text-secondary)]">Sort by:</span>
            <select
              aria-label="Sort jobs by"
              value={sortBy}
              onChange={(e) => {
                setSortBy(e.target.value);
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="created_at">Date Imported</option>
              <option value="fit_score">Job Fit Score</option>
              <option value="eligibility">Eligibility Status</option>
              <option value="title">Job Title</option>
              <option value="company_name">Company</option>
              <option value="deadline_at">Deadline</option>
            </select>
            <select
              aria-label="Sort direction"
              value={sortOrder}
              onChange={(e) => {
                setSortOrder(e.target.value as "asc" | "desc");
                setPage(1);
              }}
              className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="desc">Descending</option>
              <option value="asc">Ascending</option>
            </select>
          </div>
          {hasActiveFilters && (
            <button
              type="button"
              onClick={clearJobFilters}
              className="rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
            >
              Clear Filters
            </button>
          )}
        </div>
      </div>

      {loading ? (
        <TableSkeleton rows={4} />
      ) : error ? (
        <ErrorState
          title="Unable to Load Jobs"
          message={error}
          onRetry={() => void loadJobs()}
          onResetFilters={hasActiveFilters ? clearJobFilters : undefined}
        />
      ) : jobs.length === 0 ? (
        <EmptyState
          title={hasActiveFilters ? "No jobs match your active filters" : "No jobs imported yet"}
          description={
            hasActiveFilters
              ? "No saved job postings match the current search query or filter criteria. Clear filters to view all imported jobs."
              : "Use Method A (permitted URL fetch) or Method B (paste raw job description) above to parse and review your first opportunity."
          }
          actionLabel={hasActiveFilters ? "Clear Filters" : undefined}
          onAction={hasActiveFilters ? clearJobFilters : undefined}
        />
      ) : (
        <div className="space-y-4">
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-5 space-y-3">
            {jobs.map((job) => (
              <div
                key={job.id}
                onClick={() => void fetchJobDetail(job.id).then(setSelectedJob)}
                className={`cursor-pointer rounded-lg border p-4 transition-colors ${
                  selectedJob?.id === job.id
                    ? "border-[var(--accent-forest)] bg-[var(--bg-surface)]"
                    : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-sage)]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-[var(--text-primary)]">{job.title}</h3>
                    <p className="text-xs text-[var(--text-secondary)]">
                      {job.company_name}
                      {job.location ? ` · ${job.location}` : ""}
                    </p>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <StatusBadge label={job.work_mode} tone="sage" />
                      <StatusBadge label={job.employment_type.replace("_", " ")} tone="charcoal" />
                      {job.latest_eligibility_status && (
                        <StatusBadge
                          label={job.latest_eligibility_status.replace("_", " ")}
                          tone={job.latest_eligibility_status === "eligible" ? "forest" : "earth"}
                        />
                      )}
                      {job.latest_fit_score !== undefined && job.latest_fit_score !== null && (
                        <StatusBadge label={`Fit ${job.latest_fit_score.toFixed(0)}`} tone="forest" />
                      )}
                      {!job.salary_disclosed && (
                        <StatusBadge label="Salary Undisclosed" tone="earth" />
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label={`Delete ${job.title}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      setDeleteTarget(job);
                    }}
                    className="rounded p-1.5 text-[#754B39] hover:bg-[#754B39]/10"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="xl:col-span-7">
            {selectedJob && (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-4">
                  <div>
                    <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                      {selectedJob.title}
                    </h2>
                    <p className="text-sm text-[var(--text-secondary)]">
                      {selectedJob.company_name}
                      {selectedJob.location ? ` · ${selectedJob.location}` : ""}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/jobs/${selectedJob.id}`}
                      className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
                    >
                      Open Job Workbench
                    </Link>
                    {selectedJob.primary_apply_url && (
                      <a
                        href={selectedJob.primary_apply_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-[#354C3C]/35 bg-[#354C3C]/12 px-2.5 py-1 text-xs font-medium text-[#354C3C] hover:bg-[#354C3C]/18"
                      >
                        Apply Link <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                    {selectedJob.canonical_url &&
                      selectedJob.canonical_url !== selectedJob.primary_apply_url && (
                        <a
                          href={selectedJob.canonical_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2.5 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
                        >
                          Source Link <ExternalLink className="h-3 w-3" />
                        </a>
                      )}
                  </div>
                </div>

                {((selectedJob.source_links && selectedJob.source_links.length > 0) ||
                  selectedJob.sources.length > 0) && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="text-[var(--text-secondary)]">Provenance:</span>
                    {selectedJob.source_links && selectedJob.source_links.length > 0
                      ? selectedJob.source_links.map((sl) => (
                          <a
                            key={`${sl.source_provider}-${sl.external_job_id}`}
                            href={sl.attribution_url ?? sl.source_job_url ?? "#"}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11px] text-[var(--text-primary)] hover:underline"
                          >
                            Source: {sl.attribution_text ?? sl.source_provider} (
                            {sl.external_job_id}) <ExternalLink className="h-2.5 w-2.5" />
                          </a>
                        ))
                      : selectedJob.sources.map((src) => (
                          <span
                            key={src.id}
                            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11px] text-[var(--text-primary)]"
                          >
                            {src.source_name}
                          </span>
                        ))}
                  </div>
                )}

                {selectedJob.extracted_skills.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {selectedJob.extracted_skills.map((skill) => (
                      <span
                        key={skill}
                        className="rounded bg-[#354C3C]/12 px-2 py-0.5 text-xs font-medium text-[var(--text-primary)]"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                )}

                {selectedJob.workspace_jd_path && (
                  <p className="rounded border border-[#354C3C]/30 bg-[#354C3C]/8 px-3 py-1.5 text-xs text-[var(--text-primary)]">
                    Archived in Company Workspace:{" "}
                    <code className="font-mono-tabular">{selectedJob.workspace_jd_path}</code>
                  </p>
                )}

                <div>
                  <h3 className="mb-1 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Preserved Raw Job Description
                  </h3>
                  <pre className="max-h-80 overflow-y-auto whitespace-pre-wrap rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-sans text-xs text-[var(--text-primary)]">
                    {selectedJob.jd_raw_text}
                  </pre>
                </div>
              </div>
            )}
          </div>
        </div>
        <PaginationBar
          total={totalJobs}
          page={page}
          pageSize={pageSize}
          onPageChange={setPage}
          onPageSizeChange={(sz) => {
            setPageSize(sz);
            setPage(1);
          }}
        />
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Saved Job?"
        description={`Remove "${deleteTarget?.title ?? ""}" at ${deleteTarget?.company_name ?? ""} and its source attribution?`}
        confirmLabel="Delete Job"
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
