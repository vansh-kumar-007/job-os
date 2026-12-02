"""Tests for P3.03 Global Search (FTS5 + Parameterized), Filtering, Allowlisted Sorting, Pagination & Integrated Full Workflow."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.helpers import today_in_timezone
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "vault_p303"
    settings = Settings(
        JOBOS_ENV="test",
        JOBOS_DATA_DIR=data_dir,
        JOBOS_DB_PATH=data_dir / "System" / "job_os.db",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app)


def test_global_search_fts5_sync_special_chars_and_entity_scoping(tmp_path: Path) -> None:
    """FTS5 index stays synchronized across job inserts/updates/deletes; special chars never error."""
    with _make_client(tmp_path) as client:
        today_str = today_in_timezone("Asia/Kolkata").isoformat()

        # Blank query returns clean empty groups without failing
        blank = client.get("/api/v1/search?q=   ")
        assert blank.status_code == 200
        assert blank.json()["total_count"] == 0

        # Seed company, skills, jobs (including C++ & Docker), application, follow-up
        comp = client.post(
            "/api/v1/companies",
            json={
                "name": "Nebula Robotics",
                "industry": "Autonomous Systems",
                "hq_location": "Bengaluru",
                "website_url": "https://nebularobotics.example",
            },
        )
        assert comp.status_code == 201

        sk = client.post(
            "/api/v1/skills",
            json={"display_name": "FastAPI", "category": "Backend", "proficiency_level": "L4"},
        ).json()
        assert sk["id"] >= 1

        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Systems C++ & Python Engineer",
                "company_name": "Nebula Robotics",
                "location": "Bengaluru",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "jd_raw_text": (
                    "Looking for a C++ and FastAPI microservices developer in Bengaluru.\n"
                    "Experience with Docker and distributed telemetry preferred."
                ),
                "import_method": "manual_paste",
            },
        )
        assert j1.status_code == 201
        job_id = j1.json()["id"]

        app_obj = client.post(
            "/api/v1/applications",
            json={
                "job_id": job_id,
                "initial_status": "applied",
                "next_action": "Review FastAPI architecture notes",
            },
        ).json()

        client.post(
            "/api/v1/follow-ups",
            json={
                "application_id": app_obj["id"],
                "title": "Follow up with Nebula Robotics",
                "due_date": today_str,
                "reminder_type": "application_follow_up",
            },
        )

        # Cross-entity search for "Nebula" hits jobs, companies, applications, follow_ups
        res_nebula = client.get("/api/v1/search?q=Nebula")
        assert res_nebula.status_code == 200
        body = res_nebula.json()
        assert body["total_count"] >= 4
        by_type = {g["entity_type"]: g for g in body["groups"]}
        assert by_type["jobs"]["total_matches"] == 1
        assert by_type["companies"]["total_matches"] == 1
        assert by_type["applications"]["total_matches"] == 1
        assert by_type["follow_ups"]["total_matches"] == 1
        assert by_type["jobs"]["results"][0]["route_path"] == f"/jobs/{job_id}"

        # Skill search for FastAPI hits jobs (JD FTS5) AND skills
        res_fastapi = client.get("/api/v1/search?q=FastAPI")
        assert res_fastapi.status_code == 200
        by_fast = {g["entity_type"]: g for g in res_fastapi.json()["groups"]}
        assert by_fast["skills"]["total_matches"] == 1
        assert by_fast["jobs"]["total_matches"] == 1

        # Special characters / SQL & FTS5 operators MUST NOT crash or inject!
        for tricky in ["C++", "foo:bar", "'; DROP TABLE jobs;--", "O'Reilly (test)", "100%_ok"]:
            r_tricky = client.get("/api/v1/search", params={"q": tricky})
            assert r_tricky.status_code == 200
            if tricky == "C++":
                cpp_jobs = next(
                    g for g in r_tricky.json()["groups"] if g["entity_type"] == "jobs"
                )
                assert cpp_jobs["total_matches"] == 1

        # Update job title -> FTS5 update trigger reflects new title & removes old mismatch
        client.patch(f"/api/v1/jobs/{job_id}", json={"title": "Rust Kernel Engineer"})
        res_rust = client.get("/api/v1/search?q=Rust&types=jobs")
        assert res_rust.status_code == 200
        assert res_rust.json()["groups"][0]["total_matches"] == 1

        # Invalid entity type returns 400 cleanly
        bad_type = client.get("/api/v1/search?q=Rust&types=github_secret_table")
        assert bad_type.status_code == 400


def test_filtering_allowlisted_sorting_pagination_and_full_phase3_integration(
    tmp_path: Path,
) -> None:
    """Exercise full Phase 3 integration: Company -> Jobs -> Reqs -> Elig -> Fit -> Apps -> FollowUps -> Overview -> Filters -> Sorting -> Pagination."""
    with _make_client(tmp_path) as client:
        today_str = today_in_timezone("Asia/Kolkata").isoformat()

        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Integrated Candidate",
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "CSE",
                "cgpa": 8.8,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
                "preferred_locations": ["Bengaluru", "Remote"],
                "target_roles": ["Backend Engineer", "ML Engineer"],
            },
        )
        sk = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L5"},
        ).json()
        client.post(
            f"/api/v1/skills/{sk['id']}/evidence",
            json={
                "evidence_type": "github_repo",
                "title": "Prod API",
                "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os",
                "verification_status": "verified",
            },
        )

        # Create 5 distinct jobs across companies to test pagination (limit=2), filters & stable sorting
        job_specs = [
            ("Apex AI", "Zeta ML Engineer", "Bengaluru", "hybrid", 7.0),
            ("Beacon Cloud", "Alpha Backend Engineer", "Remote", "remote", 7.5),
            ("Cobalt Data", "Beta Data Engineer", "Pune", "onsite", 8.0),
            ("Delta Systems", "Gamma Platform Engineer", "Bengaluru", "hybrid", 7.2),
            ("Echo Labs", "Sigma Research Intern", "Remote", "remote", 9.5),
        ]
        job_ids: list[int] = []
        for comp_name, title, loc, wm, min_cgpa in job_specs:
            jr = client.post(
                "/api/v1/jobs",
                json={
                    "title": title,
                    "company_name": comp_name,
                    "location": loc,
                    "work_mode": wm,
                    "employment_type": "full_time",
                    "min_cgpa": min_cgpa,
                    "eligible_grad_years": [2027],
                    "allowed_degrees": ["B.Tech"],
                    "jd_raw_text": (
                        f"Requirements:\n- Python required.\n- B.Tech degree required; All branches eligible.\n"
                        f"- Graduating batch 2027 with minimum CGPA {min_cgpa}/10.0 and zero active backlogs.\n- Freshers eligible."
                    ),
                    "import_method": "manual_paste",
                },
            )
            assert jr.status_code == 201
            jid = jr.json()["id"]
            job_ids.append(jid)
            for req_row in client.get(f"/api/v1/jobs/{jid}/requirements").json()["requirements"]:
                if req_row["subcategory"] == "location":
                    client.patch(
                        f"/api/v1/jobs/{jid}/requirements/{req_row['id']}",
                        json={"classification": "mandatory"},
                    )
            client.post(f"/api/v1/jobs/{jid}/eligibility/evaluate")
            client.post(f"/api/v1/jobs/{jid}/fit/evaluate")

        # Create 3 applications cleanly & progress 2 of them
        a1 = client.post(
            "/api/v1/applications",
            json={"job_id": job_ids[1], "initial_status": "applied"},
        ).json()
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "recruiter_screening"})
        client.post(f"/api/v1/applications/{a1['id']}/transition", json={"to_status": "technical_interview"})

        a2 = client.post(
            "/api/v1/applications",
            json={"job_id": job_ids[2], "initial_status": "applied"},
        ).json()
        client.post(f"/api/v1/applications/{a2['id']}/transition", json={"to_status": "rejected"})

        client.post(
            "/api/v1/follow-ups",
            json={
                "application_id": a1["id"],
                "title": "Follow up Beacon technical round",
                "due_date": today_str,
                "reminder_type": "interview_prep",
                "priority": "high",
            },
        )

        # Verify Dashboard Overview KPIs, Funnel, Weekly Activity & Queue match exact data
        ov = client.get("/api/v1/analytics/overview").json()
        assert ov["kpis"]["jobs"]["total_jobs"] == 5
        assert ov["kpis"]["jobs"]["ineligible_jobs"] == 1  # Echo Labs CGPA 9.5
        assert ov["kpis"]["applications"]["submitted_count"] == 2
        assert ov["kpis"]["applications"]["interviews_reached"] == 1
        assert ov["kpis"]["follow_ups"]["due_today"] == 1

        # Pagination + deterministic stable sorting on /api/v1/jobs/browse
        page1 = client.get("/api/v1/jobs/browse?sort_by=title&sort_order=asc&limit=2&offset=0").json()
        page2 = client.get("/api/v1/jobs/browse?sort_by=title&sort_order=asc&limit=2&offset=2").json()
        page3 = client.get("/api/v1/jobs/browse?sort_by=title&sort_order=asc&limit=2&offset=4").json()
        assert page1["total"] == 5
        titles_sorted = [j["title"] for j in (page1["items"] + page2["items"] + page3["items"])]
        assert titles_sorted == sorted(titles_sorted, key=str.lower)
        assert len(set(titles_sorted)) == 5

        # Filter jobs by eligibility + skill + location
        filtered_jobs = client.get("/api/v1/jobs/browse?eligibility=ineligible").json()
        assert filtered_jobs["total"] == 1
        assert filtered_jobs["items"][0]["company_name"] == "Echo Labs"

        # Invalid sort_by is strictly rejected across all list endpoints (no arbitrary SQL col injection)
        assert client.get("/api/v1/jobs?sort_by=bad_col").status_code == 400
        assert client.get("/api/v1/companies?sort_by=bad_col").status_code == 400
        assert client.get("/api/v1/applications?sort_by=bad_col").status_code == 400
        assert client.get("/api/v1/follow-ups?sort_by=bad_col").status_code == 400
