import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CsvImportPanel } from "./CsvImportPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("CsvImportPanel", () => {
  it("previews pasted CSV, exposes unknown columns for mapping, shows row errors, and commits valid rows", async () => {
    let importedCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";

      if (url === "/api/v1/jobs/import/csv/preview" && method === "POST") {
        return new Response(
          JSON.stringify({
            batch_id: 3,
            filename: "pasted_jobs.csv",
            encoding: "utf-8",
            status: "previewed",
            total_rows: 2,
            valid_rows: 1,
            invalid_rows: 1,
            duplicate_rows: 0,
            imported_count: 0,
            updated_count: 0,
            skipped_count: 0,
            failed_count: 0,
            missing_required_count: 1,
            headers: ["company", "title", "mystery_col", "description"],
            column_mapping: {
              company: "company_name",
              title: "title",
              mystery_col: null,
              description: "jd_raw_text",
            },
            unknown_headers: ["mystery_col"],
            available_target_fields: ["title", "company_name", "location", "jd_raw_text", "salary_raw"],
            warnings: [],
            rows: [
              {
                row_number: 2,
                validation_status: "valid",
                outcome: "pending",
                outcome_reason: null,
                imported_job_id: null,
                raw_row: { company: "Acme", title: "AI Engineer" },
                title: "AI Engineer",
                company_name: "Acme",
                location: "Bengaluru",
                work_mode: "hybrid",
                employment_type: "full_time",
                apply_url: null,
                source_name: "User-imported CSV",
                posted_at: null,
                deadline_at: null,
                extracted_skills: ["Python"],
                errors: [],
                warnings: [],
                duplicate_candidates: [],
              },
              {
                row_number: 3,
                validation_status: "invalid",
                outcome: "pending",
                outcome_reason: null,
                imported_job_id: null,
                raw_row: { company: "Beta", title: "" },
                title: null,
                company_name: "Beta",
                location: null,
                work_mode: "unknown",
                employment_type: "unknown",
                apply_url: null,
                source_name: "User-imported CSV",
                posted_at: null,
                deadline_at: null,
                extracted_skills: [],
                errors: [
                  {
                    row_number: 3,
                    field_name: "title",
                    problem: "Job title is missing.",
                    suggested_correction: "Provide a role title",
                  },
                ],
                warnings: [],
                duplicate_candidates: [],
              },
            ],
            created_at: "2026-12-02T00:00:00Z",
            completed_at: null,
          }),
          { status: 200 },
        );
      }

      if (url === "/api/v1/jobs/import/csv/3/commit" && method === "POST") {
        return new Response(
          JSON.stringify({
            batch_id: 3,
            filename: "pasted_jobs.csv",
            encoding: "utf-8",
            status: "completed",
            total_rows: 2,
            valid_rows: 1,
            invalid_rows: 1,
            duplicate_rows: 0,
            imported_count: 1,
            updated_count: 0,
            skipped_count: 1,
            failed_count: 0,
            missing_required_count: 1,
            headers: ["company", "title", "mystery_col", "description"],
            column_mapping: {},
            unknown_headers: [],
            available_target_fields: ["title"],
            warnings: [],
            rows: [],
            created_at: "2026-12-02T00:00:00Z",
            completed_at: "2026-12-02T00:01:00Z",
          }),
          { status: 200 },
        );
      }

      throw new Error(`Unexpected fetch: ${method} ${url}`);
    });

    render(
      <CsvImportPanel
        onJobsImported={() => {
          importedCalls += 1;
        }}
      />,
    );

    fireEvent.change(screen.getByLabelText(/Paste CSV Content/i), {
      target: { value: "company,title,mystery_col,description\nAcme,AI Engineer,x,Build Python systems." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Parse & Preview CSV/i }));

    await waitFor(() => {
      expect(screen.getByText(/CSV Batch #3/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/mystery_col \(Unknown\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Job title is missing/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Import Valid Rows/i }));
    await waitFor(() => {
      expect(screen.getByText(/1 imported/i)).toBeInTheDocument();
    });
    expect(importedCalls).toBe(1);
  });
});
