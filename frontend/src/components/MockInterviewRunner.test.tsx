import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MockInterviewRunner } from "./MockInterviewRunner";

const q1Session = {
  id: 11,
  mode: "mixed_technical",
  difficulty: "intermediate",
  style: "professional",
  status: "in_progress",
  requested_question_count: 2,
  actual_question_count: 2,
  answered_count: 0,
  skipped_count: 0,
  current_question_order: 1,
  job_id: null,
  job_title: null,
  company_name: null,
  repository_id: null,
  repository_name: null,
  deep_dive_id: null,
  focus_topics: [],
  mixed_categories: ["dsa", "sql"],
  started_at: "2026-12-10T10:00:00Z",
  paused_at: null,
  completed_at: null,
  abandoned_at: null,
  updated_at: "2026-12-10T10:00:00Z",
  selection_summary: {},
  notes: null,
  current_question: {
    id: 101,
    session_id: 11,
    question_order: 1,
    category: "dsa",
    topic: "Sliding Window & Strings",
    canonical_skill_key: "data_structures_algorithms",
    difficulty: "intermediate",
    question_type: "coding",
    expected_answer_format: "code_dsa",
    question_text: "Find longest unique contiguous substring using O(n) sliding window.",
    constraints_text: "Keep left pointer monotonic.",
    selection_reason: "exact intermediate difficulty",
    style_cue: "Respond clearly and concisely.",
    state: "active",
    presented_at: "2026-12-10T10:00:00Z",
    answered_at: null,
    skipped_at: null,
    answer: null,
  },
  completed_questions: [],
  audit_logs: [],
};

const q2Session = {
  ...q1Session,
  answered_count: 1,
  current_question_order: 2,
  current_question: {
    id: 102,
    session_id: 11,
    question_order: 2,
    category: "sql",
    topic: "NULL Semantics & Subqueries",
    canonical_skill_key: "sql",
    difficulty: "intermediate",
    question_type: "query_reasoning",
    expected_answer_format: "code_sql",
    question_text: "Explain NOT IN trap when subquery contains NULL.",
    constraints_text: "Compare NOT EXISTS.",
    selection_reason: "exact intermediate difficulty",
    style_cue: "Respond clearly and concisely.",
    state: "active",
    presented_at: "2026-12-10T10:02:00Z",
    answered_at: null,
    skipped_at: null,
    answer: null,
  },
  completed_questions: [
    {
      ...q1Session.current_question,
      state: "answered",
      answered_at: "2026-12-10T10:02:00Z",
      answer: {
        id: 501,
        session_id: 11,
        session_question_id: 101,
        original_answer_text: "Track last_seen index and advance left with max(left, prev + 1).",
        current_answer_text: "Track last_seen index and advance left with max(left, prev + 1).",
        answer_format: "code_dsa",
        user_notes: null,
        revision_count: 0,
        revisions: [],
        submitted_at: "2026-12-10T10:02:00Z",
        updated_at: "2026-12-10T10:02:00Z",
      },
      evaluation: {
        id: 801,
        session_id: 11,
        session_question_id: 101,
        answer_id: 501,
        rubric_version: "rubric_v1.0",
        category: "dsa",
        evaluation_source: "deterministic",
        is_estimate_disclaimer: "Rule-based deterministic rubric score.",
        model_name: null,
        agent_run_id: null,
        overall_score_pct: 82.0,
        weighted_score_0_to_5: 4.1,
        dimension_scores: [
          {
            dimension_key: "complexity_analysis",
            label: "Time & Space Complexity Analysis",
            weight: 0.25,
            score_0_to_5: 4.0,
            weighted_points: 1.0,
            rationale: "Explicit Big-O bounds detected.",
          },
        ],
        strengths: ["Monotonic left pointer update covered."],
        missing_concepts: [],
        misconceptions: [],
        improvements: ["Trace empty string case."],
        better_structure_hint: "Intuition -> Code -> Complexity",
        follow_up_questions: ["How about Unicode vs ASCII bounds?"],
        reference_revealed: false,
        reference_revealed_at: null,
        reference_useful: null,
        evaluator_confidence: "medium",
        limitation_note: "Offline heuristic evaluation.",
        evaluated_revision_number: 1,
        revealed_reference: null,
        created_at: "2026-12-10T10:02:00Z",
        updated_at: "2026-12-10T10:02:00Z",
      },
    },
  ],
};

