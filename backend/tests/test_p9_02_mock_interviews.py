"""Tests for Phase 9 P9.02 Interactive 1-Question-at-a-Time Mock Interviewer."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app


def _make_p902_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        tectonic_cache_dir=tmp_path / "tectonic_cache",
        latex_temp_dir=tmp_path / "latex_tmp",
        jobos_env="test",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def test_p9_02_standalone_modes_strict_one_question_progression_and_no_leak(
    tmp_path: Path,
) -> None:
    app, client = _make_p902_app(tmp_path)
    with client:
        # 1. Question bank seeds cleanly and NEVER exposes reference answers before submission
        qbank_res = client.get("/api/v1/interviews/questions")
        assert qbank_res.status_code == 200
        qbank = qbank_res.json()
        assert len(qbank) >= 40
        raw_bank_str = json.dumps(qbank)
        assert "ideal_answer" not in raw_bank_str
        assert "reference_code" not in raw_bank_str

        # 2. All 7 non-project modes work with zero GitHub repos / zero P9.01 deep-dives
        for mode_name in (
            "technical_fundamentals",
            "dsa",
            "python",
            "sql",
            "ml",
            "hr_behavioral",
            "mixed_technical",
        ):
            r = client.post(
                "/api/v1/interviews/sessions/start",
                json={"mode": mode_name, "difficulty": "intermediate", "question_count": 3},
            )
            assert r.status_code == 201, f"{mode_name}: {r.text}"
            body = r.json()
            assert body["status"] == "in_progress"
            assert body["actual_question_count"] == 3
            assert body["current_question"] is not None
            assert body["current_question"]["question_order"] == 1
            assert body["completed_questions"] == []
            # Ensure NO upcoming questions or ideal answers leaked anywhere in payload
            payload_text = json.dumps(body)
            assert "ideal_answer" not in payload_text
            assert "pending" not in payload_text

        # Check mixed_technical has balanced distinct categories on a 5-question session
        mixed_res = client.post(
            "/api/v1/interviews/sessions/start",
            json={
                "mode": "mixed_technical",
                "difficulty": "intermediate",
                "question_count": 5,
                "style": "challenging",
            },
        )
        assert mixed_res.status_code == 201
        session = mixed_res.json()
        sid = session["id"]

        # Read DB only inside test assertion to prove Q2..Q5 exist in DB as pending while hidden from API
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, question_order, category, state FROM mock_interview_session_questions WHERE session_id = ? ORDER BY question_order;",
                (sid,),
            ).fetchall()
            assert len(rows) == 5
            assert [r["state"] for r in rows] == ["active", "pending", "pending", "pending", "pending"]
            q1_id = int(rows[0]["id"])
            q2_id = int(rows[1]["id"])
            cats = [r["category"] for r in rows]
            assert len(set(cats)) == 5  # balanced 1 per category

        # Submitting against future Q2 before Q1 is blocked!
        bad_order = client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={"session_question_id": q2_id, "answer_text": "Skipping ahead"},
        )
        assert bad_order.status_code == 409

        # Blank answer is blocked!
        blank_res = client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={"session_question_id": q1_id, "answer_text": "   \n  "},
        )
        assert blank_res.status_code == 400

        # Calling /next while Q1 is still active (unanswered) is blocked!
        premature_next = client.post(f"/api/v1/interviews/sessions/{sid}/next")
        assert premature_next.status_code == 409

        # Step Q1 with advance=False -> Q1 becomes answered, Q2 remains HIDDEN until /next!
        ans1 = client.post(
            f"/api/v1/interviews/sessions/{sid}/answer",
            json={
                "session_question_id": q1_id,
                "answer_text": "Use sliding window or hash map in O(n) time.",
                "advance": False,
            },
        )
        assert ans1.status_code == 200
        d1 = ans1.json()
        assert d1["current_question"] is None  # Q2 still NOT exposed!
        assert len(d1["completed_questions"]) == 1
        assert d1["completed_questions"][0]["answer"]["original_answer_text"] == (
            "Use sliding window or hash map in O(n) time."
        )

        # Now explicit /next activates strictly Q2 only
        nxt = client.post(f"/api/v1/interviews/sessions/{sid}/next")
        assert nxt.status_code == 200
        d2 = nxt.json()
        assert d2["current_question"]["question_order"] == 2
        assert len(d2["completed_questions"]) == 1

        # Revise Q1 audibly and verify original_answer_text stays untouched + DB trigger guards it!
        rev = client.post(
            f"/api/v1/interviews/sessions/{sid}/questions/{q1_id}/revise",
            json={
                "answer_text": "Revised: O(n) time, O(n) space hash map with monotonic invariant.",
                "revision_reason": "Clarified space complexity",
            },
        )
        assert rev.status_code == 200
        q1_after = rev.json()["completed_questions"][0]["answer"]
        assert q1_after["original_answer_text"] == "Use sliding window or hash map in O(n) time."
        assert q1_after["current_answer_text"] == (
            "Revised: O(n) time, O(n) space hash map with monotonic invariant."
        )
        assert q1_after["revision_count"] == 1
        assert len(q1_after["revisions"]) == 2

        with sqlite3.connect(app.state.db.db_path) as conn:
            with pytest.raises(sqlite3.DatabaseError, match="immutable"):
                conn.execute(
                    "UPDATE mock_interview_answers SET original_answer_text = 'tampered' WHERE session_question_id = ?;",
                    (q1_id,),
                )


def test_p9_02_pause_resume_skip_early_complete_and_bank_snapshot_immutability(
    tmp_path: Path,
) -> None:
    app, client = _make_p902_app(tmp_path)
    with client:
        # Custom bank item + start session + update bank item later -> session snapshot stays frozen!
        q_create = client.post(
            "/api/v1/interviews/questions",
            json={
                "category": "python",
                "topic": "Custom Generators",
                "difficulty": "intermediate",
                "expected_answer_format": "code_python",
                "question_text": "Explain how `yield from` delegates sub-generators in Python 3.",
                "key_concepts": ["delegates next/send/throw directly"],
            },
        )
        assert q_create.status_code == 201
        custom_q = q_create.json()

        start_res = client.post(
            "/api/v1/interviews/sessions/start",
            json={
                "mode": "python",
                "difficulty": "intermediate",
                "question_count": 3,
                "focus_topics": ["Custom Generators"],
            },
        )
        assert start_res.status_code == 201
        sess = start_res.json()
        sid = sess["id"]
        assert "yield from" in sess["current_question"]["question_text"]

        # Update bank question text after session started -> version bumps to 2, active snapshot unchanged!
        upd = client.patch(
            f"/api/v1/interviews/questions/{custom_q['id']}",
            json={"question_text": "Completely rewritten version 2 prompt text."},
        )
        assert upd.status_code == 200
        assert upd.json()["version_number"] == 2
        assert "yield from" in client.get(f"/api/v1/interviews/sessions/{sid}").json()["current_question"]["question_text"]

        # Pause blocks submission until resumed
        assert client.post(f"/api/v1/interviews/sessions/{sid}/pause").json()["status"] == "paused"
        assert (
            client.post(
                f"/api/v1/interviews/sessions/{sid}/answer",
                json={"answer_text": "Should fail while paused"},
            ).status_code
            == 409
        )
        assert client.post(f"/api/v1/interviews/sessions/{sid}/resume").json()["status"] == "in_progress"

        # Skip Q1 -> presents Q2 cleanly
        skipped = client.post(f"/api/v1/interviews/sessions/{sid}/skip")
        assert skipped.status_code == 200
        assert skipped.json()["current_question"]["question_order"] == 2
        assert skipped.json()["skipped_count"] == 1

        # Complete early while Q2 was active -> presented questions (1, 2) recorded, unpresented Q3 MUST NOT appear!
        finished = client.post(f"/api/v1/interviews/sessions/{sid}/complete")
        assert finished.status_code == 200
        fin_body = finished.json()
        assert fin_body["status"] == "completed"
        assert fin_body["current_question"] is None
        orders = [q["question_order"] for q in fin_body["completed_questions"]]
        assert orders == [1, 2]
        assert 3 not in orders

        # Session history lists our completed attempt cleanly
        hist = client.get("/api/v1/interviews/sessions?status=completed").json()
        assert len(hist) == 1 and hist[0]["id"] == sid


def test_p9_02_project_mode_reuses_p9_01_deep_dive_and_job_priority(tmp_path: Path) -> None:
    app, client = _make_p902_app(tmp_path)
    with client:
        # Project deep-dive mode without any repo explains clearly without crashing
        no_proj = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "project_deep_dive", "difficulty": "intermediate", "question_count": 3},
        )
        assert no_proj.status_code == 400
        assert "Project Deep-Dive" in no_proj.json()["error"]["message"]

        # Create repo + deep-dive (P9.01) + approve + run project_deep_dive interview
        job_created = client.post(
            "/api/v1/jobs",
            json={
                "title": "Applied AI Engineer",
                "company_name": "Vector Systems",
                "jd_raw_text": "Need RAG pipelines, SQL window functions, and Python evaluation.",
            },
        ).json()
        job_id = int(job_created["id"])

        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO github_accounts (username, profile_url, connection_status, auth_mode, created_at, updated_at)
                VALUES ('vansh-kumar-007', 'https://github.com/vansh-kumar-007', 'connected', 'public', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            acc_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            conn.execute(
                """
                INSERT INTO github_repositories (
                    account_id, github_repo_id, owner, name, full_name, html_url, clone_url,
                    description, default_branch, primary_language, languages_json, topics_json,
                    last_discovered_at, created_at, updated_at
                ) VALUES (?, 888, 'vansh-kumar-007', 'rag-service', 'vansh-kumar-007/rag-service',
                    'https://github.com/vansh-kumar-007/rag-service',
                    'https://github.com/vansh-kumar-007/rag-service.git',
                    'RAG service using FastAPI and SQLite', 'main', 'Python', '{"Python": 100}', '[]',
                    '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """,
                (acc_id,),
            )
            repo_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            conn.execute(
                """
                INSERT INTO job_requirements (
                    job_id, category_group, subcategory, classification, normalized_key, display_label,
                    extraction_confidence, extracted_at, updated_at
                ) VALUES (?, 'technical', 'llm', 'mandatory', 'rag', 'RAG', 'high', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """,
                (job_id,),
            )
            conn.commit()

        dd = client.post("/api/v1/interviews/deep-dives", json={"repository_id": repo_id}).json()
        p_res = client.post(
            "/api/v1/interviews/sessions/start",
            json={
                "mode": "project_deep_dive",
                "difficulty": "intermediate",
                "question_count": 3,
                "repository_id": repo_id,
                "deep_dive_id": dd["id"],
            },
        )
        assert p_res.status_code == 201
        p_sess = p_res.json()
        assert p_sess["current_question"]["category"] == "project_deep_dive"
        assert "rag-service" in p_sess["current_question"]["question_text"]

        # ML mode with job_id prioritizes RAG requirement
        ml_job_res = client.post(
            "/api/v1/interviews/sessions/start",
            json={"mode": "ml", "difficulty": "intermediate", "question_count": 3, "job_id": job_id},
        )
        assert ml_job_res.status_code == 201
        assert ml_job_res.json()["job_id"] == job_id
