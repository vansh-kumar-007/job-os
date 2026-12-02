import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Building2, FolderCheck, FolderPlus, Pencil, RefreshCw, Trash2 } from "lucide-react";
import {
  checkCompanyMatch,
  createCompany,
  deleteCompany,
  fetchCompanies,
  fetchCompanyDetail,
  syncCompanyWorkspace,
  updateCompany,
  type CompanyDetail,
  type CompanyItem,
  type CompanyMatchCheckResponse,
  type CompanyPriority,
  type WorkspaceStatus,
} from "../api/companies";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { MetricCard } from "../components/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

function splitCsv(raw: string): string[] {
  return raw
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

function workspaceStatusBadge(status: WorkspaceStatus): {
  label: string;
  tone: "forest" | "sage" | "earth";
} {
  if (status === "initialized") return { label: "Initialized", tone: "forest" };
  if (status === "pending") return { label: "Pending Sync", tone: "sage" };
  return { label: "Workspace Failed", tone: "earth" };
}

function priorityTone(priority: CompanyPriority): "forest" | "sage" | "charcoal" {
  if (priority === "high") return "forest";
  if (priority === "medium") return "sage";
  return "charcoal";
}

interface CompanyFormState {
  name: string;
  website_url: string;
  careers_url: string;
  industry: string;
  company_size: string;
  hq_location: string;
  india_locations: string;
  priority: CompanyPriority;
  notes: string;
  allow_similar_duplicate: boolean;
}

function emptyCompanyForm(): CompanyFormState {
  return {
    name: "",
    website_url: "",
    careers_url: "",
    industry: "",
    company_size: "",
    hq_location: "",
    india_locations: "",
    priority: "medium",
    notes: "",
    allow_similar_duplicate: false,
  };
}

function companyToForm(company: CompanyItem): CompanyFormState {
  return {
    name: company.name,
    website_url: company.website_url ?? "",
    careers_url: company.careers_url ?? "",
    industry: company.industry ?? "",
    company_size: company.company_size ?? "",
    hq_location: company.hq_location ?? "",
    india_locations: company.india_locations.join(", "),
    priority: company.priority,
    notes: company.notes ?? "",
    allow_similar_duplicate: false,
  };
}

export function CompaniesPage() {
  const [companies, setCompanies] = useState<CompanyItem[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<CompanyDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  // Filters
  const [searchQuery, setSearchQuery] = useState("");
  const [priorityFilter, setPriorityFilter] = useState<CompanyPriority | "">("");
  const [statusFilter, setStatusFilter] = useState<WorkspaceStatus | "">("");

  // Add/Edit form
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<CompanyFormState>(emptyCompanyForm);
  const [matchCheck, setMatchCheck] = useState<CompanyMatchCheckResponse | null>(null);
  const [saving, setSaving] = useState(false);
  const [syncingId, setSyncingId] = useState<number | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<CompanyItem | null>(null);

  const loadCompanies = useCallback(
    async (selectId?: number | null) => {
      setLoading(true);
      setError(null);
      try {
        const list = await fetchCompanies({
          q: searchQuery,
          priority: priorityFilter,
          workspace_status: statusFilter,
        });
        setCompanies(list);
        const targetId =
          selectId !== undefined ? selectId : selectedDetail?.id ?? list[0]?.id ?? null;
        if (targetId && list.some((item) => item.id === targetId)) {
          const detail = await fetchCompanyDetail(targetId);
          setSelectedDetail(detail);
        } else if (list.length > 0 && targetId === null) {
          const detail = await fetchCompanyDetail(list[0].id);
          setSelectedDetail(detail);
        } else if (list.length === 0) {
          setSelectedDetail(null);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load companies.");
      } finally {
        setLoading(false);
      }
    },
    [searchQuery, priorityFilter, statusFilter, selectedDetail?.id],
  );

  useEffect(() => {
    void loadCompanies();
  }, [loadCompanies]);

  const handleCheckMatches = async (rawName: string) => {
    const trimmed = rawName.trim();
    if (!trimmed || editingId !== null) {
      setMatchCheck(null);
      return;
    }
    try {
      const matches = await checkCompanyMatch(trimmed);
      setMatchCheck(matches);
    } catch {
      setMatchCheck(null);
    }
  };

  const openNewForm = () => {
    setEditingId(null);
    setForm(emptyCompanyForm());
    setMatchCheck(null);
    setShowForm(true);
    setFeedback(null);
  };

  const openEditForm = (company: CompanyItem) => {
    setEditingId(company.id);
    setForm(companyToForm(company));
    setMatchCheck(null);
    setShowForm(true);
    setFeedback(null);
  };

  const handleSaveCompany = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setFeedback(null);

    try {
      let saved: CompanyDetail;
      if (editingId === null) {
        saved = await createCompany({
          name: form.name.trim(),
          website_url: form.website_url.trim() || null,
          careers_url: form.careers_url.trim() || null,
          industry: form.industry.trim() || null,
          company_size: form.company_size.trim() || null,
          hq_location: form.hq_location.trim() || null,
          india_locations: splitCsv(form.india_locations),
          priority: form.priority,
          notes: form.notes.trim() || null,
          allow_similar_duplicate: form.allow_similar_duplicate,
        });
        setFeedback({
          kind: saved.workspace_status === "initialized" ? "ok" : "err",
          text:
            saved.workspace_status === "initialized"
              ? `Created "${saved.name}" and initialized workspace at ${saved.workspace_rel_path}.`
              : `Created DB record "${saved.name}", but workspace initialization reported an error: ${saved.workspace_error ?? "Unknown error"}`,
        });
      } else {
        saved = await updateCompany(editingId, {
          name: form.name.trim(),
          website_url: form.website_url.trim() || null,
          careers_url: form.careers_url.trim() || null,
          industry: form.industry.trim() || null,
          company_size: form.company_size.trim() || null,
          hq_location: form.hq_location.trim() || null,
          india_locations: splitCsv(form.india_locations),
          priority: form.priority,
          notes: form.notes.trim() || null,
        });
        setFeedback({ kind: "ok", text: `Updated "${saved.name}" metadata.` });
      }
      setShowForm(false);
      setEditingId(null);
      setMatchCheck(null);
      await loadCompanies(saved.id);
      setSelectedDetail(saved);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to save company.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleSyncWorkspace = async (companyId: number) => {
    setSyncingId(companyId);
    setFeedback(null);
    try {
      const updated = await syncCompanyWorkspace(companyId);
      setSelectedDetail(updated);
      setFeedback({
        kind: updated.workspace_status === "initialized" ? "ok" : "err",
        text:
          updated.workspace_status === "initialized"
            ? `Workspace "${updated.workspace_rel_path}" synchronized and verified on disk.`
            : `Workspace sync failed: ${updated.workspace_error ?? "Check JOBOS_DATA_DIR permissions."}`,
      });
      await loadCompanies(companyId);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Workspace sync failed.",
      });
    } finally {
      setSyncingId(null);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    const label = deleteTarget.name;
    const relPath = deleteTarget.workspace_rel_path;
    setDeleteTarget(null);
    try {
      await deleteCompany(id);
      setFeedback({
        kind: "ok",
        text: `Removed company record "${label}" (files in ${relPath} remain preserved on disk).`,
      });
      await loadCompanies(selectedDetail?.id === id ? null : selectedDetail?.id);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to delete company record.",
      });
    }
  };

  const initializedCount = companies.filter((c) => c.workspace_status === "initialized").length;
  const failedCount = companies.filter((c) => c.workspace_status === "failed").length;
  const highPriorityCount = companies.filter((c) => c.priority === "high").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            Companies &amp; Automatic Workspaces
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Deduplicated target organizations paired with on-demand{" "}
            <code className="font-mono-tabular">D:\JobOS_Data\Companies\&lt;Slug&gt;\</code>{" "}
            folder trees and <code>company.json</code> metadata.
          </p>
        </div>
        <button
          type="button"
          onClick={openNewForm}
          className="inline-flex items-center gap-2 rounded-md bg-[var(--accent-forest)] px-3.5 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95"
        >
          <FolderPlus className="h-3.5 w-3.5" />
          Add Company
        </button>
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard title="Tracked Companies" value={String(companies.length)} />
        <MetricCard
          title="Active Workspaces"
          value={String(initializedCount)}
          subtitle="Verified on disk"
          badge={<StatusBadge label="Initialized" tone="forest" />}
        />
        <MetricCard
          title="Needs Sync / Failed"
          value={String(failedCount)}
          subtitle="Retry folder generation"
          badge={<StatusBadge label={failedCount > 0 ? "Action" : "Healthy"} tone={failedCount > 0 ? "earth" : "sage"} />}
        />
        <MetricCard
          title="High Priority"
          value={String(highPriorityCount)}
          badge={<StatusBadge label="Target" tone="charcoal" />}
        />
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

      {showForm && (
        <form
          onSubmit={handleSaveCompany}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-serif-heading text-lg font-semibold text-[var(--text-primary)]">
              {editingId === null ? "Create Company & Workspace" : "Edit Company Metadata"}
            </h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="text-xs text-[var(--text-secondary)] hover:underline"
            >
              Cancel
            </button>
          </div>

          {matchCheck && (matchCheck.exact_match || matchCheck.similar_matches.length > 0) && (
            <div className="rounded border border-[#754B39]/45 bg-[#754B39]/12 p-3 text-xs text-[#754B39] space-y-2">
              {matchCheck.exact_match ? (
                <p>
                  <strong>Exact normalized company exists:</strong>{" "}
                  {matchCheck.exact_match.name} ({matchCheck.exact_match.workspace_rel_path}). Open
                  that record instead of creating a duplicate.
                </p>
              ) : (
                <>
                  <p>
                    <strong>Similar existing company found:</strong>{" "}
                    {matchCheck.similar_matches.map((m) => m.name).join(", ")}.
                  </p>
                  <label className="inline-flex items-center gap-2 font-medium">
                    <input
                      type="checkbox"
                      checked={form.allow_similar_duplicate}
                      onChange={(e) =>
                        setForm((prev) => ({
                          ...prev,
                          allow_similar_duplicate: e.target.checked,
                        }))
                      }
                    />
                    Confirm creating a separate company workspace anyway
                  </label>
                </>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Company Name *
              <input
                type="text"
                required
                value={form.name}
                onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
                onBlur={() => void handleCheckMatches(form.name)}
                placeholder="e.g., Acme Robotics, Inc."
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Priority
              <select
                value={form.priority}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    priority: e.target.value as CompanyPriority,
                  }))
                }
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              >
                <option value="high">High Priority</option>
                <option value="medium">Medium Priority</option>
                <option value="low">Low Priority</option>
              </select>
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Industry
              <input
                type="text"
                value={form.industry}
                onChange={(e) => setForm((prev) => ({ ...prev, industry: e.target.value }))}
                placeholder="e.g., Developer Tools, AI/ML"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Website URL
              <input
                type="url"
                value={form.website_url}
                onChange={(e) => setForm((prev) => ({ ...prev, website_url: e.target.value }))}
                placeholder="https://company.com"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Careers Page URL
              <input
                type="url"
                value={form.careers_url}
                onChange={(e) => setForm((prev) => ({ ...prev, careers_url: e.target.value }))}
                placeholder="https://company.com/careers"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              HQ Location
              <input
                type="text"
                value={form.hq_location}
                onChange={(e) => setForm((prev) => ({ ...prev, hq_location: e.target.value }))}
                placeholder="e.g., Bengaluru / San Francisco"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)]">
              Company Size
              <input
                type="text"
                value={form.company_size}
                onChange={(e) => setForm((prev) => ({ ...prev, company_size: e.target.value }))}
                placeholder="e.g., 50-200"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>

            <label className="block text-xs font-medium text-[var(--text-secondary)] md:col-span-2">
              India Offices (Comma-Separated)
              <input
                type="text"
                value={form.india_locations}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, india_locations: e.target.value }))
                }
                placeholder="Bengaluru, Hyderabad, Pune"
                className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
              />
            </label>
          </div>

          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Notes
            <textarea
              rows={2}
              value={form.notes}
              onChange={(e) => setForm((prev) => ({ ...prev, notes: e.target.value }))}
              placeholder="Hiring focus, engineering blog observations, tech stack..."
              className="mt-1 w-full rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-sm text-[var(--text-primary)]"
            />
          </label>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saving}
              className="rounded-md bg-[var(--accent-forest)] px-4 py-2 text-xs font-medium text-[#E9E2D0] hover:opacity-95 disabled:opacity-60"
            >
              {saving
                ? "Saving..."
                : editingId === null
                  ? "Create Company & Workspace"
                  : "Save Changes"}
            </button>
          </div>
        </form>
      )}

      {/* Filter bar */}
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
          <input
            type="search"
            aria-label="Search companies"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search company, slug, industry..."
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          />
          <select
            aria-label="Filter by priority"
            value={priorityFilter}
            onChange={(e) => setPriorityFilter(e.target.value as CompanyPriority | "")}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Priorities</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
          <select
            aria-label="Filter by workspace status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as WorkspaceStatus | "")}
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-sm text-[var(--text-primary)]"
          >
            <option value="">All Workspace States</option>
            <option value="initialized">Initialized</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
          </select>
        </div>
      </div>

      {loading ? (
        <LoadingState message="Loading company records & workspace state..." />
      ) : error ? (
        <ErrorState
          title="Unable to Load Companies"
          message={error}
          onRetry={() => void loadCompanies()}
        />
      ) : companies.length === 0 ? (
        <EmptyState
          title="No companies tracked yet"
          description="Create a company directly or import a job posting — JOB OS automatically creates its dedicated Companies/<Slug>/ workspace tree without dummy folders."
          actionLabel="Add First Company"
          onAction={openNewForm}
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          <div className="xl:col-span-5 space-y-3">
            {companies.map((comp) => {
              const wsBadge = workspaceStatusBadge(comp.workspace_status);
              return (
                <div
                  key={comp.id}
                  onClick={() => void fetchCompanyDetail(comp.id).then(setSelectedDetail)}
                  className={`cursor-pointer rounded-lg border p-4 transition-colors ${
                    selectedDetail?.id === comp.id
                      ? "border-[var(--accent-forest)] bg-[var(--bg-surface)]"
                      : "border-[var(--border-subtle)] bg-[var(--bg-surface)] hover:border-[var(--accent-sage)]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="flex flex-wrap items-center gap-2">
                        <Building2 className="h-4 w-4 text-[var(--accent-forest)]" />
                        <span className="font-semibold text-[var(--text-primary)]">
                          {comp.name}
                        </span>
                      </div>
                      <p className="mt-1 font-mono-tabular text-xs text-[var(--text-secondary)]">
                        {comp.workspace_rel_path} · {comp.linked_job_count} linked jobs
                      </p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        <StatusBadge label={wsBadge.label} tone={wsBadge.tone} />
                        <StatusBadge
                          label={`${comp.priority} priority`}
                          tone={priorityTone(comp.priority)}
                        />
                      </div>
                    </div>
                    <div
                      className="flex items-center gap-1"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <button
                        type="button"
                        aria-label={`Edit ${comp.name}`}
                        onClick={() => openEditForm(comp)}
                        className="rounded p-1.5 text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]"
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Delete ${comp.name}`}
                        onClick={() => setDeleteTarget(comp)}
                        className="rounded p-1.5 text-[#754B39] hover:bg-[#754B39]/10"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="xl:col-span-7">
            {selectedDetail && (
              <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-4">
                  <div>
                    <h2 className="font-serif-heading text-xl font-semibold text-[var(--text-primary)]">
                      {selectedDetail.name}
                    </h2>
                    <p className="mt-0.5 font-mono-tabular text-xs text-[var(--text-secondary)]">
                      {selectedDetail.workspace_rel_path}/ ·{" "}
                      {selectedDetail.company_json_exists
                        ? "company.json present"
                        : "company.json missing"}
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={syncingId === selectedDetail.id}
                    onClick={() => void handleSyncWorkspace(selectedDetail.id)}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)] disabled:opacity-60"
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${
                        syncingId === selectedDetail.id ? "animate-spin" : ""
                      }`}
                    />
                    {selectedDetail.workspace_status === "initialized"
                      ? "Verify / Sync Workspace"
                      : "Repair Workspace"}
                  </button>
                </div>

                {selectedDetail.workspace_error && (
                  <div className="rounded border border-[#754B39]/45 bg-[#754B39]/12 px-3 py-2 text-xs text-[#754B39]">
                    <strong>Workspace Error:</strong> {selectedDetail.workspace_error}
                  </div>
                )}

                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Company Workspace Folder Tree ({selectedDetail.workspace_subdirs.filter((s) => s.exists).length}/
                    {selectedDetail.workspace_subdirs.length} folders ready)
                  </h3>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    {selectedDetail.workspace_subdirs.map((sd) => (
                      <div
                        key={sd.name}
                        className="flex items-center justify-between rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-xs"
                      >
                        <span className="flex items-center gap-1.5 font-mono-tabular text-[var(--text-primary)]">
                          <FolderCheck
                            className={`h-3.5 w-3.5 ${
                              sd.exists ? "text-[#354C3C]" : "text-[#754B39]"
                            }`}
                          />
                          {sd.name}
                        </span>
                        <span className="text-[var(--text-secondary)]">
                          {sd.exists ? `${sd.file_count} files` : "missing"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-[var(--text-secondary)]">
                    Linked Jobs ({selectedDetail.linked_jobs.length})
                  </h3>
                  {selectedDetail.linked_jobs.length === 0 ? (
                    <p className="rounded border border-dashed border-[var(--border-subtle)] p-3 text-xs text-[var(--text-secondary)]">
                      No jobs linked yet. Import a job matching "{selectedDetail.name}" to populate{" "}
                      <code>01_Job_Description/</code> automatically.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {selectedDetail.linked_jobs.map((job) => (
                        <li
                          key={job.id}
                          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-xs"
                        >
                          <div className="font-semibold text-[var(--text-primary)]">
                            {job.title}
                          </div>
                          <p className="mt-0.5 text-[var(--text-secondary)]">
                            {job.location ?? "Location unspecified"} · {job.work_mode} ·{" "}
                            {job.employment_type.replace("_", " ")}
                          </p>
                          {job.workspace_jd_path && (
                            <p className="mt-1 font-mono-tabular text-[11px] text-[#354C3C]">
                              JD Snapshot: {job.workspace_jd_path}
                            </p>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete Company Record?"
        description={`Delete "${deleteTarget?.name ?? ""}" from SQLite? Local files under ${deleteTarget?.workspace_rel_path ?? ""} will remain untouched on disk.`}
        confirmLabel="Remove Record"
        onConfirm={() => void handleConfirmDelete()}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
}
