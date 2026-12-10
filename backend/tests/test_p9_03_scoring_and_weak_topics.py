"""Tests for Phase 9 P9.03 Scoring Rubrics, Post-Submit Reveal, Privacy-Gated AI & Weak Topics."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.main import create_app
from app.services.interview_evaluation_service import RUBRIC_DIMENSIONS


def _make_p903_app(
    tmp_path: Path,
    *,
    gemini_api_key: str | None = None,
    ollama_transport: httpx.BaseTransport | None = None,
    gemini_transport: httpx.BaseTransport | None = None,
):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        tectonic_cache_dir=tmp_path / "tectonic_cache",
        latex_temp_dir=tmp_path / "latex_tmp",
        jobos_env="test",
        gemini_api_key=gemini_api_key,
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    if ollama_transport is not None or gemini_transport is not None:
        # Inject transports cleanly into mounted orchestrator router after creation
        from app.services.agents.orchestrator import AgentOrchestrator

        app.state.orchestrator = AgentOrchestrator(
            app.state.db,
            app.state.vault,
            settings,
            ollama_transport=ollama_transport,
            gemini_transport=gemini_transport,
        )
    return app, TestClient(app)


def test_p9_03_rubric_weights_post_submit_guard_hr_and_strength_differentiation(
    tmp_path: Path,
) -> None:
    # 1. Verify every category rubric weights sum cleanly to exact 1.00
    for cat, dims in RUBRIC_DIMENSIONS.items():
        assert round(sum(w for _, _, w in dims), 6) == 1.0, f"{cat} rubric weights != 1.0"

    app, client = _make_p903_app(tmp_path)
    with client:
        # Start 2-question DSA session
        sess = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "dsa", "difficulty": "beginner", "question_count": 2},
        ).json()
        sid = sess["id"]
        q1_id = sess["current_question"]["id"]

        # Pre-submission reveal & evaluate MUST strictly fail (409 Conflict)
        assert (
            client.post(f"/api/v1/interviews/sessions/{sid}/questions/{q1_id}/ideal-answer").status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/interviews/sessions/{sid}/questions/{q1_id}/evaluate",
                json={"mode": "deterministic"},
            ).status_code
            == 409
        )

        # Q1: Strong comprehensive answer
        r1 = client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={
                "session_question_id": q1_id,
                "answer_text": (
                    "Brute force nested loop takes O(n^2) time and O(1) space. "
                    "Optimal solution stores seen values -> indices in a dict and queries complement (target - val) "
                    "BEFORE inserting current element, handling duplicate values like [3, 3] cleanly without sorting. "
                    "def two_sum(nums, target):\n"
                    "    seen = {}\n"
                    "    for i, x in enumerate(nums):\n"
                    "        if target - x in seen: return [seen[target - x], i]\n"
                    "        seen[x] = i\n"
                    "Time complexity O(n) average, auxiliary space O(n). Handle negative numbers and empty cases."
                ),
                "advance": True,
            },
        )
        assert r1.status_code == 200
        d1 = r1.json()
        q1_done = d1["completed_questions"][0]
        q1_eval = q1_done["evaluation"]
        assert q1_eval["evaluation_source"] == "deterministic"
        assert q1_eval["overall_score_pct"] >= 75.0
        assert q1_eval["reference_revealed"] is False
        assert q1_eval["revealed_reference"] is None

        # Unlock Ideal Answer post-submission + mark feedback useful
        rev = client.post(f"/api/v1/interviews/sessions/{sid}/questions/{q1_id}/ideal-answer")
        assert rev.status_code == 200
        rev_data = rev.json()
        assert rev_data["reference_code"] is not None
        assert len(rev_data["key_concepts"]) >= 3

        fb = client.patch(
            f"/api/v1/interviews/sessions/{sid}/questions/{q1_id}/ideal-answer/feedback",
            json={"useful": True},
        )
        assert fb.status_code == 200
        assert fb.json()["reference_useful"] is True

        # Q2: Weak minimal answer -> clearly scores much lower & flags missing complexity/concepts
        q2_id = d1["current_question"]["id"]
        r2 = client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={"session_question_id": q2_id, "answer_text": "Use a stack maybe."},
        )
        assert r2.status_code == 200
        q2_eval = r2.json()["completed_questions"][1]["evaluation"]
        assert q2_eval["overall_score_pct"] < q1_eval["overall_score_pct"]
        assert len(q2_eval["missing_concepts"]) >= 2

        # HR mode ideal answer safeguard: never fabricates metrics or stories
        hr = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "hr_behavioral", "difficulty": "beginner", "question_count": 1},
        ).json()
        hr_q_id = hr["current_question"]["id"]
        client.post(
            f"/api/v1/interviews/sessions/{hr['id']}/answer",
            json={
                "session_question_id": hr_q_id,
                "answer_text": "We had a bug in production and we fixed it together fast.",
            },
        )
        hr_sess = client.get(f"/api/v1/interviews/sessions/{hr['id']}").json()
        assert any("personal" in imp.lower() or "i did" in imp.lower() or "i" in m.lower() for imp in hr_sess["completed_questions"][0]["evaluation"]["improvements"] for m in [imp])
        hr_ideal = client.post(
            f"/api/v1/interviews/sessions/{hr['id']}/questions/{hr_q_id}/ideal-answer"
        ).json()
        assert "never fabricate" in hr_ideal["truthfulness_note"].lower()


def test_p9_03_ollama_local_and_privacy_gated_cloud_gemini_and_self_review(
    tmp_path: Path,
) -> None:
    def _mock_ollama(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
        if request.url.path == "/api/chat":
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "summary": "Good Python semantics intuition.",
                                "dimension_scores": [
                                    {"dimension_key": "language_semantics", "score_0_to_5": 4.0, "rationale": "Explained def-time binding."},
                                    {"dimension_key": "correctness_code", "score_0_to_5": 4.0, "rationale": "Used None sentinel."},
                                    {"dimension_key": "memory_performance", "score_0_to_5": 3.5, "rationale": "Clean reference explanation."},
                                    {"dimension_key": "edge_cases_errors", "score_0_to_5": 4.0, "rationale": "Avoided `or []` bug."},
                                    {"dimension_key": "clarity", "score_0_to_5": 4.0, "rationale": "Concise."},
                                ],
                                "strengths": ["Clear None sentinel"],
                                "missing_concepts": ["__defaults__ attribute inspection"],
                                "misconceptions": [],
                                "improvements": ["Mention `__defaults__` directly."],
                                "better_structure_hint": "Rule -> Example -> Bug fix",
                                "follow_up_questions": ["How about frozen dataclass fields?"],
                            }
                        ),
                    }
                },
            )
        return httpx.Response(404)

    def _mock_gemini(request: httpx.Request) -> httpx.Response:
        if ":generateContent" in request.url.path:
            payload_text = request.content.decode("utf-8")
            # Confirm real email / phone was stripped before transmission!
            assert "secret.vansh@example.com" not in payload_text
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "summary": "Consented Gemini evaluation.",
                                                "dimension_scores": [
                                                    {"dimension_key": "language_semantics", "score_0_to_5": 4.5, "rationale": "Accurate."},
                                                ],
                                                "strengths": ["Spot-on explanation"],
                                                "missing_concepts": [],
                                                "misconceptions": [],
                                                "improvements": ["Add unit test note."],
                                                "better_structure_hint": None,
                                                "follow_up_questions": [],
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    app, client = _make_p903_app(
        tmp_path,
        gemini_api_key="AIzaSyFakeTestKey123456789012345",
        ollama_transport=httpx.MockTransport(_mock_ollama),
        gemini_transport=httpx.MockTransport(_mock_gemini),
    )
    with client:
        # Configure AI provider preferences via P6.01 preferences API (opt-in free cloud Gemini + local Ollama)
        pref_res = client.patch(
            "/api/v1/agents/providers/preferences",
            json={
                "allow_cloud_gemini": True,
                "preferred_ollama_model": "qwen2.5:3b",
                "prefer_local_inference": True,
            },
        )
        assert pref_res.status_code == 200
        sess = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "python", "difficulty": "beginner", "question_count": 1},
        ).json()
        sid = sess["id"]
        sq_id = sess["current_question"]["id"]
        client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={
                "session_question_id": sq_id,
                "answer_text": (
                    "Defaults bind once at def time. Use `if bucket is None: bucket = []`. "
                    "Contact secret.vansh@example.com for questions."
                ),
            },
        )

        # 1. Local Ollama Evaluation via AgentOrchestrator
        ol_res = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{sq_id}/evaluate",
            json={"mode": "ollama"},
        )
        assert ol_res.status_code == 200
        ol_body = ol_res.json()
        assert ol_body["status"] == "evaluated"
        assert ol_body["evaluation"]["evaluation_source"] == "local_llm"
        assert ol_body["evaluation"]["agent_run_id"] is not None
        assert ol_body["evaluation"]["overall_score_pct"] == 78.0  # deterministic sum of weights!

        # 2. Gemini requires Privacy Gate consent & redacts email cleanly!
        gem_pause = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{sq_id}/evaluate",
            json={"mode": "gemini_free"},
        )
        assert gem_pause.status_code == 200
        gp_body = gem_pause.json()
        assert gp_body["status"] == "awaiting_approval"
        pa = gp_body["pending_cloud_approval"]
        assert pa["approval_token"]
        assert "secret.vansh@example.com" not in json.dumps(pa["sanitized_payload"])

        gem_ok = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{sq_id}/evaluate/approve/{pa['run_id']}",
            json={
                "approval_token": pa["approval_token"],
                "confirm_external_data_warning": True,
            },
        )
        assert gem_ok.status_code == 200
        assert gem_ok.json()["status"] == "evaluated"
        assert gem_ok.json()["evaluation"]["evaluation_source"] == "cloud_llm_with_consent"

        # 3. Candidate Self-Review mode
        sr_res = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{sq_id}/self-review",
            json={
                "dimension_scores": {"language_semantics": 3.0, "correctness_code": 3.0},
                "strengths": ["Got the None fix"],
                "improvements": ["Practice __defaults__ details"],
                "notes": "Self checked",
            },
        )
        assert sr_res.status_code == 200
        assert sr_res.json()["evaluation_source"] == "self_review"

        # 4. Unreachable Ollama NEVER auto-routes to Gemini Cloud even when allow_cloud_gemini=True
        gemini_calls: list[str] = []

        def _fail_ollama(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(503)

        def _spy_gemini(req: httpx.Request) -> httpx.Response:
            gemini_calls.append(str(req.url))
            return httpx.Response(500)

        from app.services.agents.orchestrator import AgentOrchestrator

        app.state.orchestrator = AgentOrchestrator(
            app.state.db,
            app.state.vault,
            app.state.settings,
            ollama_transport=httpx.MockTransport(_fail_ollama),
            gemini_transport=httpx.MockTransport(_spy_gemini),
        )
        down_res = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{sq_id}/evaluate",
            json={"mode": "ollama"},
        )
        assert down_res.status_code == 200
        assert down_res.json()["status"] == "provider_unavailable"
        assert gemini_calls == []


def test_p9_03_weak_topic_multi_sample_threshold_and_phase8_e2e_workflow(
    tmp_path: Path,
) -> None:
    """Complete Phase 9 E2E workflow: weak SQL across 2 sessions -> insufficient_samples guard -> Shared Learning Track reuse without L0-L5 auto-promotion."""
    app, client = _make_p903_app(tmp_path)
    with client:
        # 1. Seed SQL skill at L2 + verified job
        sql_skill = client.post(
            "/api/v1/skills",
            json={"display_name": "SQL", "category": "Databases", "proficiency_level": "L2"},
        ).json()
        job = client.post(
            "/api/v1/jobs",
            json={
                "title": "Data Backend Engineer",
                "company_name": "Aurora Metrics",
                "jd_raw_text": "Must know SQL joins, NULL handling, window functions, and Python.",
            },
        ).json()

        # 2. Session 1: Single poor SQL answer -> MUST classify as 'insufficient_samples', NEVER 'weak'!
        s1 = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "sql", "difficulty": "intermediate", "question_count": 1, "job_id": job["id"]},
        ).json()
        client.post(
            f"/api/v1/interviews/sessions/{s1['id']}/answer",
            json={"answer_text": "Use SELECT and WHERE maybe."},
        )
        wt1 = client.get("/api/v1/interviews/weak-topics?category=sql").json()
        assert len(wt1) == 1
        assert wt1[0]["classification"] == "insufficient_samples"
        assert wt1[0]["attempts_count"] == 1

        # 3. Session 2: Second poor SQL answer -> NOW has 2 samples across 2 sessions -> classifies as 'weak'!
        s2 = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "sql", "difficulty": "beginner", "question_count": 1, "job_id": job["id"]},
        ).json()
        client.post(
            f"/api/v1/interviews/sessions/{s2['id']}/answer",
            json={"answer_text": "Just join tables normally."},
        )
        wt2 = client.get("/api/v1/interviews/weak-topics?category=sql").json()
        assert len(wt2) == 1
        sql_wt = wt2[0]
        assert sql_wt["topic_key"] == "sql"
        assert sql_wt["classification"] == "weak"
        assert sql_wt["attempts_count"] == 2
        assert sql_wt["distinct_sessions_count"] == 2
        assert sql_wt["current_skill_level"] == "L2"
        assert len(sql_wt["recurring_missing_concepts"]) >= 1
        assert sql_wt["source_breakdown"][0]["source"] == "deterministic"

        # Source filtering hides deterministic when asking for local_llm only
        assert client.get("/api/v1/interviews/weak-topics?source=local_llm").json() == []

        # 4. Link Weak Topic to Phase 8 Shared Learning Track cleanly (twice -> zero duplicate track, zero auto-promotion!)
        link1 = client.post(
            f"/api/v1/interviews/weak-topics/{sql_wt['topic_key']}/add-to-learning-track",
            json={"job_id": job["id"], "create_assessment": True},
        )
        assert link1.status_code == 200
        l1_body = link1.json()
        assert l1_body["reused_existing_track"] is False
        assert l1_body["skill_level_auto_promoted"] is False
        assert l1_body["assessment_id"] is not None

        link2 = client.post(
            f"/api/v1/interviews/weak-topics/{sql_wt['topic_key']}/add-to-learning-track",
            json={"job_id": job["id"]},
        )
        assert link2.status_code == 200
        assert link2.json()["track_id"] == l1_body["track_id"]
        assert link2.json()["reused_existing_track"] is True

        # Skills Matrix L2 stays strictly untouched
        sql_after = client.get(f"/api/v1/skills/{sql_skill['id']}").json()
        assert sql_after["proficiency_level"] == "L2"

        # 5. Dismiss topic hides from default list unless include_dismissed=true
        dis = client.patch(
            f"/api/v1/interviews/weak-topics/{sql_wt['topic_key']}/status",
            json={"user_status": "dismissed", "notes": "Reviewed later."},
        )
        assert dis.status_code == 200
        assert client.get("/api/v1/interviews/weak-topics").json() == []
        assert len(client.get("/api/v1/interviews/weak-topics?include_dismissed=true").json()) == 1
