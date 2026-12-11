"""Post-Release Tests: P7.01 Documentation Sync, Market Insights (/insights), Overview Onboarding & Handover Checks."""

from __future__ import annotations

from pathlib import Path
import re

from fastapi.testclient import TestClient

from app.core.config import REPO_ROOT, Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app


def _make_isolated_client(tmp_path: Path, **extra_settings: object) -> tuple[TestClient, Settings]:
    data_dir = tmp_path / "data"
    settings = Settings(
        _env_file=None,
        jobos_env="test",
        jobos_data_dir=data_dir,
        jobos_cache_dir=tmp_path / "cache",
        sqlite_db_path=data_dir / "System" / "job_os.db",
        tectonic_cache_dir=tmp_path / "tectonic_cache",
        latex_temp_dir=tmp_path / "latex_tmp",
        **extra_settings,
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    apply_migrations(app.state.db, DEFAULT_MIGRATIONS_DIR)
    return TestClient(app), settings


def test_p701_and_handover_documentation_consistency() -> None:
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    roadmap = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    impl_status = (REPO_ROOT / "docs" / "IMPLEMENTATION_STATUS.md").read_text(encoding="utf-8")
    handover = (REPO_ROOT / "FINAL_HANDOVER.md").read_text(encoding="utf-8")
    getting_started = (REPO_ROOT / "docs" / "GETTING_STARTED.md").read_text(encoding="utf-8")

    # P7.01 checkbox & explicit manual status
    assert "- [x] `P7.01`" in readme
    assert "Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending" in readme
    assert "Real-user baseline compilation not yet verified" in readme
    assert "Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending" in roadmap
    assert "Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending" in impl_status

    # README Phase 0-12 alignment & authoritative backend\.venv
    assert "All 12 Planned Phases (`P0.01`–`P12.03`) Implemented Locally" in readme
    assert "D:\\JobOS\\backend\\.venv\\Scripts\\Activate.ps1" in readme
    assert "FINAL_HANDOVER.md" in readme
    assert "docs/GETTING_STARTED.md" in readme

    # Getting Started guide covers accurate routes
    for route in ("/insights", "/learning", "/analytics", "/resumes", "/backups", "/profile"):
        assert route in getting_started

    # Zero leaked secrets or personal tokens across docs
    secret_patterns = (
        re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
        re.compile(r"ghp_[0-9A-Za-z]{20,}"),
        re.compile(r"github_pat_[0-9A-Za-z_]{20,}"),
        re.compile(r"sk-[0-9A-Za-z]{20,}"),
    )
    for name, content in (
        ("README.md", readme),
        ("FINAL_HANDOVER.md", handover),
        ("GETTING_STARTED.md", getting_started),
    ):
        for pat in secret_patterns:
            assert not pat.search(content), f"Unexpected secret-like token matched in {name}"


def test_market_insights_empty_dedup_aliases_denominator_roles_and_patterns(tmp_path: Path) -> None:
    client, _settings = _make_isolated_client(tmp_path)
    with client:
        # Empty state
        empty_res = client.get("/api/v1/insights/market")
        assert empty_res.status_code == 200
        eb = empty_res.json()
        assert eb["has_data"] is False
        assert eb["total_jobs_tracked"] == 0
        assert eb["analyzed_jobs_count"] == 0
        assert eb["top_skills"] == []

        # Create Candidate Skill (Python at L4 with verified evidence) & Track (Docker)
        py_skill = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L4"},
        ).json()
        ev_res = client.post(
            f"/api/v1/skills/{py_skill['id']}/evidence",
            json={
                "evidence_type": "project",
                "title": "JobOS Repo",
                "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os",
                "verification_status": "verified",
            },
        )
        assert ev_res.status_code == 201

        # Job 1: Extracted (Python + python3 duplicate alias inside one job, React preferred, CGPA/Batch/YOE)
        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Python Backend Developer",
                "company_name": "AlphaLabs",
                "jd_raw_text": "Python and python3 mandatory, React preferred, 7.5 CGPA, 2027 batch.",
                "import_method": "manual_paste",
            },
        ).json()
        for req_payload in (
            {"category_group": "technical", "subcategory": "language", "classification": "mandatory", "display_label": "Python"},
            {"category_group": "technical", "subcategory": "language", "classification": "preferred", "display_label": "python3"},
            {"category_group": "technical", "subcategory": "framework", "classification": "preferred", "display_label": "React"},
            {"category_group": "educational", "subcategory": "min_cgpa", "classification": "mandatory", "display_label": "Minimum CGPA", "value_numeric": 7.5, "value_unit_or_scale": "/ 10"},
            {"category_group": "educational", "subcategory": "graduation_year", "classification": "mandatory", "display_label": "Graduation Batch", "value_text": "2027"},
            {"category_group": "experience", "subcategory": "min_yoe", "classification": "mandatory", "display_label": "Min YOE", "value_numeric": 0, "value_unit_or_scale": "years"},
        ):
            r = client.post(f"/api/v1/jobs/{j1['id']}/requirements", json=req_payload)
            assert r.status_code == 201

        # Job 2: Unclassified title + Docker (mandatory) + SQL (preferred)
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Guild Associate",
                "company_name": "BetaWorks",
                "jd_raw_text": "Docker required, SQL preferred.",
                "import_method": "manual_paste",
            },
        ).json()
        for req_payload in (
            {"category_group": "technical", "subcategory": "tool", "classification": "mandatory", "display_label": "Docker"},
            {"category_group": "technical", "subcategory": "database", "classification": "preferred", "display_label": "SQL"},
        ):
            assert client.post(f"/api/v1/jobs/{j2['id']}/requirements", json=req_payload).status_code == 201

        # Job 3: Zero extracted requirements -> MUST be excluded from denominator!
        j3 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Unextracted Role",
                "company_name": "GammaSys",
                "jd_raw_text": "We hire smart engineers.",
                "import_method": "manual_paste",
            },
        ).json()

        # Link Docker to a Shared Learning Track so Market Insights surfaces track link
        tr_res = client.post(
            "/api/v1/learning/tracks/starter",
            json={"canonical_key": "docker", "display_name": "Docker", "job_ids": [j2["id"]]},
        )
        assert tr_res.status_code in (200, 201)
        track_id = tr_res.json()["id"]

        res = client.get("/api/v1/insights/market")
        assert res.status_code == 200
        body = res.json()
        assert body["has_data"] is True
        assert body["total_jobs_tracked"] == 3
        assert body["analyzed_jobs_count"] == 2
        assert body["excluded_unextracted_jobs_count"] == 1
        assert body["excluded_jobs"][0]["job_id"] == j3["id"]

        by_key = {s["canonical_key"]: s for s in body["top_skills"]}
        # Python & python3 collapsed to 1 job mention out of 2 analyzed jobs = 50.0%
        assert by_key["python"]["jobs_mentioning"] == 1
        assert by_key["python"]["demand_pct"] == 50.0
        assert by_key["python"]["mandatory_job_count"] == 1
        assert by_key["python"]["preferred_job_count"] == 0  # Stronger classification kept cleanly, not double counted!
        assert set(by_key["python"]["aliases_found"]) == {"Python", "python3"}
        assert by_key["python"]["gap_classification"] == "already_demonstrated"

        # Docker linked to shared track & flagged as missing skill
        assert by_key["docker"]["mandatory_job_count"] == 1
        assert by_key["docker"]["preferred_job_count"] == 0
        assert by_key["docker"]["gap_classification"] == "missing_skill"
        assert by_key["docker"]["linked_track_id"] == track_id

        # Preferred SQL never treated as mandatory
        assert by_key["sql"]["mandatory_job_count"] == 0
        assert by_key["sql"]["preferred_job_count"] == 1

        # Unclassified role kept separate cleanly
        roles = {r["role_category"]: r for r in body["role_demands"]}
        assert "Unclassified" in roles
        assert roles["Unclassified"]["analyzed_jobs_count"] == 1
        assert roles["Python Development"]["analyzed_jobs_count"] == 1

        # Structured requirement patterns present without merging unlike subcategories
        subcats = {p["subcategory"]: p for p in body["requirement_patterns"]}
        assert "min_cgpa" in subcats and "graduation_year" in subcats and "min_yoe" in subcats

        # Mandatory-only filter omits preferred-only React/SQL
        mand_res = client.get("/api/v1/insights/market?classification_filter=mandatory")
        assert mand_res.status_code == 200
        mand_keys = {s["canonical_key"] for s in mand_res.json()["top_skills"]}
        assert "python" in mand_keys
        assert "docker" in mand_keys
        assert "react" not in mand_keys
        assert "sql" not in mand_keys

        # Invalid date returns HTTP 400
        assert client.get("/api/v1/insights/market?date_from=not-a-date").status_code == 400


