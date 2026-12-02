import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectAnalysisPanel } from "./ProjectAnalysisPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ProjectAnalysisPanel", () => {
  it("runs static analysis, renders README reality checks, confirms a skill, and saves contribution", async () => {
    let analyzed = false;
    let skillConfirmed = false;

    const buildReport = () => ({
      repository_id: 5,
      full_name: "vansh-kumar-007/job-intelligence",
      snapshot: analyzed
        ? {
            id: 10,
            repository_id: 5,
            snapshot_version: 1,
            commit_sha: "abc1234",
            commit_date: "2026-12-01T00:00:00Z",
            commit_message: "feat: api",
            analyzer_version: "analyzer_v1.0",
            total_files: 6,
            total_loc: 210,
            primary_architecture: "Full-Stack Web Application (Backend + Frontend)",
            detected_frameworks: ["FastAPI", "React"],
            detected_databases: ["SQLite"],
            entry_points: ["app/main.py"],
            api_endpoints_count: 3,
            has_frontend: true,
            has_backend: true,
            has_docker: false,
            has_ci: true,
            test_status_note: "Detected 1 test files + 1 CI workflows (static only — never executed).",
            diff_from_previous: {},
            readme_present: true,
            readme_sha256: "deadbeef",
            overall_evidence_confidence: "high",
            summary_text: "Full-Stack Web Application: 6 files (210 LOC), frameworks=[FastAPI, React], tests=2 (static only).",
            analyzed_at: "2026-12-02T10:00:00Z",
          }
        : null,
      history: [],
      languages: analyzed
        ? [{ language: "Python", file_count: 3, byte_count: 4200, loc_count: 150, pct: 71.4 }]
        : [],
      dependencies: analyzed
        ? [
            {
              id: 1,
              name: "fastapi",
              canonical_name: "fastapi",
              version_spec: ">=0.115",
              scope: "runtime",
              package_manager: "pip",
              manifest_rel_path: "requirements.txt",
              used_in_code: true,
              import_evidence: ["app/main.py:3"],
            },
            {
              id: 2,
              name: "redis",
              canonical_name: "redis",
              version_spec: ">=5.0",
              scope: "runtime",
              package_manager: "pip",
              manifest_rel_path: "requirements.txt",
              used_in_code: false,
              import_evidence: [],
            },
          ]
        : [],
      test_evidence: analyzed
        ? [
            {
              id: 1,
              framework: "pytest",
              category: "unit_test",
              file_rel_path: "tests/test_api.py",
              execution_status: "not_executed_static_only",
            },
          ]
        : [],
      readme_claims: analyzed
        ? [
            {
              id: 1,
              claim_type: "architecture",
              section_name: "Stack",
              claim_text: "FastAPI REST API backed by SQLite",
              extracted_keywords: ["fastapi", "rest_api", "sqlite"],
              verification_status: "supported_by_code",
              confidence: "high",
              evidence_summary: "Verified static evidence for: fastapi, rest_api (3 routes), sqlite.",
              evidence_refs: [{ file: "app/main.py", line: 10, symbol: "health" }],
            },
            {
              id: 2,
              claim_type: "technology",
              section_name: "Storage",
              claim_text: "Uses MongoDB database",
              extracted_keywords: ["mongodb"],
              verification_status: "potentially_inconsistent",
              confidence: "medium",
              evidence_summary: "Claims mongodb, but code evidence only shows SQLite",
              evidence_refs: [],
            },
          ]
        : [],
      code_evidence: analyzed
        ? [
            {
              id: 1,
              evidence_type: "api_endpoint",
              symbol_or_topic: "rest_api",
              file_rel_path: "app/main.py",
              symbol_name: "health",
              line_start: 10,
              line_end: 12,
              explanation: "HTTP route handler @get on function 'health'.",
              confidence: "high",
            },
          ]
        : [],
      commits: analyzed
        ? [
            {
              commit_sha: "abc1234",
              commit_date: "2026-12-01T00:00:00Z",
              author_name: "Vansh",
              author_login: "vansh-kumar-007",
              message: "feat: api",
              source: "local_git",
              is_shallow_history_only: true,
            },
          ]
        : [],
      skill_suggestions: analyzed
        ? [
            {
              id: 9,
              repository_id: 5,
              skill_id: skillConfirmed ? 3 : null,
              skill_name: "FastAPI",
              canonical_name: "fastapi",
              detected_from: "both",
              evidence_excerpt: "Imported in app/main.py:3",
              evidence_file_path: "requirements.txt",
              user_confirmed: skillConfirmed,
              skill_evidence_id: skillConfirmed ? 44 : null,
              confirmed_at: skillConfirmed ? "2026-12-02T10:05:00Z" : null,
            },
          ]
        : [],
      contribution: {
        repository_id: 5,
        ownership_type: "sole_author",
        user_role: null,
        personal_responsibilities: [],
        implemented_features: [],
        completion_status: "completed",
        verified_metrics_notes: null,
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url.startsWith("/api/v1/github/repositories/5/analysis") && method === "GET") {
        return new Response(JSON.stringify(buildReport()), { status: 200 });
      }
      if (url === "/api/v1/github/repositories/5/analyze" && method === "POST") {
        analyzed = true;
        return new Response(JSON.stringify(buildReport()), { status: 200 });
      }
      if (url === "/api/v1/github/repositories/5/skills/9/confirm" && method === "POST") {
        skillConfirmed = true;
        return new Response(JSON.stringify(buildReport().skill_suggestions[0]), { status: 200 });
      }
      if (url === "/api/v1/github/repositories/5/contribution" && method === "PUT") {
        return new Response(
          JSON.stringify({
            id: 1,
            repository_id: 5,
            ownership_type: "sole_author",
            user_role: "Lead Backend Author",
            personal_responsibilities: ["Designed REST API"],
            implemented_features: ["SQLite persistence"],
            completion_status: "completed",
            verified_metrics_notes: null,
            confirmed_at: "2026-12-02T10:06:00Z",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ error: { message: "Unhandled" } }), { status: 404 });
    });

    render(<ProjectAnalysisPanel repositoryId={5} hasLocalClone={true} />);
    await screen.findByText(/Run Static Analysis/i);

    fireEvent.click(screen.getByRole("button", { name: /Run Static Analysis/i }));

    await screen.findByText(/Supported by Code/i);
    expect(screen.getByText(/Potentially Inconsistent/i)).toBeTruthy();
    expect(screen.getByText(/Used in code \(import verified\)/i)).toBeTruthy();
    expect(screen.getByText(/Declared in manifest only/i)).toBeTruthy();
    expect(screen.getByText(/Static only \(not executed\)/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Confirm to Skills/i }));
    await screen.findByRole("button", { name: /Confirmed in Skills/i });

    fireEvent.change(screen.getByPlaceholderText(/Solo Backend & ML Engineer/i), {
      target: { value: "Lead Backend Author" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Attribution/i }));
    await waitFor(() =>
      expect(screen.getByText(/Saved personal contribution attribution/i)).toBeTruthy(),
    );
  });
});