const q2WithReveal = {
  ...q2Session,
  completed_questions: [
    {
      ...q2Session.completed_questions[0],
      evaluation: {
        ...q2Session.completed_questions[0].evaluation,
        reference_revealed: true,
        revealed_reference: {
          session_id: 11,
          session_question_id: 101,
          question_order: 1,
          category: "dsa",
          topic: "Sliding Window & Strings",
          summary: "Maintain unique window with `left = max(left, last_seen[ch] + 1)`.",
          structure: ["1. Define invariant.", "2. Advance left monotonically."],
          reference_code: "def longest_unique(s): ...",
          edge_cases: ["'abba'"],
          key_concepts: ["monotonic left pointer"],
          common_mistakes: ["moving left backward"],
          evidence_refs: [],
          truthfulness_note: "Curated engineering reference guide.",
          revealed_at: "2026-12-10T10:03:00Z",
          reference_useful: null,
        },
      },
    },
  ],
};

describe("MockInterviewRunner (P9.02 strict 1-question UI)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("configures session, reveals strictly one question at a time, and advances on answer submission", async () => {
    const jsonResp = (payload: unknown, status = 200) =>
      Promise.resolve({
        ok: status >= 200 && status < 300,
        status,
        headers: new Headers({ "content-type": "application/json" }),
        text: async () => JSON.stringify(payload),
        json: async () => payload,
      });

    const fetchMock = vi.fn((url: string, init?: RequestInit) => {
      if (url.endsWith("/api/v1/interviews/sessions") && (!init?.method || init.method === "GET")) {
        return jsonResp([]);
      }
      if (url.endsWith("/api/v1/interviews/sessions/start")) {
        return jsonResp(q1Session, 201);
      }
      if (url.endsWith("/api/v1/interviews/sessions/11/answer")) {
        return jsonResp(q2Session);
      }
      if (url.endsWith("/api/v1/interviews/sessions/11/questions/101/ideal-answer")) {
        return jsonResp(q2WithReveal.completed_questions[0].evaluation.revealed_reference);
      }
      if (url.endsWith("/api/v1/interviews/sessions/11") && (!init?.method || init.method === "GET")) {
        return jsonResp(q2WithReveal);
      }
      if (url.endsWith("/api/v1/interviews/sessions/11/pause")) {
        return jsonResp({ ...q2Session, status: "paused" });
      }
      return jsonResp({}, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    let currentView: "setup" | "active" | "history" = "setup";
    const { rerender } = render(
      <MockInterviewRunner
        view={currentView}
        onChangeView={(next) => {
          currentView = next;
        }}
        jobs={[]}
        projects={[]}
      />,
    );

    await screen.findByText(/Configure 1-Question-at-a-Time Mock Interview/i);
    fireEvent.click(screen.getByRole("button", { name: /Start Mock Interview/i }));

    await waitFor(() => expect(currentView).toBe("active"));
    rerender(
      <MockInterviewRunner
        view={currentView}
        onChangeView={(next) => {
          currentView = next;
        }}
        jobs={[]}
        projects={[]}
      />,
    );

    // Strictly Question 1 rendered; Question 2 is NOT in DOM!
    expect(
      screen.getByText(/Find longest unique contiguous substring using O\(n\) sliding window\./i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Explain NOT IN trap/i)).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Your Interview Answer"), {
      target: { value: "Track last_seen index and advance left with max(left, prev + 1)." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Submit Answer & Continue/i }));

    await waitFor(() =>
      expect(screen.getByText(/Explain NOT IN trap when subquery contains NULL\./i)).toBeInTheDocument(),
    );
    expect(screen.getByText(/Submitted Responses, Rubrics & Ideal Answers \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Score: 82% \(4\.1\/5\)/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Revise Answer/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reveal Ideal Answer & Breakdown/i }));
    await waitFor(() =>
      expect(
        screen.getByText(/Ideal Reference Walkthrough \(Unlocked Post-Submission\)/i),
      ).toBeInTheDocument(),
    );
  });
});
