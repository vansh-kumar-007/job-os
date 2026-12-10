"""Tests for P8.02 Shared Learning Tracks Engine, Free-Only Enforcement, Cycle Guards & Audit Triggers."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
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


def test_p8_02_shared_track_dedup_cycle_guard_free_resources_and_no_auto_promotion(
    tmp_path: Path,
) -> None:
    app, client, _ = _make_p8_app(tmp_path)
    with client:
        # 1. Seed PostgreSQL skill at L1 + two resources (one free, one paid) + two jobs needing Postgres/PostgreSQL
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO skills (
                    canonical_name, display_name, category, proficiency_level, is_core_target_skill, created_at, updated_at
                ) VALUES ('postgresql', 'PostgreSQL', 'database', 'L1', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            pg_skill_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            # Seed 1 free resource & 1 paid resource linked to PostgreSQL skill
            conn.execute(
                """
                INSERT INTO resources (
                    title, resource_type, url, canonical_url, cost_classification,
                    source_origin, summary, tags_json, status, is_archived, created_at, updated_at
                ) VALUES
                    ('PostgreSQL Official Documentation', 'docs', 'https://www.postgresql.org/docs/',
                     'https://www.postgresql.org/docs', 'free', 'manual', 'Official free manual',
                     '["postgresql"]', 'active', 0, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                    ('Paid Commercial Postgres Bootcamp', 'course', 'https://paid.example.com/postgres',
                     'https://paid.example.com/postgres', 'paid', 'manual', 'Commercial course',
                     '["postgresql"]', 'active', 0, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            free_res_id = conn.execute(
                "SELECT id FROM resources WHERE cost_classification='free';"
            ).fetchone()[0]
            paid_res_id = conn.execute(
                "SELECT id FROM resources WHERE cost_classification='paid';"
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO resource_skill_links (resource_id, skill_id, created_at) VALUES (?, ?, '2026-12-01T00:00:00Z'), (?, ?, '2026-12-01T00:00:00Z');",
                (free_res_id, pg_skill_id, paid_res_id, pg_skill_id),
            )
            conn.commit()

        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Intern",
                "company_name": "Alpha Systems",
                "jd_raw_text": "Mandatory database requirements: Postgres and SQL query tuning.",
            },
        ).json()
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Data Platform Associate",
                "company_name": "Beta Data",
                "jd_raw_text": "Preferred stack includes PostgreSQL indexing and schema design.",
            },
        ).json()
        j3 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform SRE",
                "company_name": "Gamma Cloud",
                "jd_raw_text": "Cloud reliability role maintaining Linux clusters, metrics dashboards, and alert playbooks.",
            },
        ).json()

        with sqlite3.connect(app.state.db.db_path) as conn:
            _seed_req(conn, j1["id"], "Postgres", "mandatory")
            _seed_req(conn, j2["id"], "PostgreSQL", "preferred")
            conn.commit()

        # Run P8.01 aggregator -> get gap_item_id for PostgreSQL
        gap_res = client.post("/api/v1/skills/gaps/aggregate", json={"job_scope": "active"})
        assert gap_res.status_code == 201
        pg_gap = next(it for it in gap_res.json()["items"] if it["canonical_key"] == "postgresql")

        # 2. Generate Shared Starter Track from gap -> creates 1 track linked to J1 + J2, attaches ONLY free resource!
        t1_res = client.post(
            "/api/v1/learning/tracks/starter",
            json={"gap_item_id": pg_gap["id"], "target_level": "L3"},
        )
        assert t1_res.status_code == 201, t1_res.text
        t1 = t1_res.json()
        assert t1["canonical_key"] == "postgresql"
        assert t1["reused_existing_track"] is False
        assert t1["is_starter_authored"] is True
        assert {jl["job_id"] for jl in t1["linked_jobs"]} == {j1["id"], j2["id"]}
        assert len(t1["modules"]) == 4
        # Only verified free resource attached automatically (NEVER paid_res_id!)
        assert [r["resource_id"] for r in t1["resources"]] == [free_res_id]
        assert all(r["access_verified_free"] is True for r in t1["resources"])

        # 3. Calling starter endpoint again with alias wording ("Postgres") + J3 REUSES the exact same track!
        t2_res = client.post(
            "/api/v1/learning/tracks/starter",
            json={"display_name": "Postgres", "job_ids": [j3["id"]], "target_level": "L4"},
        )
        assert t2_res.status_code == 201, t2_res.text
        t2 = t2_res.json()
        assert t2["id"] == t1["id"]
        assert t2["reused_existing_track"] is True
        assert {jl["job_id"] for jl in t2["linked_jobs"]} == {j1["id"], j2["id"], j3["id"]}
        assert len(client.get("/api/v1/learning/tracks").json()) == 1

        # Verify Orchestrator audit trail logged the task execution
        runs = client.get("/api/v1/agents/runs?task_id=learning_tracks.generate_starter_track").json()
        assert len(runs) >= 2
        assert runs[0]["status"] == "succeeded"

        # Verify alias task learning_plan.generate_shared_track is also implemented & reuses track
        orch_res = client.post(
            "/api/v1/agents/runs",
            json={
                "task_id": "learning_plan.generate_shared_track",
                "payload": {"display_name": "psql"},
                "execution_mode": "sync",
            },
        )
        assert orch_res.status_code == 200
        assert orch_res.json()["status"] == "succeeded"
        assert orch_res.json()["result_payload"]["data"]["id"] == t1["id"]

        # 4. Lifecycle transitions: not_started -> in_progress -> paused -> in_progress
        assert (
            client.patch(
                f"/api/v1/learning/tracks/{t1['id']}", json={"status": "in_progress"}
            ).json()["status"]
            == "in_progress"
        )
        assert (
            client.patch(
                f"/api/v1/learning/tracks/{t1['id']}", json={"status": "paused"}
            ).json()["status"]
            == "paused"
        )
        assert (
            client.patch(
                f"/api/v1/learning/tracks/{t1['id']}", json={"status": "in_progress"}
            ).json()["status"]
            == "in_progress"
        )

        # 5. Prerequisite enforcement & circular dependency rejection
        m1, m2, m3, m4 = t1["modules"]
        # Trying to complete m2 while m1 is incomplete fails cleanly
        fail_mod = client.patch(
            f"/api/v1/learning/tracks/{t1['id']}/modules/{m2['id']}",
            json={"status": "completed"},
        )
        assert fail_mod.status_code == 400
        assert "Prerequisite" in fail_mod.text

        # Setting circular dependency m1 -> prerequisite m3 (chain m3 -> m2 -> m1 -> m3) fails cleanly!
        cyc = client.patch(
            f"/api/v1/learning/tracks/{t1['id']}/modules/{m1['id']}",
            json={"prerequisite_module_id": m3["id"]},
        )
        assert cyc.status_code == 400
        assert "Circular" in cyc.text

        # Self-cycle fails cleanly too
        self_cyc = client.patch(
            f"/api/v1/learning/tracks/{t1['id']}/modules/{m1['id']}",
            json={"prerequisite_module_id": m1["id"]},
        )
        assert self_cyc.status_code == 400

        # Add custom module + reorder modules cleanly
        added = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/modules",
            json={
                "title": "PostgreSQL: Backup & WAL Basics",
                "learning_objective": "Verify pg_dump and restore locally.",
                "prerequisite_module_id": m4["id"],
                "estimated_minutes": 30,
            },
        )
        assert added.status_code == 201
        mods_now = added.json()["modules"]
        assert len(mods_now) == 5
        m5 = mods_now[-1]

        reordered = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/modules/reorder",
            json={"ordered_module_ids": [m1["id"], m2["id"], m3["id"], m4["id"], m5["id"]]},
        )
        assert reordered.status_code == 200

        # 6. Zero-cost free-only enforcement + SSRF protection on resources
        paid_attempt = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/resources",
            json={
                "title": "Paid Udemy Course",
                "url": "https://example.com/paid-course",
                "cost_classification": "paid",
            },
        )
        assert paid_attempt.status_code == 400
        assert "cannot be added" in paid_attempt.text

        freemium_attempt = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/resources",
            json={"existing_resource_id": paid_res_id},
        )
        assert freemium_attempt.status_code == 400

        ssrf_attempt = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/resources",
            json={
                "title": "Local Internal Secret",
                "url": "http://127.0.0.1:8000/secrets",
                "cost_classification": "free",
            },
        )
        assert ssrf_attempt.status_code == 400

        free_ok = client.post(
            f"/api/v1/learning/tracks/{t1['id']}/resources",
            json={
                "title": "SQLBolt Free Interactive Lessons",
                "url": "https://sqlbolt.com/",
                "resource_type": "practice",
                "cost_classification": "free",
                "module_id": m2["id"],
            },
        )
        assert free_ok.status_code == 201
        assert len(free_ok.json()["resources"]) == 2

        # 7. Complete all modules in order -> progress becomes 100%, Skills Matrix MUST remain L1!
        for mod in mods_now:
            done_m = client.patch(
                f"/api/v1/learning/tracks/{t1['id']}/modules/{mod['id']}",
                json={"status": "completed", "user_notes": "Completed hands-on test."},
            )
            assert done_m.status_code == 200, done_m.text

        completed_track = client.patch(
            f"/api/v1/learning/tracks/{t1['id']}", json={"status": "completed"}
        ).json()
        assert completed_track["progress_pct"] == 100.0
        assert completed_track["skill_level_auto_promoted"] is False
        assert completed_track["candidate_proficiency"] == "L1"

        # Verify Skills Matrix row directly in SQLite was NOT silently promoted
        with sqlite3.connect(app.state.db.db_path) as conn:
            skill_lvl = conn.execute(
                "SELECT proficiency_level FROM skills WHERE id = ?;", (pg_skill_id,)
            ).fetchone()[0]
            assert skill_lvl == "L1"

        # 8. Unlink a job -> preserves all completed modules, progress & free resources!
        unlinked = client.delete(
            f"/api/v1/learning/tracks/{t1['id']}/jobs/{j2['id']}"
        ).json()
        assert {jl["job_id"] for jl in unlinked["linked_jobs"]} == {j1["id"], j3["id"]}
        assert unlinked["progress_pct"] == 100.0
        assert unlinked["completed_modules_count"] == 5
        assert len(unlinked["resources"]) == 2

        # Filter endpoint by job_id
        j1_tracks = client.get(f"/api/v1/learning/tracks?job_id={j1['id']}").json()
        assert [tr["id"] for tr in j1_tracks] == [t1["id"]]
        j2_tracks = client.get(f"/api/v1/learning/tracks?job_id={j2['id']}").json()
        assert j2_tracks == []

        # 9. Archive track preserves history intact & allows creating fresh non-overwriting track later
        archived = client.patch(
            f"/api/v1/learning/tracks/{t1['id']}", json={"status": "archived"}
        ).json()
        assert archived["status"] == "archived"
        assert archived["archived_at"] is not None

        fresh_after_archive = client.post(
            "/api/v1/learning/tracks/starter",
            json={"display_name": "PostgreSQL", "target_level": "L5"},
        )
        assert fresh_after_archive.status_code == 201
        fresh_data = fresh_after_archive.json()
        assert fresh_data["id"] != t1["id"]
        assert fresh_data["reused_existing_track"] is False
        archived_check = client.get(f"/api/v1/learning/tracks/{t1['id']}").json()
        assert archived_check["status"] == "archived"
        assert archived_check["completed_modules_count"] == 5

        # 10. Append-only audit log DB trigger check (UPDATE / DELETE must abort)
        with sqlite3.connect(app.state.db.db_path) as conn:
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute("DELETE FROM learning_track_audit_logs;")
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute("UPDATE learning_track_audit_logs SET action = 'tampered';")
