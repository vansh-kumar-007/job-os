import { apiFetch } from "./client";

export type RepoCategory =
  | "ai_ml"
  | "llm_applied_ai"
  | "backend"
  | "frontend"
  | "full_stack"
  | "data_science"
  | "automation"
  | "developer_tools"
  | "other";

export type CloneStatus =
  | "not_cloned"
  | "cloned"
  | "updating"
  | "dirty"
  | "missing_on_disk"
  | "error";

export interface GitHubAccount {
  id: number | null;
  username: string;
  profile_url: string;
  avatar_url: string | null;
  bio: string | null;
  public_repos_count: number;
  followers_count: number;
  following_count: number;
  connection_status: "connected" | "rate_limited" | "error" | "disconnected";
  auth_mode: "public" | "token_configured";
  last_error: string | null;
  last_rate_limit_limit: number | null;
  last_rate_limit_remaining: number | null;
  last_rate_limit_reset_at: string | null;
  last_scan_at: string | null;
}

export interface GitHubCloneRecord {
  id: number;
  repository_id: number;
  clone_rel_path: string;
  clone_status: CloneStatus;
  clone_depth: number;
  shallow_branch: string | null;
  head_commit_sha: string | null;
  head_commit_date: string | null;
  head_commit_message: string | null;
  is_dirty_tree: boolean;
  disk_size_bytes: number;
  last_error: string | null;
  cloned_at: string | null;
  last_updated_at: string | null;
}

export interface GitHubRepository {
  id: number;
  account_id: number;
  github_repo_id: number;
  owner: string;
  name: string;
  full_name: string;
  description: string | null;
  html_url: string;
  clone_url: string;
  default_branch: string;
  primary_language: string | null;
  languages: Record<string, number>;
  topics: string[];
  stars: number;
  forks: number;
  open_issues: number;
  size_kb: number;
  is_fork: boolean;
  is_archived: boolean;
  is_private: boolean;
  license_spdx: string | null;
  license_name: string | null;
  repo_created_at: string | null;
  repo_updated_at: string | null;
  pushed_at: string | null;
  category: RepoCategory;
  category_manual_override: boolean;
  selected_for_clone: boolean;
  excluded: boolean;
  important: boolean;
  recent_commits: Array<Record<string, unknown>>;
  last_discovered_at: string;
  last_scanned_at: string | null;
  last_analyzed_at: string | null;
  clone: GitHubCloneRecord | null;
}

export interface GitHubScanRun {
  id: number;
  run_kind: string;
  status: string;
  discovered_count: number;
  cloned_count: number;
  updated_count: number;
  failed_count: number;
  rate_limit_remaining: number | null;
  rate_limit_reset_at: string | null;
  error_summary: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface GitHubDiscoveryResult {
  account: GitHubAccount;
  run: GitHubScanRun;
  repositories: GitHubRepository[];
}

export function fetchGitHubAccount(): Promise<GitHubAccount> {
  return apiFetch<GitHubAccount>("/github/account");
}

export function discoverGitHubRepositories(payload?: {
  username?: string;
  include_forks?: boolean;
  include_archived?: boolean;
  use_token_if_configured?: boolean;
}): Promise<GitHubDiscoveryResult> {
  return apiFetch<GitHubDiscoveryResult>("/github/account/discover", {
    method: "POST",
    body: JSON.stringify(payload ?? {}),
  });
}

export function listGitHubRepositories(params?: {
  include_forks?: boolean;
  include_archived?: boolean;
  include_excluded?: boolean;
  category?: string;
}): Promise<GitHubRepository[]> {
  const sp = new URLSearchParams();
  if (params?.include_forks !== undefined) sp.set("include_forks", String(params.include_forks));
  if (params?.include_archived !== undefined) sp.set("include_archived", String(params.include_archived));
  if (params?.include_excluded !== undefined) sp.set("include_excluded", String(params.include_excluded));
  if (params?.category) sp.set("category", params.category);
  const qs = sp.toString();
  return apiFetch<GitHubRepository[]>(`/github/repositories${qs ? `?${qs}` : ""}`);
}

export function updateGitHubRepository(
  repoId: number,
  payload: Partial<{
    category: RepoCategory;
    selected_for_clone: boolean;
    excluded: boolean;
    important: boolean;
  }>,
): Promise<GitHubRepository> {
  return apiFetch<GitHubRepository>(`/github/repositories/${repoId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function bulkSelectGitHubRepositories(payload: {
  repository_ids: number[];
  selected_for_clone?: boolean;
  excluded?: boolean;
  important?: boolean;
}): Promise<GitHubRepository[]> {
  return apiFetch<GitHubRepository[]>("/github/repositories/bulk-select", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function refreshGitHubRepoMeta(repoId: number): Promise<GitHubRepository> {
  return apiFetch<GitHubRepository>(`/github/repositories/${repoId}/refresh-meta`, {
    method: "POST",
  });
}

export function cloneOrUpdateGitHubRepo(repoId: number): Promise<GitHubRepository> {
  return apiFetch<GitHubRepository>(`/github/repositories/${repoId}/clone`, {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function syncSelectedGitHubClones(): Promise<GitHubRepository[]> {
  return apiFetch<GitHubRepository[]>("/github/clones/sync-selected", {
    method: "POST",
    body: JSON.stringify({}),
  });
}

export function removeGitHubClone(repoId: number): Promise<GitHubRepository> {
  return apiFetch<GitHubRepository>(`/github/repositories/${repoId}/clone`, {
    method: "DELETE",
  });
}

export function listGitHubScanRuns(): Promise<GitHubScanRun[]> {
  return apiFetch<GitHubScanRun[]>("/github/runs");
}
