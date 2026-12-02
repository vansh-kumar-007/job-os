"""Tests for P2.09 follow-up reminders, timezone boundaries, and integrated Phase 2 E2E workflow."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.helpers import today_in_timezone
from app.db.connection import DatabaseManager
from app.db.migrator import apply_migrations
from app.main import create_app
from app.services.followups_service import get_dashboard_action_queue


def _make_client_and_db(tmp_path: Path) -> tuple[TestClient, DatabaseManager]:
    data_dir = tmp_path / "vault"
    settings = Settings(
        JOBOS_ENV="test",
        JOBOS_DATA_DIR=data_dir,
        JOBOS_DB_PATH=data_dir / "System" / "job_os.db",
    )
    app = create_app(settings)
    client = TestClient(app)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    return client, db


def test_followups_buckets_actions_dedup_timezone_and_stale_marking(
    tmp_path: Path,
) -> None:
    """Verify due/overdue/upcoming/snooze/complete/dismiss/delete, dedup, Asia/Kolkata boundary, and non-destructive stale flags."""
    # Timezone boundary proof: 2026-12-02 19:00 UTC is already 2026-12-03 00:30 in Asia/Kolkata (+05:30).
    utc_late_evening = datetime(2026, 12, 2, 19, 0, 0, tzinfo=timezone.utc)
    assert today_in_timezone("UTC", utc_late_evening).isoformat() == "2026-12-02"
    assert today_in_timezone("Asia/Kolkata", utc_late_evening).isoformat() == "2026-12-03"

    client, db = _make_client_and_db(tmp_path)

    # Reject invalid timezone explicitly (422)
    bad_tz = client.patch("/api/v1/settings", json={"timezone": "Mars/Olympus"})
    assert bad_tz.status_code == 422

    # Confirm default timezone is Asia/Kolkata
    settings_res = client.get("/api/v1/settings")
    assert settings_res.status_code == 200
    assert settings_res.json()["preferences"]["timezone"] == "Asia/Kolkata"

    today_ist = today_in_timezone("Asia/Kolkata")
    yesterday_str = (today_ist - timedelta(days=1)).isoformat()
    today_str = today_ist.isoformat()
    tomorrow_str = (today_ist + timedelta(days=1)).isoformat()
    in_5_days_str = (today_ist + timedelta(days=5)).isoformat()

    # Seed company & job & application
    comp = client.post(
        "/api/v1/companies",
        json={"name": "Vertex Cloud India", "notes": "Do not follow-up via cold calls"},
    )
    assert comp.status_code == 201
    comp_id = comp.json()["id"]

    job = client.post(
        "/api/v1/jobs",
        json={
            "title": "Software Engineer - Backend",
            "company_name": "Vertex Cloud India",
            "jd_raw_text": "Must know Python, FastAPI, SQL.",
            "import_method": "manual_paste",
        },
    )
    assert job.status_code == 201
    job_id = job.json()["id"]

    app_res = client.post(
        "/api/v1/applications",
        json={
            "job_id": job_id,
            "initial_status": "applied",
            "application_date": today_str,
            "recruiter_contact": "Priya Nair",
        },
    )
    assert app_res.status_code == 201
    app_id = app_res.json()["id"]

    # Company policy note check on suggestions
    sug_res = client.get(f"/api/v1/follow-ups/suggestions/{app_id}")
    assert sug_res.status_code == 200
    assert sug_res.json()["company_policy_warning"] is not None
    assert len(sug_res.json()["suggestions"]) >= 1
    rule_code = sug_res.json()["suggestions"][0]["rule_code"]

    # Apply suggestion creates reminder
    applied_sug = client.post(
        f"/api/v1/follow-ups/suggestions/{app_id}/apply",
        json={"rule_code": rule_code},
    )
    assert applied_sug.status_code == 201

    # Applying exact same suggestion twice is blocked with 409 Conflict
    dup_sug = client.post(
        f"/api/v1/follow-ups/suggestions/{app_id}/apply",
        json={"rule_code": rule_code},
    )
    assert dup_sug.status_code == 409

    # Create overdue, due_today, and upcoming reminders manually
    r_overdue = client.post(
        "/api/v1/follow-ups",
        json={
            "application_id": app_id,
            "title": "Follow up overdue test",
            "due_date": yesterday_str,
            "reminder_type": "recruiter_ping",
            "priority": "high",
        },
    )
    assert r_overdue.status_code == 201
    assert r_overdue.json()["display_bucket"] == "overdue"
    assert r_overdue.json()["company_id"] == comp_id

    # Manual duplicate prevention returns 409
    r_dup_manual = client.post(
        "/api/v1/follow-ups",
        json={
            "application_id": app_id,
            "title": "Follow up overdue test",
            "due_date": yesterday_str,
            "reminder_type": "recruiter_ping",
        },
    )
    assert r_dup_manual.status_code == 409

    r_today = client.post(
        "/api/v1/follow-ups",
        json={
            "application_id": app_id,
            "title": "Send GitHub portfolio link",
            "due_date": today_str,
            "reminder_type": "application_follow_up",
        },
    )
    assert r_today.status_code == 201
    assert r_today.json()["display_bucket"] == "due_today"

    r_upcoming = client.post(
        "/api/v1/follow-ups",
        json={
            "company_id": comp_id,
            "title": "General networking check",
            "due_date": tomorrow_str,
            "reminder_type": "general",
        },
    )
    assert r_upcoming.status_code == 201
    assert r_upcoming.json()["display_bucket"] == "upcoming"

    # Dashboard action queue counts
    queue = client.get("/api/v1/follow-ups/queue").json()
    assert queue["counts"]["overdue"] == 1
    assert queue["counts"]["due_today"] == 1
    assert queue["counts"]["upcoming"] >= 2

    # Snooze overdue reminder -> moves to snoozed bucket
    snooze_res = client.post(
        f"/api/v1/follow-ups/{r_overdue.json()['id']}/snooze",
        json={"snoozed_until": in_5_days_str},
    )
    assert snooze_res.status_code == 200
    assert snooze_res.json()["base_status"] == "snoozed"
    assert snooze_res.json()["display_bucket"] == "snoozed"

    # When local date reaches snoozed_until, reminder resurfaces in due_today automatically!
    snooze_utc_day = datetime.fromisoformat(f"{in_5_days_str}T06:00:00+00:00")
    resurfaced_queue = get_dashboard_action_queue(db, now_utc=snooze_utc_day)
    assert any(item.id == r_overdue.json()["id"] for item in resurfaced_queue.due_today)

    # Progress application from applied -> assessment: active stage reminders become stale (NOT deleted!)
    tr_res = client.post(
        f"/api/v1/applications/{app_id}/transition",
        json={"to_status": "assessment", "notes": "Coding round received"},
    )
    assert tr_res.status_code == 200

    today_after = client.get(f"/api/v1/follow-ups/{r_today.json()['id']}").json()
    assert today_after["stale_flag"] is True
    assert "Assessment" in today_after["stale_reason"]

    # Complete, Dismiss, Reopen, Reschedule & Delete lifecycle
    comp_fu = client.post(f"/api/v1/follow-ups/{r_today.json()['id']}/complete")
    assert comp_fu.status_code == 200
    assert comp_fu.json()["base_status"] == "completed"
    assert comp_fu.json()["completed_at"] is not None

    reopen_fu = client.post(f"/api/v1/follow-ups/{r_today.json()['id']}/reopen")
    assert reopen_fu.status_code == 200
    assert reopen_fu.json()["base_status"] == "open"

    dismiss_fu = client.post(f"/api/v1/follow-ups/{r_today.json()['id']}/dismiss")
    assert dismiss_fu.status_code == 200
    assert dismiss_fu.json()["display_bucket"] == "dismissed"

    resched_fu = client.patch(
        f"/api/v1/follow-ups/{r_overdue.json()['id']}",
        json={"due_date": tomorrow_str, "clear_stale": True},
    )
    assert resched_fu.status_code == 200
    assert resched_fu.json()["base_status"] == "open"
    assert resched_fu.json()["stale_flag"] is False

    del_fu = client.delete(f"/api/v1/follow-ups/{r_upcoming.json()['id']}")
    assert del_fu.status_code == 200
    assert del_fu.json()["deleted"] is True


def test_part9_complete_integrated_phase2_workflow(tmp_path: Path) -> None:
    """Part 9 full workflow: Profile -> Skills/Evidence -> JD+Workspace -> Reqs -> Eligibility -> Fit -> Application -> Follow-Up Queue -> Timeline."""
    client, _db = _make_client_and_db(tmp_path)
    today_str = today_in_timezone("Asia/Kolkata").isoformat()

    # 1. Profile + Education
    prof = client.put(
        "/api/v1/profile",
        json={
            "full_name": "Vansh Kumar",
            "current_city": "Bengaluru",
            "preferred_locations": ["Bengaluru", "Remote"],
            "relocation_preference": "open",
            "target_roles": ["ML Engineer", "Backend Engineer"],
            "preferred_employment_types": ["full_time"],
            "graduation_year": 2027,
            "degree": "B.Tech",
            "branch": "CSE",
            "cgpa": 8.4,
            "cgpa_scale": 10.0,
            "active_backlogs": 0,
            "work_authorization": "India citizen",
        },
    )
    assert prof.status_code == 200

    # 2. Skills (Python L4 verified, Docker L3 declared)
    py_skill = client.post(
        "/api/v1/skills",
        json={"display_name": "Python", "category": "Programming Languages", "proficiency_level": "L4"},
    ).json()
    client.post(
        f"/api/v1/skills/{py_skill['id']}/evidence",
        json={
            "evidence_type": "github_repo",
            "title": "Backend API Repo",
            "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os",
            "verification_status": "verified",
        },
    )
    client.post(
        "/api/v1/skills",
        json={"display_name": "Docker", "category": "DevOps & Cloud", "proficiency_level": "L3"},
    )

    # 3. Import target job (Company workspace auto-created + JD snapshot archived)
    job_ok = client.post(
        "/api/v1/jobs",
        json={
            "title": "Backend & ML Engineer",
            "company_name": "Horizon AI India",
            "location": "Bengaluru",
            "work_mode": "hybrid",
            "employment_type": "full_time",
            "yoe_min": 0,
            "yoe_max": 2,
            "min_cgpa": 7.5,
            "eligible_grad_years": [2027],
            "allowed_degrees": ["B.Tech"],
            "jd_raw_text": (
                "Requirements:\n"
                "- Python required.\n"
                "- B.Tech degree required; All branches eligible.\n"
                "- Graduating batch 2027 with minimum CGPA 7.5/10.0 and zero active backlogs.\n"
                "- Freshers eligible.\n"
                "Preferred:\n"
                "- Docker preferred."
            ),
            "import_method": "manual_paste",
        },
    )
    assert job_ok.status_code == 201
    job_ok_id = job_ok.json()["id"]
    assert job_ok.json()["workspace_jd_path"] is not None

    # Also import a second job with CGPA 9.5/10.0 (negative control: ineligible)
    job_fail = client.post(
        "/api/v1/jobs",
        json={
            "title": "Honors Research Engineer",
            "company_name": "Summit Labs",
            "min_cgpa": 9.5,
            "jd_raw_text": "Minimum CGPA 9.5/10.0 required. Python required.",
            "import_method": "manual_paste",
        },
    )
    assert job_fail.status_code == 201
    job_fail_id = job_fail.json()["id"]

    # 4. Inspect & adjust extracted requirements on target job
    reqs = client.get(f"/api/v1/jobs/{job_ok_id}/requirements").json()["requirements"]
    assert len(reqs) >= 2
    loc_req = next((r for r in reqs if r["subcategory"] == "location"), None)
    if loc_req:
        client.patch(
            f"/api/v1/jobs/{job_ok_id}/requirements/{loc_req['id']}",
            json={"classification": "mandatory", "user_confirmed": True},
        )
    first_req = reqs[0]
    confirm_res = client.patch(
        f"/api/v1/jobs/{job_ok_id}/requirements/{first_req['id']}",
        json={"user_confirmed": True},
    )
    assert confirm_res.status_code == 200

    # 5. Deterministic eligibility checks (positive + negative control)
    elig_ok = client.post(f"/api/v1/jobs/{job_ok_id}/eligibility/evaluate").json()
    assert elig_ok["overall_status"] == "eligible"

    elig_fail = client.post(f"/api/v1/jobs/{job_fail_id}/eligibility/evaluate").json()
    assert elig_fail["overall_status"] == "ineligible"

    # 6. Explainable job-fit scores (target + high-fit-while-ineligible separation check)
    fit_ok = client.post(f"/api/v1/jobs/{job_ok_id}/fit/evaluate").json()
    assert fit_ok["fit_score"] > 60
    assert fit_ok["eligibility_status_snapshot"] == "eligible"

    fit_fail = client.post(f"/api/v1/jobs/{job_fail_id}/fit/evaluate").json()
    assert fit_fail["eligibility_status_snapshot"] == "ineligible"
    assert fit_fail["priority_recommendation"] == "low_priority"
    assert "ineligible" in fit_fail["priority_reason"].lower()

    # 7. Saved job -> Application -> Transitions -> Immutable event log
    app_create = client.post(
        "/api/v1/applications",
        json={"job_id": job_ok_id, "initial_status": "shortlisted"},
    )
    assert app_create.status_code == 201
    app_id = app_create.json()["id"]

    assert (
        client.post(
            f"/api/v1/applications/{app_id}/transition",
            json={"to_status": "applied", "notes": "Applied on careers portal"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/applications/{app_id}/transition",
            json={"to_status": "recruiter_screening", "notes": "Recruiter reached out"},
        ).status_code
        == 200
    )

    # 8. Add recruiter follow-up reminder & verify Overview queue
    fu = client.post(
        "/api/v1/follow-ups",
        json={
            "application_id": app_id,
            "contact_name": "Ananya Verma",
            "title": "Follow up with recruiter after screen",
            "due_date": today_str,
            "reminder_type": "recruiter_ping",
            "priority": "high",
        },
    )
    assert fu.status_code == 201
    fu_id = fu.json()["id"]

    queue = client.get("/api/v1/follow-ups/queue").json()
    assert queue["counts"]["due_today"] == 1
    assert queue["due_today"][0]["id"] == fu_id

    # 9. Complete follow-up & verify final application timeline + updated queue
    done = client.post(f"/api/v1/follow-ups/{fu_id}/complete")
    assert done.status_code == 200

    final_queue = client.get("/api/v1/follow-ups/queue").json()
    assert final_queue["counts"]["due_today"] == 0
    assert final_queue["counts"]["completed"] == 1

    final_app = client.get(f"/api/v1/applications/{app_id}").json()
    assert final_app["current_status"] == "recruiter_screening"
    assert len(final_app["events"]) == 3
    assert final_app["history_consistent"] is True
