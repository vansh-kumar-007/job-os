import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WeakTopicsPanel } from "./WeakTopicsPanel";

const sampleTopics = [
  {
    topic_key: "sql",
    category: "sql",
    display_topic: "SQL",
    canonical_skill_key: "sql",
    classification: "weak",
    user_status: "active",
    attempts_count: 2,
    distinct_sessions_count: 2,
    min_attempts_required: 2,
    recency_weighted_avg_pct: 38.5,
    unweighted_avg_pct: 40.0,
    latest_score_pct: 36.0,
    trend_direction: "declining",
    last_practiced_at: "2026-12-10T10:00:00Z",
    recurring_missing_concepts: ["Place predicate inside LEFT JOIN ON", "Use COUNT(col) not COUNT(*)"],
    common_dimension_weakness: "NULL, Ties & Fan-Out Edge Handling (1.50/5 avg)",
    source_breakdown: [{ source: "deterministic", attempts_count: 2, avg_score_pct: 40.0 }],
    has_mixed_sources: false,
    linked_skill_id: 3,
    current_skill_level: "L2",
    skill_gap_classification: "insufficient_proficiency",
    linked_track_id: null,
    linked_track_title: null,
    latest_assessment_id: null,
    latest_assessment_score_pct: null,
    notes: null,
    recommended_action: "Prioritize targeted practice on 'SQL' and link into Shared Learning Tracks.",
  },
  {
    topic_key: "data_structures_algorithms",
    category: "dsa",
    display_topic: "Data Structures & Algorithms",
    canonical_skill_key: "data_structures_algorithms",
    classification: "insufficient_samples",
    user_status: "active",
    attempts_count: 1,
    distinct_sessions_count: 1,
    min_attempts_required: 2,
    recency_weighted_avg_pct: 45.0,
    unweighted_avg_pct: 45.0,
    latest_score_pct: 45.0,
    trend_direction: "insufficient_data",
    last_practiced_at: "2026-12-10T09:00:00Z",
    recurring_missing_concepts: ["Explicit Big-O time/space bounds"],
    common_dimension_weakness: "Time & Space Complexity Analysis (1.80/5 avg)",
    source_breakdown: [{ source: "deterministic", attempts_count: 1, avg_score_pct: 45.0 }],
    has_mixed_sources: false,
    linked_skill_id: null,
    current_skill_level: null,
    skill_gap_classification: null,
    linked_track_id: null,
    linked_track_title: null,
    latest_assessment_id: null,
    latest_assessment_score_pct: null,
    notes: null,
    recommended_action: "Complete at least 1 more mock answer(s) before diagnosing as a weak topic.",
  },
];

describe("WeakTopicsPanel (P9.03)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renders weak vs insufficient_samples thresholds and integrates weak topic into Shared Learning Track", async () => {
    const jsonResp = (payload: unknown, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: new Headers({ "content-type": "application/json" }),
        text: async () => JSON.stringify(payload),
        json: async () => payload,
      });

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.includes("/api/v1/interviews/weak-topics/sql/add-to-learning-track")) {
        return jsonResp({
          topic_key: "sql",
          track_id: 9,
          track_title: "SQL — Shared Track",
          reused_existing_track: true,
          linked_job_ids: [1],
          assessment_id: 14,
          skill_level_auto_promoted: false,
          message: "Linked weak topic 'SQL' to existing shared track #9 (Skills Matrix level unchanged).",
        });
      }
      if (url.includes("/api/v1/interviews/weak-topics") && (!init?.method || init.method === "GET")) {
        return jsonResp(sampleTopics);
      }
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter>
        <WeakTopicsPanel />
      </MemoryRouter>,
    );

    await screen.findByText("SQL");
    expect(screen.getByText(/Needs ≥ 2 attempts/i)).toBeInTheDocument();
    expect(screen.getByText(/Skill Matrix: L2/i)).toBeInTheDocument();
    expect(screen.getByText(/Deterministic: 2x \(avg 40%\)/i)).toBeInTheDocument();

    const addButtons = screen.getAllByRole("button", { name: /Add to Shared Learning Track/i });
    fireEvent.click(addButtons[0]);

    await waitFor(() =>
      expect(
        screen.getByText(/Linked weak topic 'SQL' to existing shared track #9/i),
      ).toBeInTheDocument(),
    );
  });
});
