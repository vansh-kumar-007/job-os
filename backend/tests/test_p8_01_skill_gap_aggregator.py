"""Tests for P8.01 Cross-Job Recurring Skill Gap Aggregator, Canonical Aliases & Staleness."""

from __future__ import annotations

from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient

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


def _add_req(
    conn: sqlite3.Connection,
    job_id: int,
    *,
    label: str,
    classification: str = "mandatory",
    subcategory: str = "other_technical",
) -> int:
    norm = label.strip().lower().replace(" ", "_")
    cur = conn.execute(
        """
        INSERT INTO job_requirements (
            job_id, category_group, subcategory, classification, normalized_key,
            display_label, source_excerpt, source_section, extraction_confidence,
            user_confirmed, extracted_at, updated_at
        ) VALUES (?, 'technical', ?, ?, ?, ?, ?, 'requirements', 'high', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
        """,
        (job_id, subcategory, classification, norm, label, f"- {label}"),
    )
    return int(cur.lastrowid)


def test_p8_01_normalization_isolation_no_double_counting_and_truthful_evidence(
    tmp_path: Path,
) -> None:
    app, client, _ = _make_p8_app(tmp_path)
    with client:
        # 1. Seed candidate Skills:
        # - Python L4 with VERIFIED evidence -> should become already_demonstrated
        # - Docker L4 with USER_DECLARED ONLY evidence -> should become insufficient_evidence (not demonstrated!)
        # - FastAPI L1 -> should become insufficient_proficiency (target L3 for mandatory)
        # - SQLite L4 verified -> transferable sibling for PostgreSQL, NEVER direct demonstrated!
        # - Rust NOT in Skills, only an un-analyzed GitHub repo named "rust" -> stays missing_skill!
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                """
                INSERT INTO skills (
                    canonical_name, display_name, category, proficiency_level, is_core_target_skill, created_at, updated_at
                ) VALUES
                    ('python', 'Python', 'language', 'L4', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                    ('docker', 'Docker', 'cloud_devops', 'L4', 0, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                    ('fastapi', 'FastAPI', 'framework', 'L1', 1, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                    ('sqlite', 'SQLite', 'database', 'L4', 0, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            py_id = conn.execute("SELECT id FROM skills WHERE canonical_name='python';").fetchone()[0]
            dk_id = conn.execute("SELECT id FROM skills WHERE canonical_name='docker';").fetchone()[0]
            conn.execute(
                """
                INSERT INTO skill_evidence (
                    skill_id, evidence_type, title, verification_status, created_at, updated_at
                ) VALUES
                    (?, 'project', 'Built JobOS Backend', 'verified', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                    (?, 'coursework', 'Container notes', 'user_declared', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """,
                (py_id, dk_id),
            )
            # Un-analyzed Rust repo must NOT count as evidence
            conn.execute(
                """
                INSERT INTO github_accounts (
                    username, profile_url, connection_status, auth_mode, created_at, updated_at
                ) VALUES ('vansh-kumar-007', 'https://github.com/vansh-kumar-007', 'connected', 'public', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """
            )
            acc_id = conn.execute("SELECT last_insert_rowid();").fetchone()[0]
            conn.execute(
                """
                INSERT INTO github_repositories (
                    account_id, github_repo_id, owner, name, full_name, html_url, clone_url,
                    default_branch, primary_language, languages_json, topics_json, excluded,
                    last_discovered_at, created_at, updated_at
                ) VALUES (?, 999, 'vansh-kumar-007', 'rust-toy', 'vansh-kumar-007/rust-toy',
                    'https://github.com/vansh-kumar-007/rust-toy', 'https://github.com/vansh-kumar-007/rust-toy.git',
                    'main', 'Rust', '{"Rust": 500}', '["rust"]', 0, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
                """,
                (acc_id,),
            )

        # Create 4 jobs:
        # J1: Python, Postgres + PostgreSQL (duplicate within same JD!), Machine Learning, Java, React, C++, PyTorch/TensorFlow (ambiguous)
        # J2: Python, psql, ML, JavaScript, React Native, C#, Rust, FastAPI (shortlisted)
        # J3: Incomplete (no extracted requirements!)
        # J4: Rejected application -> must be EXCLUDED in 'active' scope!
        j1 = client.post("/api/v1/jobs", json={"title": "ML Backend Intern", "company_name": "Alpha AI", "jd_raw_text": "Requirements: Python, Postgres, Machine Learning, Java, React, C++"}).json()
        j2 = client.post("/api/v1/jobs", json={"title": "Applied AI Engineer", "company_name": "Beta AI", "jd_raw_text": "Requirements: Python, psql, FastAPI, Docker, LLMs, RAG, ML"}).json()
        j3 = client.post("/api/v1/jobs", json={"title": "Unparsed Role", "company_name": "Gamma Labs", "jd_raw_text": "Placeholder role description awaiting structured parsing."}).json()
        j4 = client.post("/api/v1/jobs", json={"title": "Rejected Role", "company_name": "Delta Corp", "jd_raw_text": "Requirements: Kubernetes platform operations engineering role."}).json()

        with sqlite3.connect(app.state.db.db_path) as conn:
            # J1 requirements (with deliberate duplicate PostgreSQL phrasing in 1 job!)
            _add_req(conn, j1["id"], label="Python", classification="mandatory", subcategory="language")
            _add_req(conn, j1["id"], label="Postgres", classification="mandatory", subcategory="database")
            _add_req(conn, j1["id"], label="PostgreSQL", classification="preferred", subcategory="database")
            _add_req(conn, j1["id"], label="Machine Learning", classification="mandatory", subcategory="ai_ml")
            _add_req(conn, j1["id"], label="Java", classification="mandatory", subcategory="language")
            _add_req(conn, j1["id"], label="React", classification="preferred", subcategory="frontend")
            _add_req(conn, j1["id"], label="C++", classification="preferred", subcategory="language")
            _add_req(conn, j1["id"], label="PyTorch/TensorFlow", classification="preferred", subcategory="ai_ml")

            # J2 requirements (different synonyms + distinct technologies that look similar!)
            _add_req(conn, j2["id"], label="Python", classification="mandatory", subcategory="language")
            _add_req(conn, j2["id"], label="psql", classification="mandatory", subcategory="database")
            _add_req(conn, j2["id"], label="ML", classification="preferred", subcategory="ai_ml")
            _add_req(conn, j2["id"], label="FastAPI", classification="mandatory", subcategory="framework")
            _add_req(conn, j2["id"], label="Docker", classification="mandatory", subcategory="tool")
            _add_req(conn, j2["id"], label="Rust", classification="preferred", subcategory="language")
            _add_req(conn, j2["id"], label="JavaScript", classification="preferred", subcategory="language")
            _add_req(conn, j2["id"], label="React Native", classification="preferred", subcategory="frontend")
            _add_req(conn, j2["id"], label="C#", classification="preferred", subcategory="language")
            _add_req(conn, j2["id"], label="LLMs", classification="mandatory", subcategory="llm")
            _add_req(conn, j2["id"], label="RAG", classification="mandatory", subcategory="llm")

            # J4 has Kubernetes but its application was REJECTED -> must NOT pollute active gaps!
            _add_req(conn, j4["id"], label="Kubernetes", classification="mandatory", subcategory="cloud")
            conn.execute(
                """
                INSERT INTO applications (
                    job_id, attempt_number, job_title_snapshot, company_name_snapshot,
                    current_status, last_activity_at, created_at, updated_at
                ) VALUES
                    (?, 1, 'Applied AI Engineer', 'Beta AI', 'shortlisted', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z'),
                    (?, 1, 'Rejected Role', 'Delta Corp', 'rejected', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z', '2026-12-02T00:00:00Z');
                """,
                (j2["id"], j4["id"]),
            )
            conn.commit()

        res = client.post("/api/v1/skills/gaps/aggregate", json={"job_scope": "active"})
        assert res.status_code == 201, res.text
        run = res.json()

        # Verify J4 excluded cleanly and J3 flagged incomplete cleanly!
        assert run["total_jobs_considered"] == 3
        assert run["eligible_jobs_count"] == 2
        assert run["incomplete_jobs_count"] == 1
        assert run["incomplete_jobs"][0]["job_id"] == j3["id"]
        assert not any(it["canonical_key"] == "kubernetes" for it in run["items"])

        by_key = {it["canonical_key"]: it for it in run["items"]}

        # 1. PostgreSQL deduplicated across Postgres + PostgreSQL + psql -> 2 jobs (100%), NO double counting (never 3!)
        pg = by_key["postgresql"]
        assert pg["matching_jobs_count"] == 2
        assert pg["job_share_pct"] == 100.0
        assert pg["mandatory_jobs_count"] == 2
        assert set(pg["aliases_found"]) == {"Postgres", "PostgreSQL", "psql"}
        assert pg["gap_classification"] == "missing_skill"
        assert pg["evidence_status"] == "transferable_only"
        assert pg["factor_breakdown"]["is_ats_score"] is False

        # 2. Machine Learning unified ML + Machine Learning across 2 jobs
        ml = by_key["machine_learning"]
        assert ml["matching_jobs_count"] == 2
        assert set(ml["aliases_found"]) == {"Machine Learning", "ML"}
        assert pg["priority_score"] > ml["priority_score"]  # 2 mandatory > 1 mandatory + 1 preferred

        # 3. Similar but distinct tech strictly separated!
        assert "java" in by_key and "javascript" in by_key
        assert "react" in by_key and "react_native" in by_key
        assert "cpp" in by_key and "csharp" in by_key

        # 4. Truthful L0-L5 evidence classifications
        assert by_key["python"]["gap_classification"] == "already_demonstrated"
        assert by_key["python"]["priority_score"] == 0.0
        assert by_key["docker"]["gap_classification"] == "insufficient_evidence"
        assert by_key["fastapi"]["gap_classification"] == "insufficient_proficiency"
        assert by_key["rust"]["gap_classification"] == "missing_skill"  # un-analyzed repo ignored!

        # 5. Ambiguous slash pair flagged for user review (NOT silently merged into PyTorch or TensorFlow!)
        assert "ambiguous_pytorch_tensorflow" in by_key
        assert by_key["ambiguous_pytorch_tensorflow"]["gap_classification"] == "needs_mapping_review"
        assert any(a["raw_phrase"] == "PyTorch/TensorFlow" for a in run["aliases_needing_review"])

        # 6. Confirm / Remap ambiguous alias permanently -> maps PyTorch/TensorFlow cleanly to 'pytorch' & persists!
        rev = client.post(
            "/api/v1/skills/gaps/aliases/review",
            json={
                "raw_phrase": "PyTorch/TensorFlow",
                "review_status": "confirmed",
                "canonical_key": "pytorch",
                "canonical_display": "PyTorch",
                "category": "ml_ai",
                "notes": "Focus on PyTorch for target ML roles.",
            },
        )
        assert rev.status_code == 200

        # 7. Verify latest snapshot detects STALE immediately after alias change + after verifying Docker evidence!
        latest_stale = client.get("/api/v1/skills/gaps/latest").json()
        assert latest_stale["is_stale"] is True
        assert latest_stale["stale_reasons"]

        # Verify Docker evidence directly in DB via API
        with sqlite3.connect(app.state.db.db_path) as conn:
            conn.execute(
                "UPDATE skill_evidence SET verification_status = 'verified', verified_at = '2026-12-03T00:00:00Z' WHERE skill_id = ?;",
                (dk_id,),
            )
            conn.commit()

        # Recalculate -> clears staleness, moves PyTorch/TensorFlow to 'pytorch', promotes Docker to already_demonstrated!
        refreshed = client.post("/api/v1/skills/gaps/aggregate", json={"job_scope": "active"}).json()
        assert refreshed["is_stale"] is False
        r_by_key = {it["canonical_key"]: it for it in refreshed["items"]}
        assert "pytorch" in r_by_key and "ambiguous_pytorch_tensorflow" not in r_by_key
        assert r_by_key["docker"]["gap_classification"] == "already_demonstrated"

        # Check gap detail endpoint + custom scope selection
        pg_detail = client.get(f"/api/v1/skills/gaps/{r_by_key['postgresql']['id']}")
        assert pg_detail.status_code == 200
        assert len(pg_detail.json()["contributing_jobs"]) == 2

        custom_run = client.post(
            "/api/v1/skills/gaps/aggregate",
            json={"job_scope": "custom", "selected_job_ids": [j1["id"]]},
        ).json()
        assert custom_run["eligible_jobs_count"] == 1
        assert all(
            j["job_id"] == j1["id"]
            for it in custom_run["items"]
            for j in it["contributing_jobs"]
        )