def test_dashboard_onboarding_truthfulness_and_no_false_completions(tmp_path: Path) -> None:
    # Even when GITHUB_TOKEN is configured, git/github checklist must NOT be marked complete!
    client, _settings = _make_isolated_client(tmp_path, github_token="ghp_test_token_only")
    with client:
        ob_empty = client.get("/api/v1/analytics/onboarding")
        assert ob_empty.status_code == 200
        b0 = ob_empty.json()
        assert b0["empty_career_vault"] is True
        assert len(b0["items"]) == 17
        items0 = {it["key"]: it for it in b0["items"]}
        assert items0["github_portfolio"]["status"] == "not_started"
        assert items0["master_resume"]["status"] == "not_started"
        assert items0["skills_evidence"]["status"] == "not_started"
        assert items0["tailor_resume"]["status"] == "blocked_manual"

        # Upload PDF only -> master_resume MUST stay in_progress, NOT complete!
        import base64
        import io
        from pypdf import PdfWriter

        pdf_buf = io.BytesIO()
        w = PdfWriter()
        w.add_blank_page(width=595, height=842)
        w.write(pdf_buf)
        up_res = client.post(
            "/api/v1/resumes/upload",
            json={
                "filename": "cv.pdf",
                "content_base64": base64.b64encode(pdf_buf.getvalue()).decode("ascii"),
            },
        )
        assert up_res.status_code == 201

        # Skill without verified evidence -> skills_evidence MUST stay in_progress!
        sk = client.post(
            "/api/v1/skills",
            json={"display_name": "FastAPI", "category": "framework", "proficiency_level": "L2"},
        ).json()
        ob_mid = client.get("/api/v1/analytics/onboarding").json()
        items_mid = {it["key"]: it for it in ob_mid["items"]}
        assert items_mid["master_resume"]["status"] == "in_progress"
        assert items_mid["skills_evidence"]["status"] == "in_progress"

        # Verify evidence + profile + job -> updates cleanly
        ev2 = client.post(
            f"/api/v1/skills/{sk['id']}/evidence",
            json={
                "evidence_type": "project",
                "title": "API",
                "reference_url_or_path": "https://github.com/vansh-kumar-007/api",
                "verification_status": "verified",
            },
        )
        assert ev2.status_code == 201
        p_res = client.put("/api/v1/profile", json={"full_name": "Test Candidate", "graduation_year": 2027})
        assert p_res.status_code == 200
        j_res = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Intern",
                "company_name": "Acme",
                "jd_raw_text": "FastAPI backend engineering internship requiring REST APIs and Python.",
                "import_method": "manual_paste",
            },
        )
        assert j_res.status_code == 201
        ob_after = client.get("/api/v1/analytics/onboarding").json()
        items_after = {it["key"]: it for it in ob_after["items"]}
        assert ob_after["empty_career_vault"] is False
        assert items_after["profile"]["status"] == "complete"
        assert items_after["skills_evidence"]["status"] == "complete"
        assert items_after["import_jobs"]["status"] == "complete"
        assert items_after["tailor_resume"]["status"] == "blocked_manual"
