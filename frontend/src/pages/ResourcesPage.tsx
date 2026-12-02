import { useCallback, useEffect, useState, type FormEvent } from "react";
import { BookOpen, FolderSync, Plus, Upload } from "lucide-react";
import {
  createResource,
  deleteResource,
  fetchResources,
  syncAllCompanyWorkspaces,
  uploadResourceFile,
  type CostClassification,
  type ResourceItem,
  type ResourceType,
} from "../api/resources";
import { EmptyState, ErrorState, LoadingState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const COST_BADGE: Record<CostClassification, { label: string; tone: "forest" | "sage" | "earth" | "charcoal" }> = {
  free: { label: "Free", tone: "forest" },
  free_course_paid_certificate: { label: "Free / Paid Cert", tone: "sage" },
  freemium: { label: "Freemium", tone: "sage" },
  paid: { label: "Paid", tone: "earth" },
  unknown: { label: "Unknown", tone: "charcoal" },
};

export function ResourcesPage() {
  const [items, setItems] = useState<ResourceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Filters
  const [searchQ, setSearchQ] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [costFilter, setCostFilter] = useState("");

  // Create form
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [resourceType, setResourceType] = useState<ResourceType>("docs");
  const [costClass, setCostClass] = useState<CostClassification>("free");
  const [notes, setNotes] = useState("");

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchResources({
        q: searchQ || undefined,
        resource_type: typeFilter || undefined,
        cost_classification: costFilter || undefined,
      });
      setItems(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load resource vault.");
    } finally {
      setLoading(false);
    }
  }, [searchQ, typeFilter, costFilter]);

  useEffect(() => {
    void loadList();
  }, [loadList]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createResource({
        title: title.trim(),
        resource_type: resourceType,
        url: url.trim() || undefined,
        cost_classification: costClass,
        notes: notes.trim() || undefined,
      });
      setTitle("");
      setUrl("");
      setNotes("");
      setNotice(
        created.deduplicated_existing
          ? `URL matched existing global resource '${created.title}' (deduplicated).`
          : `Saved resource '${created.title}'.`,
      );
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create resource.");
    } finally {
      setSaving(false);
    }
  }

  async function handleFileChange(file: File | null) {
    if (!file) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.byteLength; i++) {
        binary += String.fromCharCode(bytes[i]);
      }
      const b64 = btoa(binary);
      const uploaded = await uploadResourceFile({
        filename: file.name,
        content_base64: b64,
        mime_type: file.type || undefined,
        cost_classification: "free",
      });
      setNotice(`Uploaded '${uploaded.title}' safely into vault (SHA-256 verified).`);
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload resource file.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSyncAll() {
    setSaving(true);
    setError(null);
    try {
      const res = await syncAllCompanyWorkspaces({ mode: "apply" });
      setNotice(
        `Synchronized ${res.total_companies} company workspace(s): ${res.succeeded} succeeded cleanly, ${res.conflicts_total} local conflict(s) preserved.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Global workspace sync failed.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: number) {
    setError(null);
    try {
      await deleteResource(id);
      setNotice("Removed resource record from SQLite (disk files kept untouched).");
      await loadList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove resource.");
    }
  }

  return (
    <div className="space-y-5 text-xs">
      <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <BookOpen className="h-5 w-5 text-[var(--accent-forest)]" />
          <div>
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Global Resource Manager &amp; Vault Sync (P6.04)
            </h2>
            <p className="text-xs text-[var(--text-secondary)]">
              Deduplicated study materials across companies, jobs &amp; skills · Free vs Freemium vs Paid labels · Safe SHA-256 vault uploads
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium hover:bg-[var(--bg-elevated)]">
            <Upload className="h-3.5 w-3.5" />
            Upload Safe File
            <input
              type="file"
              className="hidden"
              onChange={(e) => void handleFileChange(e.target.files?.[0] ?? null)}
            />
          </label>
          <button
            type="button"
            disabled={saving}
            onClick={() => void handleSyncAll()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white hover:opacity-90 disabled:opacity-50"
          >
            <FolderSync className="h-3.5 w-3.5" />
            Sync All Company Workspaces
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-3 text-[#754B39]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-3 text-[var(--accent-forest)]">
          {notice}
        </div>
      )}

      {/* Add Resource Form */}
      <form
        onSubmit={(e) => void handleCreate(e)}
        className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 grid gap-3 sm:grid-cols-4"
      >
        <input
          type="text"
          required
          aria-label="Global Resource Title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Title (e.g., SQLite Official WAL Docs)"
          className="sm:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        />
        <input
          type="url"
          aria-label="Global Resource URL"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://..."
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        />
        <div className="flex gap-1.5">
          <select
            aria-label="Global Resource Type"
            value={resourceType}
            onChange={(e) => setResourceType(e.target.value as ResourceType)}
            className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5"
          >
            <option value="docs">Docs</option>
            <option value="course">Course</option>
            <option value="video">Video</option>
            <option value="article">Article</option>
            <option value="practice">Practice</option>
            <option value="interview_exp">Interview Exp</option>
            <option value="note">Note</option>
          </select>
          <select
            aria-label="Global Cost Classification"
            value={costClass}
            onChange={(e) => setCostClass(e.target.value as CostClassification)}
            className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1.5"
          >
            <option value="free">Free</option>
            <option value="free_course_paid_certificate">Free / Paid Cert</option>
            <option value="freemium">Freemium</option>
            <option value="paid">Paid</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>
        <input
          type="text"
          aria-label="Global Resource Notes"
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Study notes (optional)"
          className="sm:col-span-3 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5"
        />
        <button
          type="submit"
          disabled={saving}
          className="inline-flex items-center justify-center gap-1 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white hover:opacity-90"
        >
          <Plus className="h-3.5 w-3.5" />
          Save Resource
        </button>
      </form>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Search resources"
          value={searchQ}
          onChange={(e) => setSearchQ(e.target.value)}
          placeholder="Search resources..."
          className="flex-1 min-w-[180px] rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"
        />
        <select
          aria-label="Filter by Type"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5"
        >
          <option value="">All Types</option>
          <option value="docs">Docs</option>
          <option value="course">Course</option>
          <option value="article">Article</option>
          <option value="practice">Practice</option>
          <option value="interview_exp">Interview Exp</option>
          <option value="file">File</option>
        </select>
        <select
          aria-label="Filter by Cost"
          value={costFilter}
          onChange={(e) => setCostFilter(e.target.value)}
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5"
        >
          <option value="">All Cost Tiers</option>
          <option value="free">Free Only</option>
          <option value="free_course_paid_certificate">Free Course / Paid Cert</option>
          <option value="freemium">Freemium</option>
          <option value="paid">Paid</option>
          <option value="unknown">Unknown</option>
        </select>
      </div>

      {/* Resource List */}
      {loading ? (
        <LoadingState message="Loading global resource catalog..." />
      ) : error && items.length === 0 ? (
        <ErrorState message={error} onRetry={() => void loadList()} />
      ) : items.length === 0 ? (
        <EmptyState
          title="No Saved Resources Yet"
          description="Save documentation links, courses, interview guides, or safe study files above without duplicating links across companies."
        />
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {items.map((r) => {
            const cInfo = COST_BADGE[r.cost_classification];
            return (
              <div
                key={r.id}
                className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3.5 space-y-2"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-sm text-[var(--text-primary)]">
                      {r.title}
                    </h3>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <StatusBadge label={cInfo.label} tone={cInfo.tone} />
                      <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10px]">
                        {r.resource_type}
                      </span>
                      <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 text-[10px] text-[var(--text-secondary)]">
                        {r.source_origin}
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleDelete(r.id)}
                    className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[#754B39] hover:bg-[#754B39]/10"
                  >
                    Delete
                  </button>
                </div>
                {r.url && (
                  <p className="font-mono text-[11px] text-[var(--accent-forest)] break-all">
                    {r.url}
                  </p>
                )}
                {r.local_rel_path && (
                  <p className="font-mono text-[11px] text-[var(--text-secondary)]">
                    Vault: {r.local_rel_path}
                  </p>
                )}
                {r.linked_companies.length > 0 && (
                  <p className="text-[11px] text-[var(--text-secondary)]">
                    Companies: {r.linked_companies.map((c) => c.company_name).join(", ")}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
