import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { InterviewsPage } from "./InterviewsPage";

const mockProject = {
  repository_id: 1,
  name: "job-os-backend",
  full_name: "vansh-kumar-007/job-os-backend",
  html_url: "https://github.com/vansh-kumar-007/job-os-backend",
  description: "Local-first career tracker built with FastAPI and SQLite.",
  primary_language: "Python",
  category: "backend",
  clone_status: "cloned",
  has_analysis_snapshot: true,
  snapshot_id: 10,
  snapshot_version: 2,
  primary_architecture: "fastapi_sqlite",
  evidence_confidence: "high",
  detected_frameworks: ["FastAPI", "Pydantic"],
  detected_databases: ["SQLite"],
  ownership_type: "sole_author",
  completion_status: "in_progress",
  verified_skills_count: 3,
  latest_deep_dive_id: null,
  latest_deep_dive_version: null,
  latest_deep_dive_status: null,
  latest_deep_dive_is_stale: false,
};

const baseDeepDive = {
  id: 5,
  repository_id: 1,
  repository_name: "job-os-backend",
  repository_full_name: "vansh-kumar-007/job-os-backend",
  repository_url: "https://github.com/vansh-kumar-007/job-os-backend",
  job_id: 7,
  job_title: "Backend Intern",
  snapshot_id: 10,
  snapshot_version: 2,
  version_number: 1,
  parent_version_id: null,
  source_fingerprint: "fp_123",
  is_stale: false,
  stale_reasons: [],
  status: "draft" as const,
  generation_mode: "deterministic" as const,
  model_name: null,
  agent_run_id: 42,
  generated_pitch_30s:
    "job-os-backend is a local-first career tracker built with FastAPI and SQLite.",
  edited_pitch_30s: null,
  effective_pitch_30s:
    "job-os-backend is a local-first career tracker built with FastAPI and SQLite.",
  pitch_30s_word_count: 13,
  generated_pitch_2m:
    "The motivation behind job-os-backend was local-first career pipeline tracking using FastAPI and SQLite.",
  edited_pitch_2m: null,
  effective_pitch_2m:
    "The motivation behind job-os-backend was local-first career pipeline tracking using FastAPI and SQLite.",
  pitch_2m_word_count: 15,
  generated_architecture_md: "### 1. Overall Architecture `[Verified]`\n- FastAPI + SQLite",
  edited_architecture_md: null,
  effective_architecture_md: "### 1. Overall Architecture `[Verified]`\n- FastAPI + SQLite",
  architecture_mermaid: "flowchart LR\n  API --> DB",
  has_manual_edits: false,
  warnings: ["Manifest-only dependencies excluded: uvicorn-unused."],
  job_emphasis: {
    job_id: 7,
    job_title: "Backend Intern",
    company_name: "Aurora Labs",
    supported_requirements: ["Python", "FastAPI", "SQLite"],
    partial_or_transferable: [],
    unsupported_requirements: ["Kubernetes"],
    recommended_focus_topics: ["Emphasize FastAPI and SQLite boundaries."],
    ranking_score: 84.0,
    disclaimer:
      "Job emphasis adjusts question prioritization only; it NEVER adds unverified skills or metrics.",
  },
  generation_notes: null,
  claims: [
    {
      id: 101,
      deep_dive_id: 5,
      section_key: "ownership",
      claim_text: "Candidate ownership still needs review.",
      classification: "inferred_needs_confirmation" as const,
      evidence_refs: [
        {
          source_type: "project_analysis_snapshot",
          source_ref_id: 10,
          title: "Snapshot v2",
          file_rel_path: null,
          symbol_name: null,
          excerpt: "Static AST scan",
        },
      ],
      user_status: "pending" as const,
      user_note: null,
      is_metric_claim: false,
      is_ownership_claim: true,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  tradeoff_questions: [
    {
      id: 201,
      deep_dive_id: 5,
      question_kind: "tradeoff" as const,
      category: "apis_databases",
      question_order: 1,
      question_text: "Why SQLite for persistence in job-os-backend?",
      evidence_status: "verified" as const,
      generated_concise_answer: "Zero-ops ACID transactions locally.",
      edited_concise_answer: null,
      effective_concise_answer: "Zero-ops ACID transactions locally.",
      technical_reasoning: "Single-node reproducibility.",
      tradeoff_explanation: "Trades horizontal multi-writer scale for local simplicity.",
      evidence_refs: [],
      caveat_or_limitation: "No load test present.",
      follow_up_questions: ["How would you migrate to PostgreSQL?"],
      missing_info_prompt: null,
      is_manually_edited: false,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  question_bank: [
    {
      id: 202,
      deep_dive_id: 5,
      question_kind: "question_bank" as const,
      category: "debugging",
      question_order: 1,
      question_text: "What was the hardest bug you resolved?",
      evidence_status: "needs_user_confirmation" as const,
      generated_concise_answer: null,
      edited_concise_answer: null,
      effective_concise_answer: null,
      technical_reasoning: null,
      tradeoff_explanation: null,
      evidence_refs: [],
      caveat_or_limitation: null,
      follow_up_questions: [],
      missing_info_prompt: "Add a real debugging story instead of fabricating one.",
      is_manually_edited: false,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  version_history: [
    {
      id: 5,
      version_number: 1,
      status: "draft" as const,
      job_id: 7,
      job_title: "Backend Intern",
      snapshot_id: 10,
      generation_mode: "deterministic" as const,
      is_stale: false,
      approved_at: null,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  audit_logs: [
    {
      id: 1,
      deep_dive_id: 5,
      repository_id: 1,
      action: "generated",
      actor: "deterministic",
      details: {},
      created_at: "2026-12-10T00:00:00Z",
    },
  ],
  approved_at: null,
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

describe("InterviewsPage Project Deep-Dive Builder (P9.01)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("lists portfolio projects, generates deep-dive with role emphasis, confirms claims, edits sections, previews regen & approves", async () => {
    let generated = false;
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (url.endsWith("/interviews/projects") && method === "GET") {
        return new Response(
          JSON.stringify([
            generated
              ? { ...mockProject, latest_deep_dive_id: 5, latest_deep_dive_version: 1, latest_deep_dive_status: "draft" }
              : mockProject,
          ]),
          { status: 200 },
        );
      }
      if (url.includes("/api/v1/jobs") && method === "GET") {
        return new Response(
          JSON.stringify([{ id: 7, title: "Backend Intern", company_name: "Aurora Labs" }]),
          { status: 200 },
        );
      }
      if (url.endsWith("/interviews/deep-dives") && method === "POST") {
        generated = true;
        return new Response(JSON.stringify(baseDeepDive), { status: 201 });
      }
      if (url.endsWith("/interviews/deep-dives/5") && method === "GET") {
        return new Response(JSON.stringify(baseDeepDive), { status: 200 });
      }
      if (url.endsWith("/interviews/deep-dives/5/sections") && method === "PATCH") {
        return new Response(
          JSON.stringify({
            ...baseDeepDive,
            status: "reviewed",
            edited_pitch_30s: "Custom edited 30s spoken pitch.",
            effective_pitch_30s: "Custom edited 30s spoken pitch.",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/interviews/deep-dives/5/claims/101") && method === "PATCH") {
        return new Response(
          JSON.stringify({
            ...baseDeepDive,
            claims: [
              {
                ...baseDeepDive.claims[0],
                classification: "user_confirmed",
                user_status: "confirmed",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/interviews/deep-dives/preview-regenerate") && method === "POST") {
        return new Response(
          JSON.stringify({
            repository_id: 1,
            existing_approved_id: null,
            existing_approved_version: null,
            existing_is_stale: false,
            stale_reasons: [],
            existing_manual_edit_count: 1,
            existing_confirmed_claims_count: 1,
            preserved_note: "Preserves prior versions safely.",
            proposed_pitch_30s: "Proposed 30s.",
            proposed_pitch_30s_words: 2,
            proposed_pitch_2m: "Proposed 2m.",
            proposed_pitch_2m_words: 2,
            proposed_architecture_summary: "Arch summary",
            warnings: [],
            job_emphasis: baseDeepDive.job_emphasis,
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/interviews/deep-dives/5/approve") && method === "POST") {
        return new Response(
          JSON.stringify({ ...baseDeepDive, status: "approved" }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <InterviewsPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Interview Center — Project Deep-Dive Builder/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/job-os-backend/i).length).toBeGreaterThanOrEqual(1);

    // Generate Deep-Dive
    fireEvent.click(screen.getByRole("button", { name: /Generate Project Deep-Dive/i }));
    expect(await screen.findByText(/Deep-Dive v1/i)).toBeInTheDocument();
    expect(
      screen.getAllByText(/Role Emphasis: Backend Intern/i).length,
    ).toBeGreaterThanOrEqual(1);

    // Edit & save 30s pitch
    const p30Box = screen.getByLabelText("30-Second Project Pitch");
    fireEvent.change(p30Box, { target: { value: "Custom edited 30s spoken pitch." } });
    fireEvent.click(screen.getByRole("button", { name: /Save 30s Edit/i }));
    await waitFor(() => {
      expect(screen.getByText(/Saved edits to pitch 30s/i)).toBeInTheDocument();
    });

    // Review Claim -> Confirm
    fireEvent.click(screen.getByRole("tab", { name: /Claims/i }));
    fireEvent.click(screen.getByRole("button", { name: /^Confirm$/i }));
    await waitFor(() => {
      expect(screen.getByText(/user_confirmed/i)).toBeInTheDocument();
    });

    // Check Question Bank explicitly flags missing debugging answer instead of fabricating
    fireEvent.click(screen.getByRole("tab", { name: /Question Bank/i }));
    expect(
      screen.getByText(/Add a real debugging story instead of fabricating one/i),
    ).toBeInTheDocument();

    // Preview Regenerate & Approve
    fireEvent.click(screen.getByRole("button", { name: /Preview Regenerate/i }));
    expect(await screen.findByText(/Regeneration Preview/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Approve Version/i }));
    expect(await screen.findByText(/Approved deep-dive v1/i)).toBeInTheDocument();
  });
});
