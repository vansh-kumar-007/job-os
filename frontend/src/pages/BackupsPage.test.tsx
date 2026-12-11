import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BackupsPage } from "./BackupsPage";

afterEach(() => {
  vi.restoreAllMocks();
});

const SAMPLE_WS = {
  backup_policy: {
    frequency: "daily",
    retention_count: 5,
    retention_days: 30,
    min_free_disk_mb: 100,
  },
  last_verified_backup_at: "2026-12-11T08:00:00Z",
  scheduler_command: "D:\\JobOS\\backend\\.venv\\Scripts\\python.exe -m app.cli_backup",
  backups: [
    {
      id: 1,
      backup_id: "bkp_20261211_abc",
      trigger_mode: "manual",
      status: "verified",
      backup_rel_path: "System/Backups/vault_backups/bkp_20261211_abc",
      schema_version: "0.1.0_schema_0044",
      migration_version: "0044",
      db_sha256: "abcdef1234567890",
      db_integrity_result: "ok",
      included_artifact_count: 3,
      total_size_bytes: 204800,
      manifest_rel_path: "System/Backups/vault_backups/bkp_20261211_abc/manifest.json",
      manifest_sha256: "123456abcdef",
      missing_files: [],
      excluded_categories: [".venv"],
      disk_free_bytes: 500000000,
      error_message: null,
      created_at: "2026-12-11T08:00:00Z",
      completed_at: "2026-12-11T08:00:02Z",
    },
  ],
  restore_drills: [],
  exports: [],
  latest_security_audit: null,
  latest_release_verification: null,
};

describe("BackupsPage P12.03", () => {
  it("renders backups, restore drill controls, PII export confirmation, and security audit trigger", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/system/backups/restore") && init?.method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: 1,
              backup_run_id: 1,
              backup_id_ref: "bkp_20261211_abc",
              restore_mode: "staging_drill",
              target_dir_label: "System/Restore_Staging/drill_1",
              status: "staged_verified",
              manifest_verified: true,
              db_integrity_ok: true,
              fk_check_ok: true,
              artifact_hashes_matched: 4,
              total_artifacts_checked: 4,
              missing_or_mismatched: [],
              report: {},
              user_confirmed: false,
              pre_restore_backup_id: null,
              created_at: "2026-12-11T08:01:00Z",
            }),
            { status: 200 },
          ),
        );
      }
      if (url.includes("/system/security-audit/run") && init?.method === "POST") {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: 1,
              audit_version: "sec_audit_v1.0",
              status: "completed",
              critical_count: 0,
              high_count: 0,
              medium_count: 0,
              low_count: 0,
              info_count: 1,
              disclaimer: "NOT a penetration test.",
              findings: [],
              created_at: "2026-12-11T08:02:00Z",
            }),
            { status: 200 },
          ),
        );
      }
      return Promise.resolve(new Response(JSON.stringify(SAMPLE_WS), { status: 200 }));
    });

    render(
      <MemoryRouter>
        <BackupsPage />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText(/Backups, Restore Drills, Data Export & Hardening/i)).toBeInTheDocument();
    });
    expect(screen.getAllByText(/bkp_20261211_abc/).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Non-Recoverable Data Export/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Run Restore Drill" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/system/backups/restore"),
        expect.objectContaining({ method: "POST" }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Run Security Audit" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/system/security-audit/run"),
        expect.objectContaining({ method: "POST" }),
      );
    });
  });
});
