"""Comprehensive tests for P3.01 SQLite-backed KPIs, historical funnel, weekly timezone buckets, and eligible queue."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.helpers import today_in_timezone
from app.db.connection import DatabaseManager
from app.db.migrator import apply_migrations
from app.main import create_app
from app.services.analytics_service import (
    get_analytics_overview,
    get_kpis,
    get_weekly_activity,
)


def _setup_app(tmp_path: Path) -> tuple[TestClient, DatabaseManager]:
    data_dir = tmp_path / "vault_p301"
    settings = Settings(
        JOBOS_ENV="test",
        JOBOS_DATA_DIR=data_dir,
        JOBOS_DB_PATH=data_dir / "System" / "job_os.db",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    return TestClient(app), db


def test_empty_database_analytics_zero_denominators_and_unavailable_modules(
    tmp_path: Path,
) -> None:
    """Empty database yields clean zeros, null zero-denominator rates, insufficient history, and unavailable modules."""
    client, _db = _setup_app(tmp_path)
    with client:
        ov = client.get("/api/v1/analytics/overview")
        assert ov.status_code == 200
        body = ov.json()
        assert body["timezone"] == "Asia/Kolkata"
        assert body["kpis"]["jobs"]["total_jobs"] == 0
        assert body["kpis"]["applications"]["total_applications"] == 0
        assert body["kpis"]["comparisons"]["jobs_imported"]["change_pct"] is None
        assert body["kpis"]["comparisons"]["jobs_imported"]["trend"] == "insufficient_history"
        assert len(body["kpis"]["unavailable_modules"]) == 3

        for conv in body["funnel"]["conversions"]:
            assert conv["denominator"] == 0
            assert conv["rate_pct"] is None
            assert conv["status"] == "zero_denominator"

        assert len(body["activity"]["series"]) == 8
        assert all(w["jobs_discovered"] == 0 for w in body["activity"]["series"])
        assert body["eligible_queue"]["total"] == 0


def test_historical_funnel_distinct_counts_and_eligible_queue_rules(
    tmp_path: Path,
) -> None:
    """Verify historical event progression, multi-attempt job/app separation, and eligible queue exclusion rules."""
    client, db = _setup_app(tmp_path)
    today_ist = today_in_timezone("Asia/Kolkata")
    soon_deadline = (today_ist + timedelta(days=2)).isoformat()
    past_deadline = (today_ist - timedelta(days=2)).isoformat()

    with client:
        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Test Candidate",
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "CSE",
                "cgpa": 8.6,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
                "preferred_locations": ["Bengaluru"],
                "target_roles": ["Backend Engineer"],
            },
        )
        sk = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L4"},
        ).json()
        client.post(
            f"/api/v1/skills/{sk['id']}/evidence",
            json={
                "evidence_type": "github_repo",
                "title": "Py Repo",
                "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os",
                "verification_status": "verified",
            },
        )

        # Job 1: Eligible + closing soon + NO submitted application -> SHOULD appear in eligible queue
        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Engineer",
                "company_name": "Alpha Systems",
                "location": "Bengaluru",
                "min_cgpa": 7.5,
                "eligible_grad_years": [2027],
                "allowed_degrees": ["B.Tech"],
                "deadline_at": soon_deadline,
                "jd_raw_text": "Requirements:\n- Python required.\n- B.Tech degree required; All branches eligible.\n- Graduating batch 2027 with minimum CGPA 7.5/10.0 and zero active backlogs.\n- Freshers eligible.",
                "import_method": "manual_paste",
            },
        ).json()
        for r in client.get(f"/api/v1/jobs/{j1['id']}/requirements").json()["requirements"]:
            if r["subcategory"] == "location":
                client.patch(f"/api/v1/jobs/{j1['id']}/requirements/{r['id']}", json={"classification": "mandatory"})
        assert client.post(f"/api/v1/jobs/{j1['id']}/eligibility/evaluate").json()["overall_status"] == "eligible"
        client.post(f"/api/v1/jobs/{j1['id']}/fit/evaluate")

        # Job 2: Eligible + 2 attempts (attempt #1 applied->recruiter_screening->technical_interview->final_round->rejected; attempt #2 shortlisted)
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Engineer",
                "company_name": "Beta Cloud",
                "location": "Bengaluru",
                "min_cgpa": 7.0,
                "eligible_grad_years": [2027],
                "allowed_degrees": ["B.Tech"],
                "jd_raw_text": "Requirements:\n- Python required.\n- B.Tech degree required; All branches eligible.\n- Graduating batch 2027 with minimum CGPA 7.0/10.0 and zero active backlogs.\n- Freshers eligible.",
                "import_method": "manual_paste",
            },
        ).json()
        for r in client.get(f"/api/v1/jobs/{j2['id']}/requirements").json()["requirements"]:
            if r["subcategory"] == "location":
                client.patch(f"/api/v1/jobs/{j2['id']}/requirements/{r['id']}", json={"classification": "mandatory"})
        assert client.post(f"/api/v1/jobs/{j2['id']}/eligibility/evaluate").json()["overall_status"] == "eligible"

        # Job 3: Needs Review (unscaled CGPA)
        j3 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Data Engineer",
                "company_name": "Gamma Labs",
                "jd_raw_text": "Minimum CGPA 7.5 required. Python required.",
                "import_method": "manual_paste",
            },
        ).json()
        assert client.post(f"/api/v1/jobs/{j3['id']}/eligibility/evaluate").json()["overall_status"] == "needs_review"

        # Job 4: Expired deadline + Job 5: Unassessed
        r4 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Expired Role",
                "company_name": "Old Corp",
                "deadline_at": past_deadline,
                "jd_raw_text": "Requirements:\n- Python programming and SQL experience required.",
                "import_method": "manual_paste",
            },
        )
        assert r4.status_code == 201
        r5 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Fresh Imported Unassessed",
                "company_name": "Delta AI",
                "jd_raw_text": "Requirements:\n- Python backend API experience required for team.",
                "import_method": "manual_paste",
            },
        )
        assert r5.status_code == 201

        # Application #1 on Job 2 progresses -> technical_interview -> final_round -> rejected
        a1 = client.post(
            "/api/v1/applications",
            json={"job_id": j2["id"], "initial_status": "applied"},
        ).json()
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "recruiter_screening"})
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "technical_interview"})
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "final_round"})
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "rejected"})

        # Re-application Attempt #2 on Job 2 (still in shortlisted, not submitted yet)
        a2 = client.post(
            "/api/v1/applications",
            json={"job_id": j2["id"], "initial_status": "shortlisted", "allow_new_attempt": True},
        )
        assert a2.status_code == 201

        kpis = client.get("/api/v1/analytics/kpis").json()
        assert kpis["jobs"]["total_jobs"] == 5
        assert kpis["jobs"]["eligible_jobs"] == 2
        assert kpis["jobs"]["needs_review_jobs"] == 1
        assert kpis["jobs"]["unassessed_jobs"] == 2  # expired + delta unassessed
        assert kpis["jobs"]["expired_or_closed_jobs"] == 1
        assert kpis["applications"]["total_applications"] == 2
        assert kpis["applications"]["rejections"] == 1
        assert kpis["applications"]["submitted_count"] == 1
        assert kpis["applications"]["interviews_reached"] == 1  # Preserved via application_events!
        assert kpis["applications"]["final_rounds_reached"] == 1

        funnel = client.get("/api/v1/analytics/funnel").json()
        stages = {s["stage_key"]: s for s in funnel["stages"]}
        assert stages["jobs_discovered"]["count"] == 5
        assert stages["jobs_discovered"]["entity"] == "job"
        assert stages["applications_created"]["count"] == 2  # Distinct attempts
        assert stages["applications_created"]["step_conversion_pct"] is None
        assert stages["applications_submitted"]["count"] == 1
        assert stages["recruiter_responses"]["count"] == 1
        assert stages["interviews"]["count"] == 1
        assert stages["final_rounds"]["count"] == 1
        assert stages["offers"]["count"] == 0

        convs = {c["key"]: c for c in funnel["conversions"]}
        # Distinct jobs with >=1 application = 1 (Job 2), total jobs = 5 -> 20.0% (NOT 2/5=40%!)
        assert convs["job_to_application"]["numerator"] == 1
        assert convs["job_to_application"]["denominator"] == 5
        assert convs["job_to_application"]["rate_pct"] == 20.0
        assert convs["application_to_response"]["rate_pct"] == 100.0
        assert convs["interview_to_offer"]["rate_pct"] == 0.0

        # Eligible Queue respects eligible filter, excludes expired, allows needs_review separately
        q_elig = client.get("/api/v1/analytics/eligible-queue?eligibility_filter=eligible").json()
        elig_titles = [item["title"] for item in q_elig["items"]]
        assert "Backend Engineer" in elig_titles
        assert "Expired Role" not in elig_titles

        q_rev = client.get("/api/v1/analytics/eligible-queue?eligibility_filter=needs_review").json()
        rev_titles = [item["title"] for item in q_rev["items"]]
        assert "Data Engineer" in rev_titles

        # Reject invalid sort column cleanly
        bad_sort = client.get("/api/v1/analytics/eligible-queue?sort_by=sql_injection")
        assert bad_sort.status_code == 400


def test_weekly_activity_asia_kolkata_midnight_boundary_and_query_performance(
    tmp_path: Path,
) -> None:
    """UTC Sunday night (19:00Z = Mon 00:30 IST) maps to Monday week in Asia/Kolkata; benchmark 100+ jobs fast."""
    _client, db = _setup_app(tmp_path)

    # Seed one job created at 2026-12-06T19:00:00Z (Sunday UTC -> Monday 2026-12-07 IST)
    with db.transaction() as conn:
        for i in range(120):
            ts = "2026-12-06T19:00:00Z" if i == 0 else "2026-12-01T10:00:00Z"
            conn.execute(
                """
                INSERT INTO jobs (
                    dedup_fingerprint, title, normalized_title, company_name, normalized_company_name,
                    jd_raw_text, import_method, is_active, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'Python required.', 'manual_paste', 1, ?, ?);
                """,
                (f"fp{i}", f"Role {i}", f"role {i}", f"Comp {i}", f"comp {i}", ts, ts),
            )
            if i < 60:
                conn.execute(
                    """
                    INSERT INTO eligibility_assessments (
                        job_id, rule_version, overall_status, evaluated_at
                    ) VALUES (?, 'elig_v1.0', 'eligible', ?);
                    """,
                    (i + 1, ts),
                )

        # Inspect EXPLAIN QUERY PLAN for analytics index usage
        plan_rows = conn.execute(
            "EXPLAIN QUERY PLAN SELECT job_id, MAX(id) FROM eligibility_assessments GROUP BY job_id;"
        ).fetchall()
        assert any("idx_elig_assessments_job" in " ".join(str(x) for x in r) for r in plan_rows)

    anchor_ist_utc = datetime(2026, 12, 8, 6, 0, 0, tzinfo=timezone.utc)
    ist_weeks = get_weekly_activity(db, weeks=3, tz="Asia/Kolkata", now_utc=anchor_ist_utc)
    utc_weeks = get_weekly_activity(db, weeks=3, tz="UTC", now_utc=anchor_ist_utc)

    # Under Asia/Kolkata, the 2026-12-06T19:00:00Z job falls into the 2026-12-07 week (count 1 vs 0 in UTC!)
    ist_dec07 = next(w for w in ist_weeks.series if w.week_start == "2026-12-07")
    utc_dec07 = next(w for w in utc_weeks.series if w.week_start == "2026-12-07")
    assert ist_dec07.jobs_discovered == 1
    assert utc_dec07.jobs_discovered == 0

    t0 = time.perf_counter()
    ov = get_analytics_overview(db, now_utc=anchor_ist_utc)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert ov.kpis.jobs.total_jobs == 120
    assert ov.kpis.jobs.eligible_jobs == 60
    assert elapsed_ms < 500.0, f"Overview analytics took too long: {elapsed_ms:.1f}ms"
