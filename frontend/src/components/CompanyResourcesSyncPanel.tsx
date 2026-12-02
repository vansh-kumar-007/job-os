import { useCallback, useEffect, useState, type FormEvent } from "react";
import { BookOpen, FolderSync, Plus, Sparkles, Upload } from "lucide-react";
import {
  collectCompanyResourceSuggestions,
  createResource,
  deleteResource,
  fetchCompanyResourceSuggestions,
  fetchResources,
  importLocalWorkspaceFile,
  reviewResourceSuggestion,
  syncCompanyWorkspace,
  type CostClassification,
  type ResourceItem,
  type ResourceSuggestionItem,
  type ResourceType,
  type WorkspaceSyncReport,
} from "../api/resources";
import { StatusBadge } from "./StatusBadge";

interface CompanyResourcesSyncPanelProps {
  companyId: number;
  companyName: string;
  onSynced?: () => void;
}

const COST_LABELS: Record<CostClassification, string> = {
  free: "FREE",
  free_course_paid_certificate: "FREE / PAID CERT",
  freemium: "FREEMIUM",
  paid: "PAID",
  unknown: "COST UNKNOWN",
};

export function CompanyResourcesSyncPanel({
  companyId,
  companyName,
  onSynced,
}: CompanyResourcesSyncPanelProps) {
  const [resources, setResources] = useState<ResourceItem[]>([]);
  const [suggestions, setSuggestions] = useState<ResourceSuggestionItem[]>([]);
  const [syncReport, setSyncReport] = useState<WorkspaceSyncReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Add link resource form
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [resType, setResType] = useState<ResourceType>("docs");
  const [costClass, setCostClass] = useState<CostClassification>("free");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [resList, sugList] = await Promise.all([
        fetchResources({ company_id: companyId }),
        fetchCompanyResourceSuggestions(companyId),
      ]);
      setResources(resList);
      setSuggestions(sugList);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load company resources & suggestions.",
      );
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleAddResource(e: FormEvent) {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await createResource({
        title: title.trim(),
        resource_type: resType,
        url: url.trim() || undefined,
        cost_classification: costClass,
        company_ids: [companyId],
      });
      setTitle("");
      setUrl("");
      setNotice(
        created.deduplicated_existing
          ? `Linked existing deduplicated resource '${created.title}'.`
          : `Saved resource '${created.title}' and linked to ${companyName}.`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create resource.");
    } finally {
      setBusy(false);
    }
  }

  async function handleCollectSuggestions() {
    setBusy(true);
    setError(null);
    try {
      const list = await collectCompanyResourceSuggestions(companyId);
      setSuggestions(list);
      setNotice(`Found ${list.filter((s) => s.status === "pending").length} pending research resource suggestion(s).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to collect research suggestions.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReviewSuggestion(id: number, decision: "approve" | "reject") {
    setBusy(true);
    setError(null);
    try {
      await reviewResourceSuggestion(id, { decision });
      setNotice(decision === "approve" ? "Suggestion approved & linked." : "Suggestion rejected.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to review suggestion.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSync(
    mode: "preview" | "apply",
    conflictPolicy: "preserve_local" | "overwrite_app" = "preserve_local",
  ) {
    setBusy(true);
    setError(null);
    try {
      const rep = await syncCompanyWorkspace(companyId, {
        mode,
        conflict_policy: conflictPolicy,
      });
      setSyncReport(rep);
      setNotice(
        `Sync ${rep.sync_mode} (${rep.status}): ${rep.files_created} created, ${rep.files_updated} updated, ${rep.conflicts_detected} conflicts preserved, ${rep.orphaned_files_detected} local untracked.`,
      );
      if (mode === "apply") {
        onSynced?.();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workspace synchronization failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleImportLocalFile(relPath: string) {
    setBusy(true);
    setError(null);
    try {
      await importLocalWorkspaceFile(companyId, { relative_path: relPath });
      setNotice(`Imported local workspace file '${relPath}' into DB resource library.`);
      await loadAll();
      await handleSync("preview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import local file.");
    } finally {
      setBusy(false);
    }
  }

  async function handleRemoveFromDb(resourceId: number) {
    setBusy(true);
    setError(null);
    try {
      await deleteResource(resourceId);
      setNotice("Removed resource record from SQLite (files on disk preserved safely).");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete resource record.");
    } finally {
      setBusy(false);
    }
  }

  const pendingSuggestions = suggestions.filter((s) => s.status === "pending");

  return (
    <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3.5 space-y-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BookOpen className="h-4 w-4 text-[var(--accent-forest)]" />
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              Company Resources &amp; 06_Resources Sync — {companyName}
            </h3>
            <p className="text-[11px] text-[var(--text-secondary)]">
              SHA-256 conflict-guarded sync · Preserves manual local notes · Never auto-overwrites user edits
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleCollectSuggestions()}
            className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5 text-[var(--accent-forest)]" />
            Suggest from Research
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSync("preview")}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 font-medium hover:bg-[var(--bg-elevated)] disabled:opacity-50"
          >
            Preview Sync Plan
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => void handleSync("apply")}
            className="inline-flex items-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 font-medium text-white hover:opacity-90 disabled:opacity-50"
          >
            <FolderSync className="h-3.5 w-3.5" />
            Sync Workspace Now
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 text-[#754B39]">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded border border-[var(--accent-forest)]/40 bg-[var(--accent-forest)]/10 p-2 text-[var(--accent-forest)]">
          {notice}
        </div>
      )}

      {/* Quick Add Resource linked to this Company */}
      <form
        onSubmit={(e) => void handleAddResource(e)}
        className="grid gap-2 sm:grid-cols-5 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5"
      >
        <input
          type="text"
          required
          aria-label="Resource Title"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="Resource title (e.g. Eng Docs)"
          className="sm:col-span-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
        />
        <input
          type="url"
          aria-label="Resource URL"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://..."
          className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1"
        />
        <div className="flex gap-1">
          <select
            aria-label="Resource Type"
            value={resType}
            onChange={(e) => setResType(e.target.value as ResourceType)}
            className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-1"
          >
            <option value="docs">Docs</option>
            <option value="course">Course</option>
            <option value="article">Article</option>
            <option value="practice">Practice</option>
            <option value="interview_exp">Interview Exp</option>
            <option value="note">Note</option>
          </select>
          <select
            aria-label="Cost Classification"
            value={costClass}
            onChange={(e) => setCostClass(e.target.value as CostClassification)}
            className="w-1/2 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-1"
          >
            <option value="free">Free</option>
            <option value="free_course_paid_certificate">Free / Paid Cert</option>
            <option value="freemium">Freemium</option>
            <option value="paid">Paid</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>
        <button
          type="submit"
          disabled={busy}
          className="inline-flex items-center justify-center gap-1 rounded bg-[var(--accent-forest)] px-2.5 py-1 font-medium text-white"
        >
          <Plus className="h-3.5 w-3.5" />
          Add Resource
        </button>
      </form>

      {/* Pending Research Suggestions Queue */}
      {pendingSuggestions.length > 0 && (
        <div className="space-y-1.5 rounded border border-[var(--accent-forest)]/35 bg-[var(--accent-forest)]/5 p-2.5">
          <p className="font-semibold text-[var(--text-primary)]">
            Pending Research Resource Suggestions ({pendingSuggestions.length})
          </p>
          {pendingSuggestions.map((s) => (
            <div
              key={s.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--bg-surface)] px-2.5 py-1.5"
            >
              <div className="min-w-0">
                <p className="font-medium truncate">{s.title}</p>
                <p className="text-[10px] text-[var(--text-secondary)] truncate">{s.url}</p>
              </div>
              <div className="flex items-center gap-1.5">
                <StatusBadge label={COST_LABELS[s.cost_classification]} tone="sage" />
                <button
                  type="button"
                  onClick={() => void handleReviewSuggestion(s.id, "approve")}
                  className="rounded bg-[var(--accent-forest)] px-2 py-0.5 text-white"
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() => void handleReviewSuggestion(s.id, "reject")}
                  className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[#754B39]"
                >
                  Reject
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Sync Conflicts & Discovered Untracked Local Files */}
      {syncReport && (
        <div className="space-y-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold">
              Sync Report ({syncReport.sync_mode} · {syncReport.status})
            </span>
            <span className="font-mono text-[10px] text-[var(--text-secondary)]">
              {syncReport.index_rel_path}
            </span>
          </div>

          {syncReport.conflicts.length > 0 && (
            <div className="rounded border border-[#754B39]/40 bg-[#754B39]/10 p-2 space-y-1 text-[#754B39]">
              <div className="flex items-center justify-between">
                <p className="font-semibold">
                  Manual Disk Edits Preserved ({syncReport.conflicts.length} conflict(s))
                </p>
                <button
                  type="button"
                  onClick={() => void handleSync("apply", "overwrite_app")}
                  className="rounded border border-[#754B39] px-2 py-0.5 text-[10px] font-medium"
                >
                  Overwrite with App Index
                </button>
              </div>
              {syncReport.conflicts.map((c) => (
                <p key={c.relative_path} className="font-mono text-[10px]">
                  Preserved: {c.relative_path}
                </p>
              ))}
            </div>
          )}

          {syncReport.discovered_files.length > 0 && (
            <div className="space-y-1">
              <p className="font-semibold text-[var(--text-primary)]">
                Discovered Local Workspace Files ({syncReport.discovered_files.length})
              </p>
              {syncReport.discovered_files.map((df) => (
                <div
                  key={df.relative_path}
                  className="flex flex-wrap items-center justify-between gap-2 rounded bg-[var(--bg-canvas)] px-2 py-1"
                >
                  <span className="font-mono text-[11px]">{df.relative_path}</span>
                  <button
                    type="button"
                    onClick={() => void handleImportLocalFile(df.relative_path)}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] hover:bg-[var(--bg-elevated)]"
                  >
                    <Upload className="h-3 w-3" />
                    Import into DB
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Linked Resources List */}
      {loading ? (
        <p className="text-[var(--text-secondary)]">Loading company resources...</p>
      ) : resources.length === 0 ? (
        <p className="rounded border border-dashed border-[var(--border-subtle)] p-2.5 text-[var(--text-secondary)]">
          No linked resources yet. Add links above or collect suggestions from Company Research.
        </p>
      ) : (
        <div className="space-y-1.5">
          {resources.map((r) => (
            <div
              key={r.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-medium text-[var(--text-primary)]">{r.title}</span>
                  <StatusBadge
                    label={COST_LABELS[r.cost_classification]}
                    tone={r.cost_classification === "free" ? "forest" : r.cost_classification === "paid" ? "earth" : "sage"}
                  />
                  <span className="rounded bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10px]">
                    {r.resource_type}
                  </span>
                </div>
                {(r.url || r.local_rel_path) && (
                  <p className="font-mono text-[10px] text-[var(--text-secondary)] truncate max-w-[460px]">
                    {r.url ?? r.local_rel_path}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => void handleRemoveFromDb(r.id)}
                className="rounded border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[#754B39] hover:bg-[#754B39]/10"
              >
                Remove Record
              </button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
