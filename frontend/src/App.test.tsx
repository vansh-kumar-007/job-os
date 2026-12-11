import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const MOCK_HEALTH = {
  status: "ok",
  version: "0.1.0",
  environment: "test",
  python_version: "3.13.13",
  data_dir: {
    path: "D:\\JobOS_Data",
    exists: true,
    writable: true,
  },
  database: {
    connected: true,
    db_path: "D:\\JobOS_Data\\System\\job_os.db",
    journal_mode: "wal",
    foreign_keys_enabled: true,
    migrations_applied: 1,
    error: null,
  },
  disk_headroom: [
    { drive: "C:", total_gb: 157.74, free_gb: 2.21 },
    { drive: "D:", total_gb: 158.24, free_gb: 77.57 },
    { drive: "E:", total_gb: 158.24, free_gb: 87.38 },
  ],
  timestamp: "2026-12-02T00:00:00Z",
};

const MOCK_SETTINGS = {
  runtime: {
    jobos_env: "test",
    jobos_log_level: "INFO",
    jobos_data_dir: "D:\\JobOS_Data",
    sqlite_db_path: "D:\\JobOS_Data\\System\\job_os.db",
    jobos_api_host: "127.0.0.1",
    jobos_api_port: 8000,
    jobos_frontend_url: "http://127.0.0.1:5173",
    cache_paths: {
      uv_cache_dir: "E:\\JobOS_Cache\\uv",
      playwright_browsers_path: "E:\\JobOS_Cache\\playwright",
      ollama_models: "E:\\JobOS_Models",
      jobos_latex_cache_dir: "E:\\JobOS_Cache\\latex",
    },
    ai: {
      default_provider: "ollama",
      ollama_base_url: "http://127.0.0.1:11434",
      ollama_default_model: null,
      gemini_default_model: "gemini-3.5-flash-lite",
      gemini_allow_sensitive_data: false,
      gemini_require_approval_for_pii: true,
      gemini_disable_grounding: true,
    },
    github_username: "vansh-kumar-007",
    jobos_automation_mode: "approval_gated",
    credentials_configured: {
      gemini_api_key: false,
      github_token: false,
      himalayas_api_key: false,
      the_muse_api_key: false,
      adzuna_credentials: false,
    },
  },
  preferences: {
    theme: "light" as const,
    default_follow_up_days: 7,
    compact_tables: false,
    timezone: "Asia/Kolkata",
  },
};

const MOCK_QUEUE = {
  timezone: "Asia/Kolkata",
  today_local: "2026-12-02",
  counts: {
    overdue: 0,
    due_today: 1,
    upcoming: 1,
    snoozed: 0,
    completed: 0,
    dismissed: 0,
    stale: 0,
  },
  overdue: [],
  due_today: [
    {
      id: 7,
      application_id: 1,
      company_id: 1,
      job_title_snapshot: "ML Engineer",
      company_name_snapshot: "Acme Robotics",
      application_status: "applied",
      contact_name: "Priya",
      title: "Follow up on ML Engineer submission",
      description: null,
      due_date: "2026-12-02",
      due_time: null,
      effective_due_date: "2026-12-02",
      reminder_type: "application_follow_up",
      priority: "medium",
      base_status: "open",
      display_bucket: "due_today",
      days_delta: 0,
      snoozed_until: null,
      source_event_id: null,
      dedup_key: null,
      stale_flag: false,
      stale_reason: null,
      completed_at: null,
      created_at: "2026-12-02T00:00:00Z",
      updated_at: "2026-12-02T00:00:00Z",
    },
  ],
  upcoming: [],
  completed_recently: [],
  applications_awaiting_action: [],
};

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
});

