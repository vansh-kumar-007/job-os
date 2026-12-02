import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResumeIntelligencePanel } from "./ResumeIntelligencePanel";

const mockDossier = {
  job_id: 7,
  job_title: "Backend ML Intern",
  company_name: "Meridian Labs",
  jd_present: true,
  latest_extraction: {
    id: 1,
    job_id: 7,
    agent_run_id: 12,
    jd_sha256: "abc",
    extraction_method: "deterministic_sanitized",
    status: "succeeded" as const,
    requirements_count: 2,
    injection_signals_detected: 1,
    injection_warnings: ["Sanitized suspicious directive on JD line 6."],
    warnings: [],
    summary_text: "Extracted 2 requirements",
    created_at: "2026-12-03T00:00:00Z",
  },
  coverage: {
    formula_version: "p7.02_evidence_coverage_v1",
    is_ats_score: false as const,
    disclaimer:
      "Internal evidence-coverage estimate computed strictly from verified JobOS records; NOT an employer ATS score or hiring probability.",
    classification_weights: {
      direct_evidence: 1.0,
      partial_evidence: 0.6,
      transferable_evidence: 0.35,
      needs_review: 0.15,
      unsupported: 0.0,
    },
    priority_weights: {
      mandatory: 2.0,
      needs_review: 1.25,
      preferred: 1.0,
      optional: 0.5,
    },
    coverage_estimate_pct: 67.5,
    mandatory_coverage_pct: 67.5,
    direct_count: 1,
    partial_count: 0,
    transferable_count: 1,
    needs_review_count: 0,
    unsupported_count: 0,
    total_requirements: 2,
    by_semantic_role: {},
  },
  items: [
    {
      requirement_id: 101,
      category_group: "technical",
      subcategory: "language",
      classification: "mandatory",
      normalized_key: "python",
      display_label: "Python",
      value_text: "Python",
      source_excerpt: "Strong Python backend engineering.",
      source_section: "requirements",
      extraction_confidence: "high",
      user_confirmed: false,
      matched_skill_id: 1,
      matched_skill_name: "Python",
      matched_skill_level: "L4",
      annotation: {
        id: 1,
        job_id: 7,
        requirement_id: 101,
        semantic_role: "required_skill" as const,
        canonical_concept: "python",
        is_multi_word_phrase: false,
        aliases_matched: ["Python"],
        original_jd_phrases: ["Strong Python backend engineering."],
        prompt_injection_sanitized: true,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
      primary_mapping: {
        id: 201,
        job_id: 7,
        requirement_id: 101,
        requirement_signature: "language:python",
        source_type: "skill" as const,
        source_ref_id: 1,
        source_title: "Skill: Python (L4)",
        supporting_excerpt: "Skills Matrix L4 (24 months).",
        source_url_or_path: null,
        match_classification: "direct_evidence" as const,
        confidence: 0.95,
        proficiency_note: "Verified L4",
        reason: "Direct verified match in Skills Matrix.",
        is_primary: true,
        human_review_status: "auto" as const,
        reviewer_note: null,
        agent_run_id: 12,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
      alternate_mappings: [],
    },
    {
      requirement_id: 102,
      category_group: "technical",
      subcategory: "database",
      classification: "mandatory",
      normalized_key: "postgresql",
      display_label: "PostgreSQL",
      value_text: "PostgreSQL",
      source_excerpt: "PostgreSQL experience.",
      source_section: "requirements",
      extraction_confidence: "high",
      user_confirmed: false,
      matched_skill_id: null,
      matched_skill_name: null,
      matched_skill_level: null,
      annotation: null,
      primary_mapping: {
        id: 202,
        job_id: 7,
        requirement_id: 102,
        requirement_signature: "database:postgresql",
        source_type: "skill" as const,
        source_ref_id: 2,
        source_title: "Sibling Skill: SQLite (L3)",
        supporting_excerpt: "Candidate has SQLite.",
        source_url_or_path: null,
        match_classification: "transferable_evidence" as const,
        confidence: 0.55,
        proficiency_note: "Transferable sibling only.",
        reason: "SQLite is transferable to PostgreSQL.",
        is_primary: true,
        human_review_status: "auto" as const,
        reviewer_note: null,
        agent_run_id: 12,
        created_at: "2026-12-03T00:00:00Z",
        updated_at: "2026-12-03T00:00:00Z",
      },
      alternate_mappings: [],
    },
  ],
  unsupported_gaps: [
    {
      requirement_id: 102,
      display_label: "PostgreSQL",
      classification: "mandatory",
      semantic_role: "required_skill" as const,
      match_classification: "transferable_evidence" as const,
      reason: "SQLite is transferable to PostgreSQL.",
      suggested_action: "Mention sibling skill honestly ONLY as transferable background.",
    },
  ],
  warnings: ["Sanitized suspicious directive on JD line 6."],
  audit_logs: [],
};

describe("ResumeIntelligencePanel", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders non-ATS disclaimer, evidence classifications, and triggers analyze", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/resume-intelligence") && (!init || init.method !== "POST")) {
        return new Response(JSON.stringify(mockDossier), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.endsWith("/resume-intelligence/analyze")) {
        return new Response(JSON.stringify(mockDossier), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      if (url.includes("/mappings/201")) {
        return new Response(
          JSON.stringify({
            ...mockDossier.items[0].primary_mapping,
            human_review_status: "confirmed",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response("Not found", { status: 404 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <ResumeIntelligencePanel jobId={7} />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/NOT an employer ATS score/i)).toBeInTheDocument();
    expect(screen.getByText("Skill: Python (L4)")).toBeInTheDocument();
    expect(screen.getByText("Sibling Skill: SQLite (L3)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Extract JD & Map Evidence/i }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((c) => String(c[0]).includes("/resume-intelligence/analyze")),
      ).toBe(true);
    });

    fireEvent.click(screen.getAllByRole("button", { name: /Confirm/i })[0]);
    await waitFor(() => {
      expect(fetchMock.mock.calls.some((c) => String(c[0]).includes("/mappings/201"))).toBe(true);
    });
  });
});
