"""Tests for P8.03 Skill Assessments, Adaptive Study Planner & Complete Phase 8 End-to-End Flow."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.config import Settings
from app.main import create_app


def _make_p8_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        tectonic_cache_dir=tmp_path / "tectonic_cache",
        latex_temp_dir=tmp_path / "latex_tmp",
        jobos_env="test",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def _seed_req(conn: sqlite3.Connection, job_id: int, label: str, classification: str = "mandatory") -> None:
    norm = label.strip().lower().replace(" ", "_")
    conn.execute(
        """
        INSERT INTO job_requirements (
            job_id, category_group, subcategory, classification, normalized_key,
            display_label, source_excerpt, source_section, extraction_confidence,
            user_confirmed, extracted_at, updated_at
        ) VALUES (?, 'technical', 'database', ?, ?, ?, ?, 'requirements', 'high', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
        """,
        (job_id, classification, norm, label, f"- {label}"),
    )


def test_p8_03_assessments_no_auto_promote_ollama_guard_and_snapshot_versioning(
    tmp_path: Path,
) -> None:
    app, client, _ = _make_p8_app(tmp_path)
    with client:
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO candidate_profile (
                    id, full_name, email, phone, current_city, created_at, updated_at
                ) VALUES (1, 'Secret Candidate', 'private@example.com', '+91-9999999999', 'Bengaluru', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            conn.execute(
                """
                INSERT INTO skills (
                    canonical_name, display_name, category, proficiency_level, is_core_target_skill, created_at, updated_at
                ) VALUES ('postgresql', 'PostgreSQL', 'database', 'L1', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            pg_skill_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            conn.commit()

        # 1. Bootstrap curated offline quiz (0 internet / 0 LLM)
        ass_res = client.post(
            "/api/v1/learning/assessments",
            json={"display_name": "Postgres", "target_level": "L4", "seed_curated_offline": True},
        )
        assert ass_res.status_code == 201, ass_res.text
        ass = ass_res.json()
        assert ass["canonical_key"] == "postgresql"
        assert ass["objective_question_count"] == 3
        assert ass["self_eval_question_count"] == 1
        assert ass["unreviewed_ai_count"] == 0

        qs = {q["question_type"]: q for q in ass["questions"]}

        # 2. Submit failing attempt -> detects weak subtopics, freezes v1 snapshot
        fail_att = client.post(
            f"/api/v1/learning/assessments/{ass['id']}/attempts",
            json={
                "answers": [
                    {"question_id": qs["mcq"]["id"], "selected_answers": ["A"]},  # wrong
                    {"question_id": qs["true_false"]["id"], "selected_answers": ["false"]},  # wrong
                    {"question_id": qs["multi_select"]["id"], "selected_answers": ["A", "B", "D"]},  # right
                    {"question_id": qs["self_eval_short"]["id"], "self_eval_response": "Use EXPLAIN ANALYZE.", "self_eval_passed": True},
                ]
            },
        )
        assert fail_att.status_code == 201, fail_att.text
        att1 = fail_att.json()
        assert att1["objective_correct_count"] == 1
        assert att1["objective_total_count"] == 3
        assert att1["objective_score_pct"] == pytest.approx(33.33, abs=0.05)
        assert att1["passed_threshold"] is False
        assert att1["skill_level_auto_promoted"] is False
        assert [w["subtopic"] for w in att1["weak_subtopics"]] == ["Indexing & Query Planning"]
        assert att1["question_snapshots"][0]["version_tag"] == 1

        # 3. Modify Q1 prompt -> increments question version_tag to 2 WITHOUT altering attempt #1's frozen snapshot!
        old_prompt = qs["mcq"]["prompt"]
        patched = client.patch(
            f"/api/v1/learning/assessments/{ass['id']}/questions/{qs['mcq']['id']}",
            json={"prompt": "Updated question wording v2?"},
        )
        assert patched.status_code == 200
        updated_mcq = next(q for q in patched.json()["questions"] if q["id"] == qs["mcq"]["id"])
        assert updated_mcq["version_tag"] == 2

        att1_reread = client.get(f"/api/v1/learning/assessments/attempts/{att1['id']}").json()
        assert att1_reread["question_snapshots"][0]["version_tag"] == 1
        assert att1_reread["question_snapshots"][0]["prompt"] == old_prompt

        # 4. Submit passing 100% attempt -> NEVER silently auto-promotes Skills Matrix level (remains L1)!
        pass_res = client.post(
            f"/api/v1/learning/assessments/{ass['id']}/attempts",
            json={
                "answers": [
                    {"question_id": qs["mcq"]["id"], "selected_answers": ["B"]},
                    {"question_id": qs["true_false"]["id"], "selected_answers": ["true"]},
                    {"question_id": qs["multi_select"]["id"], "selected_answers": ["A", "B", "D"]},
                    {"question_id": qs["self_eval_short"]["id"], "self_eval_passed": True},
                ]
            },
        )
        assert pass_res.status_code == 201
        att2 = pass_res.json()
        assert att2["objective_score_pct"] == 100.0
        assert att2["passed_threshold"] is True
        assert att2["recommended_level"] == "L3"
        assert att2["skill_level_auto_promoted"] is False
        assert att2["user_confirmed_level"] is None

        # Verify Skills Matrix row in DB is STILL L1!
        with sqlite3.connect(app.state.db.db_path) as conn:
            assert (
                conn.execute(
                    "SELECT proficiency_level FROM skills WHERE id = ?;", (pg_skill_id,)
                ).fetchone()[0]
                == "L1"
            )

        # 5. Explicit confirmation updates L1 -> L3 + records history + assessment evidence!
        conf = client.post(
            f"/api/v1/learning/assessments/attempts/{att2['id']}/confirm-proficiency",
            json={"target_level": "L3", "notes": "Confirmed after quiz + local PG drills"},
        )
        assert conf.status_code == 200, conf.text
        assert conf.json()["user_confirmed_level"] == "L3"

        with sqlite3.connect(app.state.db.db_path) as conn:
            assert (
                conn.execute(
                    "SELECT proficiency_level FROM skills WHERE id = ?;", (pg_skill_id,)
                ).fetchone()[0]
                == "L3"
            )
            hist_cnt = conn.execute(
                "SELECT COUNT(*) FROM skill_proficiency_history WHERE skill_id = ? AND new_level = 'L3';",
                (pg_skill_id,),
            ).fetchone()[0]
            assert hist_cnt == 1
            ev_row = conn.execute(
                "SELECT evidence_type, verification_status FROM skill_evidence WHERE skill_id = ? ORDER BY id DESC LIMIT 1;",
                (pg_skill_id,),
            ).fetchone()
            assert ev_row[0] == "assessment"
            assert ev_row[1] == "user_declared"

        # 6. Optional Ollama draft questions: fails gracefully if unreachable, or creates unreviewed ai_draft with zero PII!
        offline_draft = client.post(
            f"/api/v1/learning/assessments/{ass['id']}/draft-ollama",
            json={"subtopic": "MVCC", "count": 1},
        )
        assert offline_draft.status_code == 400
        assert "Ollama" in offline_draft.text

        seen_prompts: list[str] = []

        def mock_ollama(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/api/tags"):
                return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
            body = json.loads(request.content.decode("utf-8"))
            seen_prompts.append(json.dumps(body))
            return httpx.Response(
                200,
                json={
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            {
                                "questions": [
                                    {
                                        "question_type": "mcq",
                                        "subtopic": "MVCC",
                                        "difficulty_level": "L3",
                                        "prompt": "What does PostgreSQL VACUUM reclaim?",
                                        "options": [
                                            {"key": "A", "text": "Dead tuples"},
                                            {"key": "B", "text": "Active WAL locks"},
                                        ],
                                        "correct_answers": ["A"],
                                        "explanation": "Reclaims space from dead tuples.",
                                    }
                                ]
                            }
                        ),
                    }
                },
            )

        app.state.orchestrator.router.ollama_transport = httpx.MockTransport(mock_ollama)
        ai_ok = client.post(
            f"/api/v1/learning/assessments/{ass['id']}/draft-ollama",
            json={"subtopic": "MVCC", "count": 1},
        )
        assert ai_ok.status_code == 200, ai_ok.text
        ai_data = ai_ok.json()
        assert ai_data["unreviewed_ai_count"] == 1
        draft_q = ai_data["questions"][-1]
        assert draft_q["question_source"] == "ai_draft"
        assert draft_q["user_reviewed"] is False
        # Zero PII leaked into Ollama prompt!
        assert seen_prompts and "private@example.com" not in seen_prompts[0]
        assert "Secret Candidate" not in seen_prompts[0]


def test_p8_03_full_phase8_end_to_end_study_planner_replan_and_audit_triggers(
    tmp_path: Path,
) -> None:
    app, client, _ = _make_p8_app(tmp_path)
    with client:
        # Step 1-2: Seed candidate Python (verified L4) + Docker (none) + 2 jobs requiring Docker & PostgreSQL
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO skills (
                    canonical_name, display_name, category, proficiency_level, is_core_target_skill, created_at, updated_at
                ) VALUES ('python', 'Python', 'language', 'L4', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            py_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            conn.execute(
                """
                INSERT INTO skill_evidence (
                    skill_id, evidence_type, title, verification_status, created_at, updated_at
                ) VALUES (?, 'project', 'Verified Backend Service', 'verified', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """,
                (py_id,),
            )
            conn.commit()

        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "ML Backend Intern",
                "company_name": "Northstar AI",
                "jd_raw_text": "Mandatory skills: Python, Postgres, Docker.",
            },
        ).json()
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Data Engineer",
                "company_name": "Southbridge Labs",
                "jd_raw_text": "Mandatory requirements: PostgreSQL, Python, Docker.",
            },
        ).json()
        with sqlite3.connect(app.state.db.db_path) as conn:
            _seed_req(conn, j1["id"], "Postgres", "mandatory")
            _seed_req(conn, j1["id"], "Docker", "mandatory")
            _seed_req(conn, j2["id"], "PostgreSQL", "mandatory")
            _seed_req(conn, j2["id"], "Docker", "preferred")
            conn.commit()

        # Step 3: Aggregate cross-job skill gaps
        gap_run = client.post("/api/v1/skills/gaps/aggregate", json={"job_scope": "active"}).json()
        pg_gap = next(it for it in gap_run["items"] if it["canonical_key"] == "postgresql")
        assert pg_gap["matching_jobs_count"] == 2

        # Step 4-5: Generate Shared PostgreSQL track linked to BOTH jobs + complete Module 1
        track = client.post(
            "/api/v1/learning/tracks/starter",
            json={"gap_item_id": pg_gap["id"], "target_level": "L3"},
        ).json()
        assert len(track["linked_jobs"]) == 2
        mod1 = track["modules"][0]
        client.patch(
            f"/api/v1/learning/tracks/{track['id']}/modules/{mod1['id']}",
            json={"status": "completed"},
        )

        # Step 6: Create & fail PostgreSQL quiz once -> generates weak subtopic for planner!
        ass = client.post(
            "/api/v1/learning/assessments",
            json={"track_id": track["id"], "target_level": "L3"},
        ).json()
        qs = {q["question_type"]: q for q in ass["questions"]}
        client.post(
            f"/api/v1/learning/assessments/{ass['id']}/attempts",
            json={
                "answers": [
                    {"question_id": qs["mcq"]["id"], "selected_answers": ["A"]},  # wrong -> weak Indexing
                    {"question_id": qs["true_false"]["id"], "selected_answers": ["true"]},
                    {"question_id": qs["multi_select"]["id"], "selected_answers": ["A", "B", "D"]},
                ]
            },
        )

        # Step 7: Configure strict planner budget in Asia/Kolkata with unavailable date & test cap enforcement + shortfall warning
        pref_bad = client.put(
            "/api/v1/learning/planner/preferences",
            json={"daily_target_minutes": 180, "max_daily_minutes": 120},
        )
        assert pref_bad.status_code == 422 or pref_bad.status_code == 400

        pref_ok = client.put(
            "/api/v1/learning/planner/preferences",
            json={
                "timezone_name": "Asia/Kolkata",
                "daily_target_minutes": 60,
                "max_daily_minutes": 90,
                "weekly_target_minutes": 150,
                "preferred_days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
                "unavailable_dates": ["2026-12-11"],
            },
        )
        assert pref_ok.status_code == 200
        assert pref_ok.json()["timezone_name"] == "Asia/Kolkata"

        # Step 8: Generate plan starting 2026-12-10 -> skips unavailable 2026-12-11, respects <=150 min weekly cap, flags shortfall cleanly!
        plan = client.post(
            "/api/v1/learning/planner/generate",
            json={"start_date": "2026-12-10", "horizon_days": 7},
        ).json()
        assert plan["timezone_name"] == "Asia/Kolkata"
        assert all(s["scheduled_date"] != "2026-12-11" for s in plan["sessions"])
        assert plan["total_scheduled_minutes"] <= 150
        assert plan["budget_shortfall"] is True
        assert "Insufficient study budget" in (plan["shortfall_notice"] or "")
        # Should prioritize weak quiz revision item!
        assert any(s["session_type"] == "revision" for s in plan["sessions"])

        # Step 9: Complete first session + manually reschedule second session (is_manually_edited = True)
        s1, s2 = plan["sessions"][0], plan["sessions"][1]
        done_s1 = client.patch(
            f"/api/v1/learning/planner/sessions/{s1['id']}",
            json={"status": "completed", "actual_minutes": s1["planned_minutes"]},
        ).json()
        assert done_s1["status"] == "completed"

        moved_s2 = client.patch(
            f"/api/v1/learning/planner/sessions/{s2['id']}",
            json={"scheduled_date": "2026-12-14"},
        ).json()
        assert moved_s2["scheduled_date"] == "2026-12-14"
        assert moved_s2["is_manually_edited"] is True

        # Seed a past uncompleted session on 2026-12-08 to verify adaptive replan shifts missed work cleanly
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO study_plan_sessions (
                    track_id, module_id, scheduled_date, session_order, session_type, title,
                    planned_minutes, status, is_manually_edited, priority_score, selection_reason,
                    created_at, updated_at
                ) VALUES (?, ?, '2026-12-08', 1, 'practice', 'Missed Past Drill', 30, 'planned', 0, 90.0, 'Prior plan', '2026-12-08T00:00:00Z', '2026-12-08T00:00:00Z');
                """,
                (track["id"], track["modules"][1]["id"]),
            )
            conn.commit()

        # Step 10: Preview replan FIRST (dry run: nothing mutated in DB!) -> then Apply!
        preview_res = client.post(
            "/api/v1/learning/planner/replan",
            json={"apply": False, "start_date": "2026-12-12", "horizon_days": 7},
        )
        assert preview_res.status_code == 200, preview_res.text
        preview = preview_res.json()
        assert preview["preview_only"] is True
        assert preview["missed_sessions_rescheduled"] == 1
        assert preview["preserved_completed_sessions"] == 1
        assert preview["preserved_manual_sessions"] == 1

        applied = client.post(
            "/api/v1/learning/planner/replan",
            json={"apply": True, "start_date": "2026-12-12", "horizon_days": 7},
        ).json()
        assert applied["preview_only"] is False
        assert applied["preserved_completed_sessions"] == 1
        assert applied["preserved_manual_sessions"] == 1

        all_sess = client.get("/api/v1/learning/planner/sessions").json()
        by_id = {s["id"]: s for s in all_sess}
        assert by_id[s1["id"]]["status"] == "completed"
        assert by_id[s2["id"]]["scheduled_date"] == "2026-12-14"
        assert by_id[s2["id"]]["is_manually_edited"] is True
        assert any(s["title"] == "Missed Past Drill" and s["status"] == "rescheduled" for s in all_sess)

        # Step 11: Honest multi-signal progress analytics reflects separated metrics cleanly
        prog = client.get("/api/v1/learning/progress").json()
        assert prog["total_study_sessions_completed"] == 1
        assert prog["total_study_minutes_completed"] == s1["planned_minutes"]
        pg_sig = next(x for x in prog["skills"] if x["canonical_key"] == "postgresql")
        assert pg_sig["completed_modules"] == 1
        assert pg_sig["latest_quiz_passed"] is False
        assert pg_sig["official_proficiency_level"] is None

        # Step 12: Append-only study_planner_audit_logs DB trigger check
        with sqlite3.connect(app.state.db.db_path) as conn:
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute("DELETE FROM study_planner_audit_logs;")
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute("UPDATE study_planner_audit_logs SET action = 'tampered';")
