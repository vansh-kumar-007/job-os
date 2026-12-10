import { useCallback, useEffect, useState } from "react";
import { Link, useInRouterContext } from "react-router-dom";
import {
  FolderGit2,
  RefreshCw,
  DownloadCloud,
  Star,
  Trash2,
  ExternalLink,
  ShieldCheck,
  Code2,
} from "lucide-react";
import {
  bulkSelectGitHubRepositories,
  cloneOrUpdateGitHubRepo,
  discoverGitHubRepositories,
  fetchGitHubAccount,
  listGitHubRepositories,
  listGitHubScanRuns,
  refreshGitHubRepoMeta,
  removeGitHubClone,
  syncSelectedGitHubClones,
  updateGitHubRepository,
  type GitHubAccount,
  type GitHubRepository,
  type GitHubScanRun,
  type RepoCategory,
} from "../api/github";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ProjectAnalysisPanel } from "../components/ProjectAnalysisPanel";
import { EmptyState, ErrorState } from "../components/StatePanels";
import { StatusBadge } from "../components/StatusBadge";

const CATEGORY_OPTIONS: Array<{ value: RepoCategory; label: string }> = [
  { value: "llm_applied_ai", label: "LLM / Applied AI" },
  { value: "ai_ml", label: "AI / ML" },
  { value: "backend", label: "Backend" },
  { value: "frontend", label: "Frontend" },
  { value: "full_stack", label: "Full-Stack" },
  { value: "data_science", label: "Data Science" },
  { value: "automation", label: "Automation" },
  { value: "developer_tools", label: "Developer Tools" },
  { value: "other", label: "Other" },
];

