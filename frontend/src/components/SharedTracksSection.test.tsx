import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LearningPage } from "../pages/LearningPage";
import { SharedTracksSection } from "./SharedTracksSection";

const baseResource = {
  id: 30,
  title: "PostgreSQL Official Tutorial",
  resource_type: "docs" as const,
  url: "https://www.postgresql.org/docs/current/tutorial.html",
  canonical_url: "https://www.postgresql.org/docs/current/tutorial.html",
  local_rel_path: null,
  cost_classification: "free" as const,
  source_origin: "user_submitted",
  summary: "Official Postgres free docs",
  notes: null,
  tags: ["postgresql"],
  status: "active" as const,
  is_archived: false,
  content_sha256: null,
  deduplicated_existing: false,
  linked_companies: [],
  linked_job_ids: [],
  linked_skill_ids: [],
  linked_certification_ids: [],
  files: [],
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

const sampleTrack = {
  id: 7,
  canonical_key: "postgresql",
  skill_id: 2,
  skill_display_name: "PostgreSQL",
  candidate_proficiency: "L1",
  skill_level_auto_promoted: false,
  title: "PostgreSQL — Shared Track",
  description: "Authored starter structure for PostgreSQL targeting L3.",
  track_scope: "core",
  target_level: "L3" as const,
  status: "in_progress" as const,
  estimated_hours: 1.5,
  is_starter_authored: true,
  reused_existing_track: true,
  notes: null,
  progress_pct: 50.0,
  completed_modules_count: 1,
  total_modules_count: 2,
  linked_jobs: [
    {
      id: 1,
      track_id: 7,
      job_id: 10,
      job_title: "Backend Intern",
      company_name: "Aurora Labs",
      application_status: "shortlisted",
      requirement_id: 5,
      relevance_classification: "mandatory" as const,
      relevance_reason: "Aggregated from gap",
      is_active_link: true,
      created_at: "2026-12-10T00:00:00Z",
    },
    {
      id: 2,
      track_id: 7,
      job_id: 11,
      job_title: "Data Engineer",
      company_name: "Vertex Data",
      application_status: "saved",
      requirement_id: 8,
      relevance_classification: "preferred" as const,
      relevance_reason: "Aggregated from gap",
      is_active_link: true,
      created_at: "2026-12-10T00:00:00Z",
    },
  ],
  modules: [
    {
      id: 101,
      track_id: 7,
      module_order: 1,
      title: "PostgreSQL: Core Foundations",
      learning_objective: "Understand schema design, keys, and query plans.",
      description: "Authored starter guidance.",
      prerequisite_module_id: null,
      prerequisite_module_title: null,
      prerequisite_note: null,
      estimated_minutes: 45,
      practice_activity: "Build a 3-table schema with indexes.",
      completion_criteria: "Schema queries run cleanly.",
      assessment_slot_label: null,
      status: "completed" as const,
      is_starter_authored: true,
      user_notes: null,
      completed_at: "2026-12-10T01:00:00Z",
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T01:00:00Z",
    },
    {
      id: 102,
      track_id: 7,
      module_order: 2,
      title: "PostgreSQL: Query Tuning",
      learning_objective: "Inspect EXPLAIN ANALYZE outputs.",
      description: "Authored starter guidance.",
      prerequisite_module_id: 101,
      prerequisite_module_title: "PostgreSQL: Core Foundations",
      prerequisite_note: "Complete module #1 first.",
      estimated_minutes: 45,
      practice_activity: "Optimize slow join query.",
      completion_criteria: "Measured plan improvement.",
      assessment_slot_label: null,
      status: "not_started" as const,
      is_starter_authored: true,
      user_notes: null,
      completed_at: null,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  resources: [
    {
      id: 40,
      track_id: 7,
      module_id: null,
      resource_id: 30,
      access_verified_free: true,
      user_reviewed: true,
      usefulness_rating: 5,
      notes: "Official docs",
      created_at: "2026-12-10T00:00:00Z",
      resource: baseResource,
    },
  ],
  audit_logs: [
    {
      id: 1,
      track_id: 7,
      action: "starter_track_created",
      actor: "user",
      details: { canonical_key: "postgresql" },
      created_at: "2026-12-10T00:00:00Z",
    },
  ],
  started_at: "2026-12-10T00:00:00Z",
  completed_at: null,
  archived_at: null,
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T01:00:00Z",
};

describe("SharedTracksSection & LearningPage P8.02", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("displays linked jobs, handles module completion notice without auto-promotion, and unlinks job preserving progress", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (url.endsWith("/learning/tracks") && method === "GET") {
        return new Response(JSON.stringify([sampleTrack]), { status: 200 });
      }
      if (url.includes("/api/v1/jobs") && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/learning/tracks/7/modules/102") && method === "PATCH") {
        return new Response(
          JSON.stringify({
            ...sampleTrack,
            completed_modules_count: 2,
            progress_pct: 100.0,
            modules: [
              sampleTrack.modules[0],
              { ...sampleTrack.modules[1], status: "completed" },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/learning/tracks/7/jobs/11") && method === "DELETE") {
        return new Response(
          JSON.stringify({
            ...sampleTrack,
            linked_jobs: [sampleTrack.linked_jobs[0]],
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <SharedTracksSection />
      </MemoryRouter>,
    );

    expect(await screen.findByText(/Linked Jobs Sharing This Curriculum \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText(/PostgreSQL Official Tutorial/i)).toBeInTheDocument();
    expect(screen.getByText(/auto-promotion disabled/i)).toBeInTheDocument();

    // Mark second module complete -> does NOT promote official skill level
    fireEvent.click(screen.getAllByRole("button", { name: /^Mark Complete$/i })[0]);
    expect(
      await screen.findByText(/Official Skills Matrix proficiency stays unchanged/i),
    ).toBeInTheDocument();

    // Unlink Data Engineer job -> preserves completed module & free resources
    const unlinkButtons = screen.getAllByRole("button", { name: /Unlink/i });
    fireEvent.click(unlinkButtons[1]);
    await waitFor(() => {
      expect(screen.getByText(/Linked Jobs Sharing This Curriculum \(1\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/PostgreSQL Official Tutorial/i)).toBeInTheDocument();
  });

  it("opens Shared Learning Tracks directly when ?tab=tracks is set on LearningPage", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (url: string) => {
        if (url.endsWith("/learning/tracks")) {
          return new Response(JSON.stringify([sampleTrack]), { status: 200 });
        }
        if (url.includes("/api/v1/jobs")) {
          return new Response(JSON.stringify([]), { status: 200 });
        }
        return new Response("{}", { status: 200 });
      }),
    );

    render(
      <MemoryRouter initialEntries={["/learning?tab=tracks"]}>
        <LearningPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Shared Learning Tracks \(One Skill Track/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Backend Intern/i)).toBeInTheDocument();
  });
});
