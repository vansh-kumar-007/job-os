import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LearningPage } from "../pages/LearningPage";

const mockAssessment = {
  id: 1,
  track_id: 7,
  skill_id: 2,
  canonical_key: "postgresql",
  skill_display_name: "PostgreSQL",
  candidate_proficiency: "L1" as const,
  title: "PostgreSQL — Readiness Assessment (L3)",
  description: "Offline deterministic check.",
  target_level: "L3" as const,
  question_source: "curated_offline" as const,
  user_reviewed: true,
  passing_score_pct: 70.0,
  question_count: 2,
  objective_question_count: 2,
  self_eval_question_count: 0,
  unreviewed_ai_count: 0,
  notes: null,
  questions: [
    {
      id: 11,
      assessment_id: 1,
      question_order: 1,
      question_type: "mcq" as const,
      subtopic: "Indexing",
      difficulty_level: "L2" as const,
      prompt: "Which command shows actual runtime rows?",
      options: [
        { key: "A", text: "SHOW PLAN" },
        { key: "B", text: "EXPLAIN ANALYZE" },
      ],
      correct_answers: ["B"],
      rubric_text: null,
      explanation: "EXPLAIN ANALYZE executes and measures actual timing.",
      question_source: "curated_offline" as const,
      user_reviewed: true,
      version_tag: 1,
      created_at: "2026-12-10T00:00:00Z",
      updated_at: "2026-12-10T00:00:00Z",
    },
  ],
  latest_attempt_score_pct: null,
  latest_attempt_passed: null,
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

const mockAttempt = {
  id: 21,
  assessment_id: 1,
  track_id: 7,
  skill_id: 2,
  canonical_key: "postgresql",
  assessment_title: "PostgreSQL — Readiness Assessment (L3)",
  target_level: "L3" as const,
  status: "completed" as const,
  objective_score_pct: 50.0,
  objective_correct_count: 1,
  objective_total_count: 2,
  self_eval_count: 0,
  self_eval_passed_count: 0,
  passed_threshold: false,
  weak_subtopics: [
    {
      subtopic: "Indexing",
      correct_count: 0,
      total_count: 1,
      accuracy_pct: 0.0,
      recommended_action: "Schedule focused revision on Indexing.",
    },
  ],
  recommended_level: "L1" as const,
  recommendation_rationale:
    "Scored 50.0% < 70%. Official Skills Matrix level remains unchanged.",
  candidate_level_at_attempt: "L1" as const,
  skill_level_auto_promoted: false,
  user_confirmed_level: null,
  user_confirmed_at: null,
  agent_run_id: 99,
  question_snapshots: [],
  grading_breakdown: [],
  started_at: "2026-12-10T00:00:00Z",
  completed_at: "2026-12-10T00:00:00Z",
};

const mockPrefs = {
  timezone_name: "Asia/Kolkata",
  daily_target_minutes: 60,
  max_daily_minutes: 120,
  weekly_target_minutes: 360,
  session_length_minutes: 45,
  preferred_days: ["mon", "tue", "wed", "thu", "fri", "sat"] as const,
  unavailable_dates: [],
  prioritize_overdue_first: true,
  updated_at: "2026-12-10T00:00:00Z",
};

const mockSession = {
  id: 501,
  track_id: 7,
  track_title: "PostgreSQL — Shared Track",
  canonical_key: "postgresql",
  linked_jobs_count: 2,
  module_id: 101,
  module_title: "PostgreSQL: Core Foundations",
  assessment_id: null,
  scheduled_date: "2026-12-11",
  session_order: 1,
  session_type: "concept" as const,
  title: "PostgreSQL: Core Foundations",
  planned_minutes: 45,
  actual_minutes: null,
  status: "planned" as const,
  is_manually_edited: false,
  priority_score: 95.0,
  selection_reason: "Module #1 priority 95.0 across 2 jobs",
  completion_notes: null,
  completed_at: null,
  created_at: "2026-12-10T00:00:00Z",
  updated_at: "2026-12-10T00:00:00Z",
};

describe("P8.03 Assessments, Study Planner & Honest Progress Tabs", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("grades quiz deterministically without auto-promotion and previews adaptive replan", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? "GET";
      if (url.endsWith("/learning/assessments") && method === "GET") {
        return new Response(JSON.stringify([mockAssessment]), { status: 200 });
      }
      if (url.endsWith("/learning/assessments/attempts") && method === "GET") {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url.endsWith("/learning/assessments/1/attempts") && method === "POST") {
        return new Response(JSON.stringify(mockAttempt), { status: 201 });
      }
      if (url.endsWith("/learning/planner/preferences") && method === "GET") {
        return new Response(JSON.stringify(mockPrefs), { status: 200 });
      }
      if (url.endsWith("/learning/planner/sessions") && method === "GET") {
        return new Response(JSON.stringify([mockSession]), { status: 200 });
      }
      if (url.endsWith("/learning/planner/replan") && method === "POST") {
        return new Response(
          JSON.stringify({
            timezone_name: "Asia/Kolkata",
            local_today: "2026-12-10",
            start_date: "2026-12-10",
            end_date: "2026-12-16",
            horizon_days: 7,
            planned_sessions_created: 1,
            preserved_completed_sessions: 1,
            preserved_manual_sessions: 1,
            missed_sessions_rescheduled: 1,
            total_scheduled_minutes: 45,
            available_budget_minutes: 360,
            total_active_backlog_minutes: 420,
            unscheduled_backlog_minutes: 375,
            budget_shortfall: true,
            shortfall_notice:
              "Insufficient study budget for all active modules: 420 min needed, 45 min scheduled.",
            preview_only: true,
            planned_changes_summary: ["Mark 1 overdue session as rescheduled."],
            sessions: [mockSession],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/learning/progress") && method === "GET") {
        return new Response(
          JSON.stringify({
            timezone_name: "Asia/Kolkata",
            local_today: "2026-12-10",
            total_tracks: 1,
            completed_tracks: 0,
            total_modules_completed: 1,
            total_modules: 4,
            total_study_sessions_completed: 1,
            total_study_minutes_completed: 45,
            total_assessment_attempts: 1,
            passed_assessment_attempts: 0,
            skills_with_unconfirmed_recommendation: 0,
            signal_separation_notice:
              "Study module completion, study time, quizzes, and L0-L5 matrix stay strictly separate.",
            skills: [],
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <MemoryRouter initialEntries={["/learning?tab=assessments"]}>
        <LearningPage />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText(/Skill Assessments & Deterministic Quiz Engine/i),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/EXPLAIN ANALYZE/i));
    fireEvent.click(screen.getByRole("button", { name: /Submit & Grade Deterministically/i }));

    expect(await screen.findByText(/Weak Subtopics Detected/i)).toBeInTheDocument();
    expect(screen.getByText(/Official Skills Matrix level remains unchanged/i)).toBeInTheDocument();

    // Switch to Study Planner tab -> Preview Adaptive Replan
    fireEvent.click(screen.getByRole("tab", { name: /Study Planner/i }));
    expect(await screen.findByText(/PostgreSQL: Core Foundations/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Preview Adaptive Replan/i }));
    expect(await screen.findByText(/Adaptive Replan Preview/i)).toBeInTheDocument();
    expect(screen.getByText(/Insufficient study budget for all active modules/i)).toBeInTheDocument();

    // Switch to Progress Summary tab -> signal separation notice shown
    fireEvent.click(screen.getByRole("tab", { name: /Progress Summary/i }));
    expect(
      await screen.findByText(/Study module completion, study time, quizzes, and L0-L5 matrix/i),
    ).toBeInTheDocument();
  });
});