export function GitHubProjectsPage() {
  const inRouter = useInRouterContext();
  const [account, setAccount] = useState<GitHubAccount | null>(null);
  const [repos, setRepos] = useState<GitHubRepository[]>([]);
  const [runs, setRuns] = useState<GitHubScanRun[]>([]);
  const [usernameInput, setUsernameInput] = useState("");
  const [includeForks, setIncludeForks] = useState(false);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [useToken, setUseToken] = useState(false);
  const [loading, setLoading] = useState(true);
  const [discovering, setDiscovering] = useState(false);
  const [cloningId, setCloningId] = useState<number | null>(null);
  const [syncingSelected, setSyncingSelected] = useState(false);
  const [expandedRepoId, setExpandedRepoId] = useState<number | null>(null);
  const [removeTarget, setRemoveTarget] = useState<GitHubRepository | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [acc, list, runList] = await Promise.all([
        fetchGitHubAccount(),
        listGitHubRepositories({ include_forks: includeForks, include_archived: includeArchived }),
        listGitHubScanRuns(),
      ]);
      setAccount(acc);
      setUsernameInput((prev) => prev || acc.username);
      setRepos(list);
      setRuns(runList);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load GitHub Portfolio.");
    } finally {
      setLoading(false);
    }
  }, [includeForks, includeArchived]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleDiscover() {
    setDiscovering(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await discoverGitHubRepositories({
        username: usernameInput.trim() || undefined,
        include_forks: includeForks,
        include_archived: includeArchived,
        use_token_if_configured: useToken,
      });
      setAccount(res.account);
      setFeedback(
        `Discovered ${res.run.discovered_count} repositories for ${res.account.username} (remaining rate limit: ${res.account.last_rate_limit_remaining ?? "?"}).`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "GitHub discovery failed.");
    } finally {
      setDiscovering(false);
    }
  }

  async function handleBulkSelectSuitable() {
    const suitableIds = repos
      .filter((r) => !r.is_fork && !r.is_archived && !r.excluded && r.size_kb <= 250_000)
      .map((r) => r.id);
    if (!suitableIds.length) return;
    await bulkSelectGitHubRepositories({
      repository_ids: suitableIds,
      selected_for_clone: true,
    });
    setFeedback(`Selected ${suitableIds.length} owned, active repositories for shallow cloning.`);
    await loadAll();
  }

  async function handleClone(repo: GitHubRepository) {
    setCloningId(repo.id);
    setError(null);
    setFeedback(null);
    try {
      const updated = await cloneOrUpdateGitHubRepo(repo.id);
      setFeedback(
        `Shallow clone (${updated.clone?.clone_status}) ready at ${updated.clone?.clone_rel_path}.`,
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to clone ${repo.full_name}.`);
    } finally {
      setCloningId(null);
    }
  }

  async function handleSyncSelected() {
    setSyncingSelected(true);
    setError(null);
    setFeedback(null);
    try {
      const res = await syncSelectedGitHubClones();
      setFeedback(`Synced ${res.length} selected repository shallow clones safely.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Bulk shallow sync failed.");
    } finally {
      setSyncingSelected(false);
    }
  }

  async function handleConfirmRemove() {
    if (!removeTarget) return;
    try {
      await removeGitHubClone(removeTarget.id);
      setFeedback(`Removed managed shallow clone for ${removeTarget.full_name}.`);
      setRemoveTarget(null);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete clone folder.");
    }
  }

  const selectedCount = repos.filter((r) => r.selected_for_clone && !r.excluded).length;
  const clonedCount = repos.filter((r) => r.clone?.clone_status === "cloned").length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="font-serif-heading text-2xl font-semibold text-[var(--text-primary)]">
            GitHub Portfolio &amp; Shallow Clone Manager
          </h1>
          <p className="mt-1 text-sm text-[var(--text-secondary)]">
            Read-only discovery from official <code>api.github.com</code> and depth-1 shallow local
            clones stored safely inside{" "}
            <code>D:\JobOS_Data\Career_Vault\GitHub_Projects</code>. Never pushes or runs repo code.
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-[var(--text-secondary)]">
          <ShieldCheck className="h-4 w-4 text-[var(--accent-forest)]" />
          <span>Read-only · Hooks &amp; LFS disabled · Shallow depth 1</span>
        </div>
      </div>

      {/* GitHub Profile Connection Card */}
      <section className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            {account?.avatar_url ? (
              <img
                src={account.avatar_url}
                alt={account.username}
                className="h-11 w-11 rounded-full border border-[var(--border-subtle)]"
              />
            ) : (
              <div className="flex h-11 w-11 items-center justify-center rounded-full border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
                <FolderGit2 className="h-5 w-5 text-[var(--accent-forest)]" />
              </div>
            )}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold text-[var(--text-primary)]">
                  @{account?.username ?? "vansh-kumar-007"}
                </span>
                <StatusBadge
                  label={account?.connection_status ?? "disconnected"}
                  tone={account?.connection_status === "connected" ? "forest" : "earth"}
                />
                <StatusBadge
                  label={account?.auth_mode === "token_configured" ? "Read-only PAT Ready" : "Public Keyless"}
                  tone="sage"
                />
              </div>
              <p className="text-xs text-[var(--text-secondary)]">
                {account?.bio || "Official GitHub REST discovery"} · Public repos:{" "}
                {account?.public_repos_count ?? 0} · Rate Limit Remaining:{" "}
                {account?.last_rate_limit_remaining ?? "—"} / {account?.last_rate_limit_limit ?? "60"}
                {account?.last_scan_at && ` · Last scan: ${account.last_scan_at}`}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              aria-label="GitHub username"
              value={usernameInput}
              onChange={(e) => setUsernameInput(e.target.value)}
              placeholder="vansh-kumar-007"
              className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs w-44"
            />
            <button
              type="button"
              disabled={discovering}
              onClick={() => void handleDiscover()}
              className="inline-flex items-center gap-1.5 rounded-md bg-[var(--accent-forest)] px-3.5 py-2 text-xs font-medium text-white hover:bg-[var(--accent-forest)]/90 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${discovering ? "animate-spin" : ""}`} />
              {discovering ? "Syncing GitHub..." : "Discover Repositories"}
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs text-[var(--text-secondary)]">
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={includeForks}
              onChange={(e) => setIncludeForks(e.target.checked)}
            />
            Include forks
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
            />
            Include archived
          </label>
          <label className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={useToken}
              onChange={(e) => setUseToken(e.target.checked)}
            />
            Use optional .env GITHUB_TOKEN (higher 5,000/hr quota)
          </label>
        </div>
      </section>

      {feedback && (
        <div className="rounded border border-[#354C3C]/40 bg-[#354C3C]/10 px-3 py-2 text-xs text-[#354C3C]">
          {feedback}
        </div>
      )}
      {error && <ErrorState title="GitHub Portfolio Error" message={error} />}

      {/* Bulk Selection & Clone Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-3 text-xs">
        <span>
          Inventory: <strong>{repos.length}</strong> repositories · Selected:{" "}
          <strong>{selectedCount}</strong> · Cloned locally: <strong>{clonedCount}</strong>
        </span>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleBulkSelectSuitable()}
            className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 font-medium hover:bg-[var(--bg-surface)]"
          >
            Select All Suitable Owned Repos
          </button>
          <button
            type="button"
            disabled={syncingSelected || selectedCount === 0}
            onClick={() => void handleSyncSelected()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 font-medium text-white disabled:opacity-50"
          >
            <DownloadCloud className="h-3.5 w-3.5" />
            {syncingSelected ? "Cloning Selected..." : `Shallow Clone Selected (${selectedCount})`}
          </button>
        </div>
      </div>

      {/* Repository Inventory List */}
      {loading ? (
        <p className="text-sm text-[var(--text-secondary)]">Loading repository inventory...</p>
      ) : repos.length === 0 ? (
        <EmptyState
          title="No GitHub Repositories Discovered Yet"
          description="Click Discover Repositories above to query public metadata for vansh-kumar-007 via the official GitHub REST API before selecting projects to shallow-clone."
        />
      ) : (
        <div className="space-y-3">
          {repos.map((repo) => (
            <div
              key={repo.id}
              className={`rounded-lg border p-4 space-y-2.5 text-xs ${
                repo.excluded
                  ? "border-[var(--border-subtle)] bg-[var(--bg-canvas)]/60 opacity-75"
                  : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
              }`}
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      type="checkbox"
                      aria-label={`Select ${repo.name} for clone`}
                      checked={repo.selected_for_clone}
                      onChange={(e) =>
                        void updateGitHubRepository(repo.id, {
                          selected_for_clone: e.target.checked,
                        }).then(loadAll)
                      }
                    />
                    <a
                      href={repo.html_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-sm font-semibold text-[var(--text-primary)] hover:underline"
                    >
                      {repo.full_name}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                    {repo.primary_language && (
                      <StatusBadge label={repo.primary_language} tone="forest" />
                    )}
                    {repo.is_fork && <StatusBadge label="Fork" tone="charcoal" />}
                    {repo.is_archived && <StatusBadge label="Archived" tone="earth" />}
                    <StatusBadge
                      label={`Clone: ${repo.clone?.clone_status ?? "not_cloned"}`}
                      tone={repo.clone?.clone_status === "cloned" ? "forest" : repo.clone?.clone_status === "dirty" ? "earth" : "sage"}
                    />
                    {repo.last_analyzed_at && (
                      <StatusBadge label="Analyzed" tone="forest" />
                    )}
                  </div>
                  <p className="text-[var(--text-secondary)]">
                    {repo.description || "No repository description."}
                  </p>
                  <p className="text-[var(--text-secondary)]">
                    ★ {repo.stars} · Forks {repo.forks} · Size {repo.size_kb} KB · Branch{" "}
                    <code>{repo.default_branch}</code>
                    {repo.license_spdx && ` · License: ${repo.license_spdx}`}
                    {repo.pushed_at && ` · Pushed: ${repo.pushed_at.slice(0, 10)}`}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label={`Category for ${repo.name}`}
                    value={repo.category}
                    onChange={(e) =>
                      void updateGitHubRepository(repo.id, {
                        category: e.target.value as RepoCategory,
                      }).then(loadAll)
                    }
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-xs"
                  >
                    {CATEGORY_OPTIONS.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() =>
                      void updateGitHubRepository(repo.id, { important: !repo.important }).then(
                        loadAll,
                      )
                    }
                    className={`rounded border px-2 py-1 ${
                      repo.important
                        ? "border-[var(--accent-forest)] bg-[var(--accent-forest)]/15 text-[var(--accent-forest)]"
                        : "border-[var(--border-subtle)] text-[var(--text-secondary)]"
                    }`}
                  >
                    <Star className="h-3.5 w-3.5 inline mr-1" />
                    {repo.important ? "Important" : "Star"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void refreshGitHubRepoMeta(repo.id).then(loadAll)}
                    className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 hover:bg-[var(--bg-surface)]"
                  >
                    Refresh Meta
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setExpandedRepoId((prev) => (prev === repo.id ? null : repo.id))
                    }
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 hover:bg-[var(--bg-surface)]"
                  >
                    <Code2 className="h-3.5 w-3.5" />
                    {expandedRepoId === repo.id ? "Hide Analysis" : "Inspect Analysis"}
                  </button>
                  {inRouter ? (
                    <Link
                      to={`/interviews?repo=${repo.id}`}
                      className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2 py-1 font-medium text-[var(--accent-forest)] hover:bg-[#354C3C]/5"
                    >
                      Prepare Deep-Dive
                    </Link>
                  ) : (
                    <a
                      href={`/interviews?repo=${repo.id}`}
                      className="inline-flex items-center gap-1 rounded border border-[var(--accent-forest)] px-2 py-1 font-medium text-[var(--accent-forest)] hover:bg-[#354C3C]/5"
                    >
                      Prepare Deep-Dive
                    </a>
                  )}
                  <button
                    type="button"
                    disabled={cloningId === repo.id || repo.excluded}
                    onClick={() => void handleClone(repo)}
                    className="rounded bg-[var(--accent-forest)] px-2.5 py-1 font-medium text-white disabled:opacity-50"
                  >
                    {cloningId === repo.id
                      ? "Working..."
                      : repo.clone?.clone_status === "cloned"
                        ? "Update Clone"
                        : "Shallow Clone"}
                  </button>
                  {repo.clone && repo.clone.clone_status !== "not_cloned" && (
                    <button
                      type="button"
                      onClick={() => setRemoveTarget(repo)}
                      aria-label={`Remove clone for ${repo.name}`}
                      className="rounded border border-[#754B39]/40 px-2 py-1 text-[#754B39]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>

              {repo.clone?.last_error && (
                <p className="rounded border border-[#754B39]/35 bg-[#754B39]/10 px-2 py-1 text-[11px] text-[#754B39]">
                  Clone notice: {repo.clone.last_error}
                </p>
              )}
              {repo.clone?.head_commit_sha && (
                <p className="text-[11px] text-[var(--text-secondary)] font-mono">
                  HEAD {repo.clone.head_commit_sha.slice(0, 8)} · Depth {repo.clone.clone_depth} ·{" "}
                  {(repo.clone.disk_size_bytes / 1024).toFixed(1)} KB on disk ·{" "}
                  {repo.clone.head_commit_message}
                </p>
              )}
              {expandedRepoId === repo.id && (
                <ProjectAnalysisPanel
                  repositoryId={repo.id}
                  hasLocalClone={
                    repo.clone?.clone_status === "cloned" || repo.clone?.clone_status === "dirty"
                  }
                  onUpdated={() => void loadAll()}
                />
              )}
            </div>
          ))}
        </div>
      )}

      {runs.length > 0 && (
        <details className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-xs">
          <summary className="cursor-pointer font-semibold text-[var(--text-primary)]">
            Recent GitHub Discovery &amp; Clone Runs ({runs.length})
          </summary>
          <div className="mt-2 space-y-1 text-[var(--text-secondary)]">
            {runs.slice(0, 10).map((run) => (
              <div key={run.id} className="flex flex-wrap justify-between gap-2 border-b border-[var(--border-subtle)]/50 py-1">
                <span>
                  {run.run_kind} · <strong>{run.status}</strong> (discovered {run.discovered_count},
                  cloned {run.cloned_count}, updated {run.updated_count})
                </span>
                <span>{run.started_at}</span>
              </div>
            ))}
          </div>
        </details>
      )}

      <ConfirmDialog
        open={Boolean(removeTarget)}
        title="Remove Managed Local Clone"
        description={`Delete local shallow clone folder for ${removeTarget?.full_name}? Repository metadata and scan history remain in SQLite.`}
        confirmLabel="Remove Local Clone"
        onCancel={() => setRemoveTarget(null)}
        onConfirm={() => void handleConfirmRemove()}
      />
    </div>
  );
}
