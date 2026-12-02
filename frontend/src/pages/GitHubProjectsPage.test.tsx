import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { GitHubProjectsPage } from "./GitHubProjectsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("GitHubProjectsPage", () => {
  it("discovers repositories, selects for shallow clone, and shows depth=1 clone status", async () => {
    let account = {
      id: 1,
      username: "vansh-kumar-007",
      profile_url: "https://github.com/vansh-kumar-007",
      avatar_url: null,
      bio: null,
      public_repos_count: 0,
      followers_count: 0,
      following_count: 0,
      connection_status: "disconnected",
      auth_mode: "public",
      last_error: null,
      last_rate_limit_limit: 60,
      last_rate_limit_remaining: 60,
      last_rate_limit_reset_at: null,
      last_scan_at: null,
    };
    let repos: Array<Record<string, unknown>> = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/github/account" && method === "GET") {
        return new Response(JSON.stringify(account), { status: 200 });
      }
      if (url.startsWith("/api/v1/github/repositories") && method === "GET") {
        return new Response(JSON.stringify(repos), { status: 200 });
      }
      if (url === "/api/v1/github/runs" && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === "/api/v1/github/account/discover" && method === "POST") {
        account = {
          ...account,
          connection_status: "connected",
          public_repos_count: 1,
          last_rate_limit_remaining: 58,
        };
        repos = [
          {
            id: 5,
            account_id: 1,
            github_repo_id: 999,
            owner: "vansh-kumar-007",
            name: "job-intelligence",
            full_name: "vansh-kumar-007/job-intelligence",
            description: "Local FastAPI + SQLite portfolio project",
            html_url: "https://github.com/vansh-kumar-007/job-intelligence",
            clone_url: "https://github.com/vansh-kumar-007/job-intelligence.git",
            default_branch: "main",
            primary_language: "Python",
            languages: { Python: 22000 },
            topics: ["fastapi"],
            stars: 4,
            forks: 1,
            open_issues: 0,
            size_kb: 180,
            is_fork: false,
            is_archived: false,
            is_private: false,
            license_spdx: "MIT",
            license_name: "MIT License",
            repo_created_at: null,
            repo_updated_at: null,
            pushed_at: "2026-12-01T00:00:00Z",
            category: "backend",
            category_manual_override: false,
            selected_for_clone: false,
            excluded: false,
            important: false,
            recent_commits: [],
            last_discovered_at: "2026-12-02T00:00:00Z",
            last_scanned_at: null,
            last_analyzed_at: null,
            clone: null,
          },
        ];
        return new Response(
          JSON.stringify({
            account,
            run: {
              id: 1,
              run_kind: "discover_account",
              status: "completed",
              discovered_count: 1,
              cloned_count: 0,
              updated_count: 0,
              failed_count: 0,
              rate_limit_remaining: 58,
              rate_limit_reset_at: null,
              error_summary: null,
              started_at: "2026-12-02T00:00:00Z",
              finished_at: "2026-12-02T00:00:01Z",
            },
            repositories: repos,
          }),
          { status: 200 },
        );
      }
      if (url === "/api/v1/github/repositories/5/clone" && method === "POST") {
        repos = [
          {
            ...repos[0],
            clone: {
              id: 2,
              repository_id: 5,
              clone_rel_path: "Career_Vault/GitHub_Projects/vansh-kumar-007__job-intelligence",
              clone_status: "cloned",
              clone_depth: 1,
              shallow_branch: "main",
              head_commit_sha: "deadbeef1234",
              head_commit_date: "2026-12-01T00:00:00Z",
              head_commit_message: "feat: initial api",
              is_dirty_tree: false,
              disk_size_bytes: 24576,
              last_error: null,
              cloned_at: "2026-12-02T00:01:00Z",
              last_updated_at: "2026-12-02T00:01:00Z",
            },
          },
        ];
        return new Response(JSON.stringify(repos[0]), { status: 200 });
      }
      return new Response("{}", { status: 404 });
    });

    render(<GitHubProjectsPage />);

    await waitFor(() => {
      expect(screen.getByText(/No GitHub Repositories Discovered Yet/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Discover Repositories/i }));
    await waitFor(() => {
      expect(screen.getByText("vansh-kumar-007/job-intelligence")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Shallow Clone" }));
    await waitFor(() => {
      expect(screen.getByText(/Clone: cloned/i)).toBeInTheDocument();
    });
  });
});
