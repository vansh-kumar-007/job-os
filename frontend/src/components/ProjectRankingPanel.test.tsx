import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ProjectRankingPanel } from "./ProjectRankingPanel";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("ProjectRankingPanel", () => {
  it("shows unranked guidance initially and ranks analyzed projects with factor breakdown and skill gaps", async () => {
    let ranked = false;

    const unavailablePayload = {
      run_id: null,
      job_id: 1,
      job_title: "Backend AI Engineer",
      company_name: "Vertex Works",
      formula_version: "proj_rank_v1.0",
      ranking_status: "no_strong_match",
      status_message: "2 analyzed repository snapshot(s) ready — click Rank Projects to compute fit against this role.",
      analyzed_repos_considered: 2,
      top_recommended_count: 0,
      evaluated_at: null,
      rankings: [],
      portfolio_skill_gaps: [],
      tailoring_brief: {},
    };

    const rankedPayload = {
      run_id: 7,
      job_id: 1,
      job_title: "Backend AI Engineer",
      company_name: "Vertex Works",
      formula_version: "proj_rank_v1.0",
      ranking_status: "ranked",
      status_message: "Ranked 2 analyzed project(s); 1 recommended for resume tailoring.",
      analyzed_repos_considered: 2,
      top_recommended_count: 1,
      evaluated_at: "2026-12-02T12:00:00Z",
      rankings: [
        {
          id: 101,
          repository_id: 5,
          snapshot_id: 10,
          full_name: "vansh-kumar-007/job-intelligence",
          repo_name: "job-intelligence",
          html_url: "https://github.com/vansh-kumar-007/job-intelligence",
          category: "backend",
          primary_architecture: "Backend API Service",
          rank_position: 1,
          relevance_score: 84.5,
          tier: "strong_match",
          recommended_for_resume: true,
          matched_requirements: ["Python", "FastAPI"],
          partial_matches: [],
          missing_requirements: ["Kubernetes"],
          verified_talking_points: ["HTTP route handler @get on function 'health' (app/main.py:8)"],
          caution_notes: ["Automated test presence is verified statically; test suite was NOT executed."],
          explanation_summary: "Score 84.5/100 (strong match): 2 matched skill(s), architecture 'Backend API Service'.",
          factors: [
            {
              factor_key: "required_skill_match",
              factor_label: "Required Job Skill Match",
              max_weight: 40,
              earned_points: 40,
              evidence_items: ["Python: Python (180 LOC)", "FastAPI: fastapi imported in code"],
              missing_items: [],
              explanation: "Matched 2 verified out of 2 mandatory requirements.",
            },
          ],
        },
      ],
      portfolio_skill_gaps: [
        {
          canonical_name: "kubernetes",
          display_label: "Kubernetes",
          classification: "preferred",
        },
      ],
      tailoring_brief: { ready_for_phase7_tailoring: true },
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = init?.method ?? "GET";
      if (url === "/api/v1/jobs/1/projects/ranking" && method === "GET") {
        return new Response(JSON.stringify(ranked ? rankedPayload : unavailablePayload), {
          status: 200,
        });
      }
      if (url === "/api/v1/jobs/1/projects/rank" && method === "POST") {
        ranked = true;
        return new Response(JSON.stringify(rankedPayload), { status: 200 });
      }
      return new Response(JSON.stringify({ error: { message: "Unhandled" } }), { status: 404 });
    });

    render(<ProjectRankingPanel jobId={1} />);
    await screen.findByRole("button", { name: /Rank Analyzed Projects/i });

    fireEvent.click(screen.getByRole("button", { name: /Rank Analyzed Projects/i }));

    await screen.findByText(/vansh-kumar-007\/job-intelligence/i);
    expect(screen.getByText("Recommended for Resume")).toBeTruthy();
    expect(screen.getByText(/84\.5\/100 · Strong Match/i)).toBeTruthy();
    expect(screen.getByText(/40 \/ 40/i)).toBeTruthy();
    expect(screen.getByText(/Verified Talking Points/i)).toBeTruthy();
    expect(screen.getByText(/Portfolio Skill Gaps for This Role/i)).toBeTruthy();
    await waitFor(() => expect(screen.getByText(/Kubernetes \(preferred\)/i)).toBeTruthy());
  });
});
