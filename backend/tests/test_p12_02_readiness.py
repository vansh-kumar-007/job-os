"""P12.02 Transparent Readiness, Competitiveness & Pipeline Health Indicator Tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app
from app.services import readiness_service


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    data_dir = tmp_path / "data"
    settings = Settings(
        _env_file=None,
        jobos_env="test",
        jobos_data_dir=data_dir,
        jobos_cache_dir=tmp_path / "cache",
        sqlite_db_path=data_dir / "System" / "job_os.db",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    apply_migrations(app.state.db, DEFAULT_MIGRATIONS_DIR)
    return TestClient(app), settings


def test_p12_02_empty_neutral_state_missing_data_and_disclaimers(tmp_path: Path):
    client, _ = _make_client(tmp_path)
    with client:
        res = client.get("/api/v1/readiness/overview")
        assert res.status_code == 200
        body = res.json()

        # Must NEVER merge into one opaque score or claim hiring probability / ATS score
        assert "employability" not in body["non_combining_notice"].lower() or "never merged" in body["non_combining_notice"].lower()
        assert body["readiness"]["score_pct"] is None or body["readiness"]["score_pct"] == 0.0
        assert body["readiness"]["not_assessed_components_count"] == 4
        assert body["competitiveness"]["is_ats_score"] is False
        assert body["competitiveness"]["status_label"] == "Not enough data"
        assert body["competitiveness"]["score_pct"] is None
        assert body["pipeline_health"]["is_neutral_idle_or_paused"] is True
        assert body["pipeline_health"]["score_pct"] is None
        assert "not_assessed" in body["readiness"]["transparency"]["missing_data_treatment"]


def test_p12_02_readiness_non_inflation_role_competitiveness_pipeline_and_recommendations(
    tmp_path: Path,
):
    client, _ = _make_client(tmp_path)
    with client:
        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Vansh Kumar",
                "email": "vansh@dtu.example",
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "cgpa": 8.4,
                "cgpa_scale": 10.0,
                "target_roles": ["Python Developer", "ML Engineer"],
            },
        )
        client.post(
            "/api/v1/profile/education",
            json={"institution": "DTU", "degree": "B.Tech", "branch": "Civil", "start_year": 2023, "end_year": 2027, "status": "current"},
        )
        comp_id = client.post("/api/v1/companies", json={"name": "Vertex Labs"}).json()["id"]

        # Skill 1: Python L4 WITH verified evidence; Skill 2: PyTorch L3 UNVERIFIED (only coursework!)
        sk_py = client.post("/api/v1/skills", json={"display_name": "Python", "category": "language", "proficiency_level": "L4"}).json()["id"]
        ev_py_res = client.post(
            f"/api/v1/skills/{sk_py}/evidence",
            json={"evidence_type": "project", "title": "JobOS Repo", "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os", "verification_status": "verified"},
        )
        assert ev_py_res.status_code == 201
        sk_pt = client.post("/api/v1/skills", json={"display_name": "PyTorch", "category": "ml_ai", "proficiency_level": "L3"}).json()["id"]
        ev_pt_res = client.post(
            f"/api/v1/skills/{sk_pt}/evidence",
            json={"evidence_type": "coursework", "title": "PyTorch Course Unverified", "verification_status": "unverified"},
        )
        assert ev_pt_res.status_code == 201

        # Two role-diverse jobs: J1 Python Development, J2 AI/ML (PyTorch missing verified proof + unmapped req!)
        j_py = client.post(
            "/api/v1/jobs",
            json={
                "title": "Python Backend Developer",
                "company_name": "Vertex Labs",
                "company_id": comp_id,
                "jd_raw_text": "Python and SQLite mandatory. Docker transferable.",
            },
        ).json()["id"]
        j_ml = client.post(
            "/api/v1/jobs",
            json={
                "title": "AI/ML Engineer",
                "company_name": "Vertex Labs",
                "company_id": comp_id,
                "jd_raw_text": "PyTorch mandatory. CUDA kernel tuning required.",
            },
        ).json()["id"]

        now_old = (datetime.now(timezone.utc) - timedelta(days=20)).isoformat()
        with client.app.state.db.transaction() as conn:
            # Draft resume (unapproved -> MUST NOT count as released) + stale QA checksum!
            conn.execute(
                "INSERT INTO resume_documents (version_number, version_label, file_kind, original_filename, stored_rel_path, mime_type, file_size_bytes, sha256_checksum, extraction_status, uploaded_at, created_at) VALUES (1, 'v1', 'pdf', 'orig.pdf', 'Career_Vault/Master_Resume/orig.pdf', 'application/pdf', 1024, 'sha_orig_current', 'completed', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');"
            )
            conn.execute(
                "INSERT INTO resume_tailor_runs (job_id, company_id, provider, status, created_at, updated_at) VALUES (?, ?, 'deterministic', 'compiled', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_py, comp_id),
            )
            tr_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                """
                INSERT INTO resume_tailored_versions (
                    job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                    tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                    compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                    diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                    approved_by_user, version_status, created_at
                ) VALUES (?, ?, ?, 1, 'Companies/Vertex_Labs/02_Resume/v1', 't.tex', 'tsha', 'bsha', 'p.pdf', 'new_sha_999', 'succeeded', 'd', 'c', 'e', 'm', 0, 'draft', '2026-12-02T00:00:00Z');
                """,
                (j_py, tr_id, comp_id),
            )
            conn.execute(
                "INSERT INTO pdf_qa_runs (target_kind, job_id, pdf_rel_path, pdf_sha256, overall_status, coverage_report_json, summary_text, created_at) VALUES ('resume_document', ?, 'Career_Vault/Master_Resume/orig.pdf', 'old_sha_111', 'passed', '{\"coverage_pct\": 80}', 'Stale QA', '2026-12-01T00:00:00Z');",
                (j_py,),
            )

            # Job requirements & evidence mappings (clear auto-extracted placeholders so counts are exact)
            conn.execute("DELETE FROM job_requirements WHERE job_id IN (?, ?);", (j_py, j_ml))
            conn.execute(
                "INSERT INTO job_requirements (job_id, category_group, subcategory, classification, normalized_key, display_label, matched_skill_id, extracted_at, updated_at) VALUES (?, 'technical', 'language', 'mandatory', 'python', 'Python', ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_py, sk_py),
            )
            r_py = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO jd_requirement_evidence_maps (job_id, requirement_id, requirement_signature, source_type, source_ref_id, source_title, match_classification, confidence, reason, human_review_status, created_at, updated_at) VALUES (?, ?, 'sig_py', 'skill', ?, 'Python L4', 'direct_evidence', 0.95, 'Verified GitHub repo', 'confirmed', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_py, r_py, sk_py),
            )
            conn.execute(
                "INSERT INTO job_requirements (job_id, category_group, subcategory, classification, normalized_key, display_label, extracted_at, updated_at) VALUES (?, 'technical', 'tool', 'preferred', 'docker', 'Docker', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_py,),
            )
            r_doc = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO jd_requirement_evidence_maps (job_id, requirement_id, requirement_signature, source_type, source_ref_id, source_title, match_classification, confidence, reason, human_review_status, created_at, updated_at) VALUES (?, ?, 'sig_doc', 'skill', 99, 'Containers Transferable', 'transferable_evidence', 0.6, 'Transferable containerization', 'auto', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_py, r_doc),
            )

            # ML Job requirements: PyTorch (insufficient/unverified!) & CUDA (missing skill!)
            conn.execute(
                "INSERT INTO job_requirements (job_id, category_group, subcategory, classification, normalized_key, display_label, matched_skill_id, extracted_at, updated_at) VALUES (?, 'technical', 'ai_ml', 'mandatory', 'pytorch', 'PyTorch', ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_ml, sk_pt),
            )
            conn.execute(
                "INSERT INTO job_requirements (job_id, category_group, subcategory, classification, normalized_key, display_label, extracted_at, updated_at) VALUES (?, 'technical', 'ai_ml', 'mandatory', 'cuda', 'CUDA Kernels', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_ml,),
            )
            r_cuda = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO jd_requirement_evidence_maps (job_id, requirement_id, requirement_signature, source_type, source_ref_id, source_title, match_classification, confidence, reason, human_review_status, created_at, updated_at) VALUES (?, ?, 'sig_cuda', 'none', NULL, 'Unsupported', 'unsupported', 0.0, 'No verified evidence', 'auto', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j_ml, r_cuda),
            )

            # Application 1: Applied 20d ago (stale stage + no_response_recorded!) + Overdue follow-up
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, applied_at, current_status, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'Python Backend Developer', 'Vertex Labs', ?, 'applied', ?, ?, ?);",
                (j_py, comp_id, now_old, now_old, now_old, now_old),
            )
            a1 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO follow_ups (application_id, company_id, title, due_date, reminder_type, base_status, created_at, updated_at) VALUES (?, ?, 'Send follow-up', '2026-11-01', 'application_follow_up', 'open', ?, ?);",
                (a1, comp_id, now_old, now_old),
            )

            # Application 2: uncertain submission verification (response_unknown)
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, current_status, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'AI/ML Engineer', 'Vertex Labs', 'ready_to_apply', ?, ?, ?);",
                (j_ml, comp_id, now_old, now_old, now_old),
            )
            a2 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO submission_verifications (application_id, job_id, platform, verification_state, created_at, updated_at) VALUES (?, ?, 'greenhouse', 'submission_status_unknown', ?, ?);",
                (a2, j_ml, now_old, now_old),
            )

        snap_res = client.post("/api/v1/readiness/snapshots/capture")
        assert snap_res.status_code == 200
        ov = snap_res.json()

        # Readiness checks: stale QA caught, draft resume NOT released, unverified PyTorch excluded
        comps = {c["component_key"]: c for c in ov["readiness"]["components"]}
        assert comps["resume_pdf_qa"]["status"] == "stale"
        assert comps["resume_availability_and_release"]["status"] == "needs_attention"
        assert "1/2 skills at L2" in comps["verified_skills_and_evidence"]["summary"]
        assert comps["portfolio_and_deep_dives"]["status"] == "not_assessed"
        assert len(ov["recent_snapshots"]) == 3

        # Competitiveness checks: role comparisons differentiate Python Development > AI/ML
        comp_ind = ov["competitiveness"]
        assert comp_ind["is_ats_score"] is False
        assert comp_ind["breakdown"]["demonstrated_verified"] == 1
        assert comp_ind["breakdown"]["transferable_only"] == 1
        assert comp_ind["breakdown"]["insufficient_evidence"] == 1
        assert comp_ind["breakdown"]["missing_skill"] == 1
        by_role = {r["role_category"]: r for r in comp_ind["role_comparisons"]}
        assert by_role["Python Development"]["competitiveness_pct"] > by_role["AI/ML"]["competitiveness_pct"]

        # Pipeline Health checks: response distinction + overdue follow-up + stale stage + intentionally_paused override
        ph = ov["pipeline_health"]
        assert ph["overdue_followups_count"] == 1
        assert ph["stale_stage_count"] == 2
        assert ph["response_distinction"]["no_response_recorded"] == 1
        assert ph["response_distinction"]["response_unknown"] == 1

        pause_res = client.patch("/api/v1/readiness/pipeline-config", json={"intentionally_paused": True})
        assert pause_res.status_code == 200
        paused_ov = client.get("/api/v1/readiness/overview").json()
        assert paused_ov["pipeline_health"]["is_neutral_idle_or_paused"] is True
        assert paused_ov["pipeline_health"]["score_pct"] is None

        # Actionable recommendations persist status cleanly
        assert len(ov["recommendations"]) >= 1
        first_rec = ov["recommendations"][0]
        assert first_rec["target_route"].startswith("/")
        upd = client.patch(
            f"/api/v1/readiness/recommendations/{first_rec['recommendation_key']}",
            params={"indicator_kind": first_rec["indicator_kind"], "title": first_rec["title"]},
            json={"status": "dismissed", "note": "Reviewed cleanly"},
        )
        assert upd.status_code == 200 and upd.json()["status"] == "dismissed"
        reloaded = client.get("/api/v1/readiness/overview").json()
        matched = [r for r in reloaded["recommendations"] if r["recommendation_key"] == first_rec["recommendation_key"]]
        assert matched[0]["status"] == "dismissed"