describe("JOB OS Frontend Foundation", () => {
  it("renders Overview with live health diagnostics and navigates across routes", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_HEALTH), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/follow-ups/queue")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_QUEUE), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/settings")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_SETTINGS), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("API: Connected")).toBeInTheDocument();
    });
    expect(screen.getByText("CONNECTED")).toBeInTheDocument();
    expect(screen.getByText("WRITABLE")).toBeInTheDocument();
    expect(await screen.findByText("Follow up on ML Engineer submission")).toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("link", { name: /Analytics/i })[0]);
    await waitFor(() => {
      expect(screen.getByText(/Career & Pipeline Analytics/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getAllByRole("link", { name: /Backups/i })[0]);
    await waitFor(() => {
      expect(screen.getByText(/Backups, Restore Drills, Data Export/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: /Settings/i }));
    await waitFor(() => {
      expect(screen.getByText("Secrets Masked")).toBeInTheDocument();
    });
    expect(screen.getByText(/vansh-kumar-007/)).toBeInTheDocument();
  });

  it("persists Settings preferences via PATCH /api/v1/settings", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_HEALTH), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/follow-ups/queue")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_QUEUE), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      if (url.endsWith("/settings") && init?.method === "PATCH") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              ...MOCK_SETTINGS,
              preferences: { ...MOCK_SETTINGS.preferences, theme: "dark" },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        );
      }
      if (url.endsWith("/settings")) {
        return Promise.resolve(
          new Response(JSON.stringify(MOCK_SETTINGS), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        );
      }
      return Promise.resolve(new Response("{}", { status: 404 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("API: Connected")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("link", { name: /Settings/i }));
    await waitFor(() => {
      expect(screen.getByText("Secrets Masked")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /^dark$/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Preferences saved to SQLite settings table."),
      ).toBeInTheDocument();
      expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    });
  });

  it("renders error state cleanly when backend is unreachable", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new Error("Connection refused"))),
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Backend Diagnostics Unavailable")).toBeInTheDocument();
    });
    expect(screen.getByText("API: Offline")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry/i })).toBeInTheDocument();
  });

  it("supports Quick Jump shortcut and Heritage & Forest theme toggle", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/follow-ups/queue")) {
          return Promise.resolve(
            new Response(JSON.stringify(MOCK_QUEUE), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        if (url.endsWith("/health")) {
          return Promise.resolve(
            new Response(JSON.stringify(MOCK_HEALTH), {
              status: 200,
              headers: { "Content-Type": "application/json" },
            }),
          );
        }
        if (url.includes("/insights/market")) {
          return Promise.resolve(
            new Response(
              JSON.stringify({
                scope_disclaimer: "Tracked jobs only",
                has_data: false,
                total_jobs_tracked: 0,
                filtered_jobs_count: 0,
                analyzed_jobs_count: 0,
                excluded_unextracted_jobs_count: 0,
                stale_extraction_jobs_count: 0,
                excluded_jobs: [],
                applied_filters: {
                  job_scope: "all",
                  role_category: null,
                  source: null,
                  classification_filter: "all",
                  date_from: null,
                  date_to: null,
                  timezone: "Asia/Kolkata",
                },
                available_roles: [],
                available_sources: [],
                top_skills: [],
                role_demands: [],
                recurring_gaps: [],
                requirement_patterns: [],
              }),
              { status: 200, headers: { "Content-Type": "application/json" } },
            ),
          );
        }
        return Promise.resolve(new Response("{}", { status: 404 }));
      }),
    );

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("API: Connected")).toBeInTheDocument();
    });

    const toggleBtn = screen.getByRole("button", { name: /Toggle color theme/i });
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    fireEvent.click(toggleBtn);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    expect(screen.getByRole("dialog", { name: /Quick navigation/i })).toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText(/Jump to module/i), {
      target: { value: "Market Insights" },
    });
    const quickJumpMatches = screen.getAllByText("Market Insights");
    fireEvent.click(quickJumpMatches[quickJumpMatches.length - 1]);
    expect(await screen.findByText(/Market Insights \(Tracked JD Demand\)/i)).toBeInTheDocument();
  });
});
