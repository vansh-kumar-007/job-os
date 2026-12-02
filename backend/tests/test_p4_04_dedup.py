"""Comprehensive unit + Full Batch 2 Integrated E2E tests for P4.04 Multi-Signal Deduplication."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.dedup_service import (
    _ComparableJob,
    normalize_matching_url,
    score_job_snapshots,
)


def _make_app(tmp_path: Path, **setting_overrides: Any):
    settings = Settings(
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        **setting_overrides,
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def _snap(**overrides: Any) -> _ComparableJob:
    defaults: dict[str, Any] = {
        "job_id": 1,
        "title": "Backend Software Engineer",
        "company_name": "ForestCraft",
        "canonical_url": "https://boards.greenhouse.io/forestcraft/jobs/501",
        "urls": {"https://boards.greenhouse.io/forestcraft/jobs/501"},
        "requisition_ids": set(),
        "location": "Bengaluru, India",
        "work_mode": "hybrid",
        "employment_type": "full_time",
        "salary_disclosed": False,
        "salary_min": None,
        "salary_max": None,
        "salary_currency": None,
        "salary_period": None,
        "posted_at": "2026-12-01",
        "deadline_at": None,
        "is_active": True,
        "extracted_skills": ["Python", "FastAPI", "PostgreSQL"],
        "jd_raw_text": (
            "We are hiring a Backend Software Engineer at ForestCraft to build distributed "
            "Python APIs, FastAPI microservices, SQLite/PostgreSQL storage pipelines, and "
            "observability workflows across our India engineering center."
        ),
        "source_providers": ["greenhouse"],
        "source_links_count": 1,
        "applications_count": 0,
        "has_ats_link": False,
        "user_edited_fields": [],
        "created_at": "2026-12-01T00:00:00Z",
    }
    defaults.update(overrides)
    return _ComparableJob(**defaults)


def test_multi_signal_scoring_and_hard_mismatch_protections() -> None:
    # 1. URL tracking normalization & exact match
    u1 = normalize_matching_url("https://www.boards.greenhouse.io/forestcraft/jobs/501?utm_source=himalayas&gh_src=abc#apply")
    u2 = normalize_matching_url("https://boards.greenhouse.io/forestcraft/jobs/501")
    assert u1 == u2 == "https://boards.greenhouse.io/forestcraft/jobs/501"

    base = _snap(job_id=1)
    # Exact match via legal suffix variation + tracked apply URL
    twin = _snap(
        job_id=2,
        company_name="ForestCraft Inc.",
        urls={"https://boards.greenhouse.io/forestcraft/jobs/501"},
    )
    ev_exact = score_job_snapshots(base, twin)
    assert ev_exact.confidence_tier == "exact_match"
    assert ev_exact.confidence_score >= 92.0
    assert not ev_exact.mismatch_blockers

    # 2. High-confidence cross-portal duplicate (different board URL, matching company/title/JD/req)
    cross_portal = _snap(
        job_id=3,
        company_name="ForestCraft",
        urls={"https://remotive.com/remote-jobs/software-dev/backend-swe-999"},
        location="Bangalore",
        requisition_ids={"REQ-777"},
    )
    base_req = _snap(job_id=1, requisition_ids={"REQ-777"})
    ev_high = score_job_snapshots(base_req, cross_portal)
    assert ev_high.confidence_tier in {"high_confidence_duplicate", "exact_match"}
    assert ev_high.confidence_score >= 75.0
    assert not ev_high.mismatch_blockers

    # 3. Hard blocker: Different companies MUST NEVER merge or exceed distinct_job
    diff_comp = _snap(
        job_id=4,
        company_name="OtherCloud Systems",
        urls={"https://jobs.othercloud.example.com/501"},
    )
    ev_comp = score_job_snapshots(base, diff_comp)
    assert "different_company" in ev_comp.mismatch_blockers
    assert ev_comp.confidence_tier == "distinct_job"
    assert ev_comp.confidence_score <= 25.0

    # 4. Hard blocker: Senior vs Junior at same company stays similar_opportunity, NEVER duplicate
    senior = _snap(
        job_id=5,
        title="Senior Backend Software Engineer",
        urls={"https://boards.greenhouse.io/forestcraft/jobs/888"},
    )
    junior = _snap(
        job_id=6,
        title="Junior Backend Software Engineer",
        urls={"https://boards.greenhouse.io/forestcraft/jobs/889"},
    )
    ev_sen = score_job_snapshots(senior, junior)
    assert "different_seniority" in ev_sen.mismatch_blockers
    assert ev_sen.confidence_tier == "similar_opportunity"
    assert ev_sen.confidence_score <= 48.0

    # 5. Hard blocker: Internship vs Full-time at same company stays distinct / similar_opportunity
    intern = _snap(
        job_id=7,
        title="Backend Software Engineer Intern",
        employment_type="internship",
        urls={"https://boards.greenhouse.io/forestcraft/jobs/890"},
    )
    ev_emp = score_job_snapshots(base, intern)
    assert "different_seniority" in ev_emp.mismatch_blockers
    assert "different_employment_type" in ev_emp.mismatch_blockers
    assert ev_emp.confidence_score <= 48.0

    # 6. Hard blocker: Frontend vs Backend specialization mismatch
    frontend = _snap(
        job_id=8,
        title="Frontend Software Engineer",
        urls={"https://boards.greenhouse.io/forestcraft/jobs/891"},
    )
    ev_spec = score_job_snapshots(base, frontend)
    assert "different_role_specialization" in ev_spec.mismatch_blockers
    assert ev_spec.confidence_score <= 48.0

    # 7. Hard blocker: Disjoint requisition IDs at same company
    req_a = _snap(job_id=9, requisition_ids={"REQ-101"}, urls={"https://forestcraft.io/jobs/1"})
    req_b = _snap(job_id=10, requisition_ids={"REQ-205"}, urls={"https://forestcraft.io/jobs/2"})
    ev_req = score_job_snapshots(req_a, req_b)
    assert "different_requisition_id" in ev_req.mismatch_blockers
    assert ev_req.confidence_score <= 48.0

    # 8. Hard blocker: Materially different onsite cities
    austin = _snap(
        job_id=11,
        location="Austin, TX",
        work_mode="onsite",
        urls={"https://forestcraft.io/jobs/3"},
    )
    ev_loc = score_job_snapshots(base, austin)
    assert "materially_different_location" in ev_loc.mismatch_blockers
    assert ev_loc.confidence_score <= 48.0

    # 9. Hard blocker: Separate hiring window >= 90 days apart
    old_posting = _snap(
        job_id=12,
        posted_at="2026-03-01",
        urls={"https://forestcraft.io/jobs/legacy"},
    )
    ev_win = score_job_snapshots(base, old_posting)
    assert "separate_hiring_window" in ev_win.mismatch_blockers
    assert ev_win.confidence_score <= 48.0


def test_safe_transactional_merge_application_swap_and_conflict_guard(tmp_path: Path) -> None:
    app, client = _make_app(tmp_path)
    shared_jd = (
        "ForestCraft seeks a Platform Engineer proficient in Python, FastAPI, SQLite, "
        "Docker, and distributed task queues to power scalable developer tooling."
    )
    with client:
        # Save Job A (without application)
        r_a = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Engineer",
                "company_name": "ForestCraft",
                "canonical_url": "https://forestcraft.dev/careers/platform-1",
                "location": "Bengaluru, India",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "extracted_skills": ["Python", "FastAPI"],
                "jd_raw_text": shared_jd,
                "import_method": "manual_paste",
            },
        )
        assert r_a.status_code == 201, r_a.text
        job_a_id = r_a.json()["id"]

        # Save Job B with allow_duplicate=True, different URL, disclosed salary, AND active application
        r_b = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Engineer",
                "company_name": "ForestCraft",
                "canonical_url": "https://remotive.com/remote-jobs/platform-eng-99",
                "location": "Bangalore, India",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "salary_disclosed": True,
                "salary_min": 2000000,
                "salary_max": 2600000,
                "salary_currency": "INR",
                "salary_period": "annual",
                "extracted_skills": ["Python", "Docker"],
                "jd_raw_text": shared_jd,
                "import_method": "manual_paste",
                "allow_duplicate": True,
            },
        )
        assert r_b.status_code == 201, r_b.text
        job_b_id = r_b.json()["id"]

        # Create active application + state transition on Job B
        app_b_resp = client.post(
            "/api/v1/applications",
            json={"job_id": job_b_id, "initial_status": "shortlisted"},
        )
        assert app_b_resp.status_code == 201
        app_b_id = app_b_resp.json()["id"]
        tr_resp = client.post(
            f"/api/v1/applications/{app_b_id}/transition",
            json={"to_status": "applied", "notes": "Submitted resume"},
        )
        assert tr_resp.status_code == 200

        # Scan queue -> candidate pair must exist with Job B recommended (because it holds an application)
        scan = client.post("/api/v1/dedup/scan", json={})
        assert scan.status_code == 200
        scan_data = scan.json()
        assert scan_data["pending_count"] >= 1
        cand = scan_data["candidates"][0]
        assert cand["recommended_survivor_job_id"] == job_b_id

        # Try merging with canonical_job_id=job_a_id -> engine auto-swaps to Job B to protect applications!
        res = client.post(
            f"/api/v1/dedup/candidates/{cand['id']}/resolve",
            json={"action": "merge", "canonical_job_id": job_a_id, "note": "Keep best record"},
        )
        assert res.status_code == 200, res.text
        merge_data = res.json()
        assert merge_data["swapped_survivor"] is True
        assert merge_data["survivor_job_id"] == job_b_id
        assert merge_data["merged_job_id"] == job_a_id
        assert merge_data["moved_records"]["job_sources"] >= 1

        # Verify deleted job_a_id returns 404, survivor keeps sources + skills union + application events intact
        assert client.get(f"/api/v1/jobs/{job_a_id}").status_code == 404
        survivor = client.get(f"/api/v1/jobs/{job_b_id}").json()
        assert len(survivor["sources"]) >= 2
        assert {"Python", "FastAPI", "Docker"}.issubset(set(survivor["extracted_skills"]))
        events = client.get(f"/api/v1/applications/{app_b_id}/events").json()
        assert [e["new_state"] for e in events] == ["applied", "shortlisted"]

        # Decision log must hold immutable merge provenance
        logs = client.get("/api/v1/dedup/decisions").json()
        assert len(logs) == 1
        assert logs[0]["action"] == "merged"
        assert logs[0]["merged_job_snapshot"]["id"] == job_a_id

        # Now create Job C with its OWN application -> attempt direct merge B <-> C -> MUST block 409!
        r_c = client.post(
            "/api/v1/jobs",
            json={
                "title": "Platform Engineer",
                "company_name": "ForestCraft",
                "canonical_url": "https://himalayas.app/jobs/forestcraft/platform-3",
                "location": "Bengaluru",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "jd_raw_text": shared_jd,
                "import_method": "manual_paste",
                "allow_duplicate": True,
            },
        )
        job_c_id = r_c.json()["id"]
        app_c_resp = client.post(
            "/api/v1/applications",
            json={"job_id": job_c_id, "initial_status": "applied"},
        )
        assert app_c_resp.status_code == 201

        conflict = client.post(
            "/api/v1/dedup/merge",
            json={"canonical_job_id": job_b_id, "duplicate_job_id": job_c_id},
        )
        assert conflict.status_code == 409

        # Rescan -> resolve B & C as kept_separate -> subsequent scans MUST NOT re-flag them
        scan2 = client.post("/api/v1/dedup/scan", json={}).json()
        pair_bc = next(
            c for c in scan2["candidates"] if {c["job_a_id"], c["job_b_id"]} == {job_b_id, job_c_id}
        )
        keep_sep = client.post(
            f"/api/v1/dedup/candidates/{pair_bc['id']}/resolve",
            json={"action": "keep_separate", "note": "Distinct hiring teams"},
        )
        assert keep_sep.status_code == 200
        scan3 = client.post("/api/v1/dedup/scan", json={}).json()
        assert scan3["pending_count"] == 0

        with app.state.db.connection() as conn:
            assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
            assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []


def test_part9_full_integrated_batch2_18_step_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Part 9 Integrated E2E Test: ATS + Free Feeds + CSV + Dedup + Core Pipeline + FTS5 + Analytics."""
    shared_cross_jd = (
        "Join ForestCraft Systems to build Python microservices with FastAPI, SQLite, "
        "Docker containers, and real-time analytics workflows for global developer teams."
    )
    senior_jd = (
        "Senior Staff Backend Architect at ForestCraft Systems leading multi-region "
        "cloud architecture with Kubernetes, Go, and 8+ years systems leadership."
    )

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        # Step 3: Greenhouse ATS board for ForestCraft
        if "boards-api.greenhouse.io/v1/boards/forestcraft/jobs" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 40401,
                            "internal_job_id": 9001,
                            "title": "Backend Engineer (FastAPI)",
                            "absolute_url": "https://boards.greenhouse.io/forestcraft/jobs/40401",
                            "location": {"name": "Bengaluru, India"},
                            "departments": [{"name": "Engineering"}],
                            "offices": [{"name": "Bengaluru"}],
                            "content": f"<p>{shared_cross_jd}</p><p>Requisition ID: REQ-404</p>",
                            "updated_at": "2026-12-01T10:00:00Z",
                        },
                        {
                            "id": 40402,
                            "internal_job_id": 9002,
                            "title": "Senior Staff Backend Architect",
                            "absolute_url": "https://boards.greenhouse.io/forestcraft/jobs/40402",
                            "location": {"name": "Bengaluru, India"},
                            "departments": [{"name": "Architecture"}],
                            "offices": [{"name": "Bengaluru"}],
                            "content": f"<p>{senior_jd}</p><p>Requisition ID: REQ-9002</p>",
                            "updated_at": "2026-12-01T10:00:00Z",
                        },
                    ]
                },
            )
        # Step 5: Remotive feed
        if "remotive.com/api/remote-jobs" in url:
            return httpx.Response(
                200,
                json={
                    "job-count": 1,
                    "jobs": [
                        {
                            "id": 77101,
                            "url": "https://remotive.com/remote-jobs/software-dev/cloud-data-eng-77101",
                            "title": "Cloud Data Engineer",
                            "company_name": "DataPine Labs",
                            "category": "Software Development",
                            "tags": ["Python", "SQL", "Docker"],
                            "job_type": "full_time",
                            "publication_date": "2026-12-01T08:00:00",
                            "candidate_required_location": "Worldwide",
                            "salary": "USD 60000 - 80000",
                            "description": "<p>Build Python and SQL data pipelines remotely.</p>",
                        }
                    ],
                },
            )
        # Step 6: Himalayas feed (1 exact-link duplicate of Greenhouse #40401 + 1 distinct ambiguity candidate)
        if "himalayas.app/jobs/api" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": "him-exact-404",
                            "title": "Backend Engineer (FastAPI)",
                            "companyName": "ForestCraft",
                            "companySlug": "forestcraft",
                            "applicationLink": "https://boards.greenhouse.io/forestcraft/jobs/40401?utm_source=himalayas",
                            "locationRestrictions": ["India", "Remote"],
                            "employmentType": "Full Time",
                            "seniority": ["Mid-level"],
                            "categories": ["Backend"],
                            "minSalary": 1800000,
                            "maxSalary": 2400000,
                            "currency": "INR",
                            "pubDate": "2026-12-01T12:00:00Z",
                            "description": f"<p>{shared_cross_jd}</p>",
                        },
                        {
                            "id": "him-ambig-555",
                            "title": "Software Engineer - Backend Services",
                            "companyName": "ForestCraft Systems",
                            "companySlug": "forestcraft",
                            "applicationLink": "https://himalayas.app/companies/forestcraft/jobs/swe-backend-555",
                            "locationRestrictions": ["Bengaluru"],
                            "employmentType": "Full Time",
                            "pubDate": "2026-12-02T08:00:00Z",
                            "description": f"<p>{shared_cross_jd} Additional API reliability tasks.</p>",
                        },
                    ],
                    "totalCount": 2,
                    "offset": 0,
                    "limit": 20,
                },
            )
        # Step 7: Jobicy keyless public Jobs API
        if "jobicy.com/api/jobs" in url:
            return httpx.Response(
                200,
                json={
                    "jobs": [
                        {
                            "id": 8801,
                            "url": "https://jobicy.com/jobs/python-dev-8801",
                            "jobTitle": "Python Automation Engineer",
                            "companyName": "AutomateGrid",
                            "jobGeo": "India, APAC",
                            "jobType": ["Full-Time"],
                            "jobLevel": "Midweight",
                            "pubDate": "2026-12-01 09:00:00",
                            "jobDescription": "<p>Develop Python automation APIs and FastAPI workers.</p>",
                        }
                    ],
                    "hasMore": False,
                },
            )
        raise AssertionError(f"Unexpected HTTP call during mocked Batch 2 E2E test: {url}")

    transport = httpx.MockTransport(_mock_handler)
    orig_client = httpx.Client

    def _patched_client(*args: Any, **kwargs: Any) -> httpx.Client:
        if "app" in kwargs or str(kwargs.get("base_url", "")).startswith("http://testserver"):
            return orig_client(*args, **kwargs)
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", _patched_client)

    # Include sensitive config secrets ONLY to prove Step 17 masks them everywhere cleanly
    app, client = _make_app(
        tmp_path,
        himalayas_api_key="super_secret_himalayas_token_12345",
        adzuna_app_id="secret_adzuna_app_id_999",
        adzuna_app_key="secret_adzuna_app_key_999",
    )

    with client:
        # Step 1: Health + DB schema check (16 migrations applied cleanly)
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert health.json()["database"]["migrations_applied"] >= 16

        # Step 2: Candidate profile + education + L0-L5 skills + verified evidence
        prof = client.put(
            "/api/v1/profile",
            json={
                "full_name": "Vansh Kumar",
                "current_city": "Bengaluru",
                "preferred_locations": ["Bengaluru", "Remote"],
                "relocation_preference": "open",
                "target_roles": ["Backend Engineer", "Applied AI Engineer"],
                "graduation_year": 2026,
                "degree": "B.Tech",
                "branch": "Computer Science",
                "cgpa": 8.6,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
            },
        )
        assert prof.status_code == 200
        edu = client.post(
            "/api/v1/profile/education",
            json={
                "institution": "ABC Institute of Technology",
                "degree": "B.Tech",
                "branch": "CSE",
                "start_year": 2022,
                "end_year": 2026,
                "status": "completed",
                "score_type": "cgpa",
                "score_value": 8.6,
                "score_scale": 10.0,
            },
        )
        assert edu.status_code == 201
        for sk_name, lvl in [("Python", "L4"), ("FastAPI", "L3"), ("Docker", "L3")]:
            sk = client.post(
                "/api/v1/skills",
                json={"display_name": sk_name, "category": "language" if sk_name == "Python" else "framework", "proficiency_level": lvl},
            )
            assert sk.status_code == 201
            sk_id = sk.json()["id"]
            ev = client.post(
                f"/api/v1/skills/{sk_id}/evidence",
                json={
                    "evidence_type": "project",
                    "title": f"{sk_name} Production Service",
                    "reference_url_or_path": f"https://github.com/example/{sk_name.lower()}-service",
                    "verification_status": "verified",
                },
            )
            assert ev.status_code == 201

        # Step 3: Register Greenhouse ATS board for ForestCraft & sync 2 roles
        comp = client.post(
            "/api/v1/companies",
            json={"name": "ForestCraft", "hq_location": "Bengaluru, India", "priority": "high"},
        )
        assert comp.status_code == 201
        comp_id = comp.json()["id"]
        ats_src = client.post(
            "/api/v1/ats/sources",
            json={
                "company_id": comp_id,
                "provider": "greenhouse",
                "board_url_or_token": "forestcraft",
            },
        )
        assert ats_src.status_code == 201
        ats_src_id = ats_src.json()["id"]
        ats_sync = client.post(
            f"/api/v1/ats/sources/{ats_src_id}/sync",
            json={"import_all": True},
        )
        assert ats_sync.status_code == 200
        assert ats_sync.json()["run"]["new_count"] == 2
        gh_job_id = ats_sync.json()["items"][0]["job_id"]
        senior_job_id = ats_sync.json()["items"][1]["job_id"]

        # Step 4: Verify feed connector readiness (the_muse=blocked, adzuna_in disabled by default even when keys exist)
        feeds = {s["provider"]: s for s in client.get("/api/v1/feeds/sources").json()}
        assert feeds["the_muse"]["availability_status"] == "blocked"
        assert feeds["the_muse"]["enabled"] is False
        assert feeds["adzuna_in"]["credentials_configured"] is True
        assert feeds["adzuna_in"]["enabled"] is False

        # Enable remotive, himalayas, jobicy explicitly
        for prov in ("remotive", "himalayas", "jobicy"):
            en = client.patch(f"/api/v1/feeds/sources/{feeds[prov]['id']}", json={"enabled": True})
            assert en.status_code == 200

        # Step 5: Sync Remotive
        rem_sync = client.post(
            f"/api/v1/feeds/sources/{feeds['remotive']['id']}/sync",
            json={"import_all": True, "query": {"keyword": "Python"}},
        )
        assert rem_sync.status_code == 200
        assert rem_sync.json()["run"]["new_count"] == 1
        rem_job_id = rem_sync.json()["items"][0]["job_id"]
        rem_detail = client.get(f"/api/v1/jobs/{rem_job_id}").json()
        assert rem_detail["source_links"][0]["attribution_text"] == "Remotive"

        # Step 6: Sync Himalayas with auto_link_exact=True & allow_duplicate for cross-source ambiguous test
        him_sync = client.post(
            f"/api/v1/feeds/sources/{feeds['himalayas']['id']}/sync",
            json={
                "import_all": True,
                "auto_link_exact": True,
                "allow_all_duplicates": True,
                "query": {"keyword": "Backend"},
            },
        )
        assert him_sync.status_code == 200
        him_items = {it["external_job_id"]: it for it in him_sync.json()["items"]}
        # Exact Greenhouse URL match auto-linked onto existing gh_job_id without creating a duplicate job!
        assert him_items["him-exact-404"]["outcome"] == "auto_linked"
        assert him_items["him-exact-404"]["job_id"] == gh_job_id
        gh_after_link = client.get(f"/api/v1/jobs/{gh_job_id}").json()
        assert "himalayas" in gh_after_link["source_providers"]
        assert "ats_greenhouse" in gh_after_link["source_providers"]

        # Step 7: Sync Jobicy keyless public API
        jobicy_sync = client.post(
            f"/api/v1/feeds/sources/{feeds['jobicy']['id']}/sync",
            json={"import_all": True, "query": {"keyword": "Python"}},
        )
        assert jobicy_sync.status_code == 200
        assert jobicy_sync.json()["run"]["new_count"] == 1

        # Step 8: Bulk CSV import with UTF-8 BOM + valid INR salary row + invalid row + formula safety
        csv_text = (
            "company,title,location,salary,apply_url,description\r\n"
            '"CloudMint","Backend Engineer","Bengaluru","INR 18-24 LPA","https://cloudmint.example.com/jobs/1","Build FastAPI services with Python and Docker."\r\n'
            '"=CMD()","Role Missing URL","","INR 12 LPA","not-valid-url","Invalid row skipped safely."\r\n'
        )
        b64_csv = base64.b64encode(b"\xef\xbb\xbf" + csv_text.encode("utf-8")).decode("ascii")
        csv_prev = client.post(
            "/api/v1/jobs/import/csv/preview",
            json={"filename": "batch2.csv", "csv_base64": b64_csv},
        )
        assert csv_prev.status_code == 200
        batch_id = csv_prev.json()["batch_id"]
        assert csv_prev.json()["valid_rows"] == 1
        assert csv_prev.json()["invalid_rows"] == 1
        csv_commit = client.post(
            f"/api/v1/jobs/import/csv/{batch_id}/commit",
            json={"import_selected_only": False},
        )
        assert csv_commit.status_code == 200
        assert csv_commit.json()["imported_count"] == 1
        csv_job_id = csv_commit.json()["rows"][0]["imported_job_id"]
        csv_detail = client.get(f"/api/v1/jobs/{csv_job_id}").json()
        assert csv_detail["salary_min"] == 1800000.0
        assert csv_detail["salary_max"] == 2400000.0
        summary_csv = client.get(f"/api/v1/jobs/import/csv/{batch_id}/summary.csv")
        assert summary_csv.status_code == 200
        assert "'=CMD()" in summary_csv.text

        # Step 9: Manually paste & save one overlapping Backend role at ForestCraft (with allow_duplicate=True)
        man_job = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Engineer (FastAPI)",
                "company_name": "ForestCraft",
                "canonical_url": "https://forestcraft.example.com/manual-copy-backend",
                "location": "Bengaluru, India",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "extracted_skills": ["Python", "FastAPI", "SQLite"],
                "jd_raw_text": shared_cross_jd,
                "import_method": "manual_paste",
                "allow_duplicate": True,
            },
        )
        assert man_job.status_code == 201
        man_job_id = man_job.json()["id"]

        # Step 10: Verify source_provider filter in /api/v1/jobs/browse
        rem_browse = client.get("/api/v1/jobs/browse?source_provider=remotive").json()
        assert rem_browse["total"] == 1
        assert rem_browse["items"][0]["id"] == rem_job_id
        csv_browse = client.get("/api/v1/jobs/browse?source_provider=csv_import").json()
        assert csv_browse["total"] == 1
        assert csv_browse["items"][0]["id"] == csv_job_id

        # Step 11: Run multi-signal scan & verify Senior Staff Architect is NOT flagged as duplicate of Backend Engineer
        scan_resp = client.post("/api/v1/dedup/scan", json={})
        assert scan_resp.status_code == 200
        cands = scan_resp.json()["candidates"]
        assert any({c["job_a_id"], c["job_b_id"]} == {gh_job_id, man_job_id} for c in cands)
        assert not any(
            senior_job_id in {c["job_a_id"], c["job_b_id"]} and gh_job_id in {c["job_a_id"], c["job_b_id"]}
            for c in cands
        )

        # Step 12: Merge manual duplicate into Greenhouse+Himalayas survivor & verify audit log
        pair = next(c for c in cands if {c["job_a_id"], c["job_b_id"]} == {gh_job_id, man_job_id})
        total_jobs_before = client.get("/api/v1/jobs/browse").json()["total"]
        merge_res = client.post(
            f"/api/v1/dedup/candidates/{pair['id']}/resolve",
            json={"action": "merge", "canonical_job_id": gh_job_id, "note": "Consolidated multi-source"},
        )
        assert merge_res.status_code == 200
        total_jobs_after = client.get("/api/v1/jobs/browse").json()["total"]
        assert total_jobs_after == total_jobs_before - 1
        decisions = client.get("/api/v1/dedup/decisions").json()
        actions_logged = {d["action"] for d in decisions}
        assert {"auto_linked", "merged"}.issubset(actions_logged)

        # Step 13: Extract requirements, run eligibility check, and evaluate fit score on surviving job
        assert client.post(f"/api/v1/jobs/{gh_job_id}/requirements/extract").status_code == 200
        elig = client.post(f"/api/v1/jobs/{gh_job_id}/eligibility/evaluate")
        assert elig.status_code == 200
        fit = client.post(f"/api/v1/jobs/{gh_job_id}/fit/evaluate")
        assert fit.status_code == 200
        assert fit.json()["fit_score"] > 0

        # Step 14: Create application & transition state on surviving merged job
        created_app = client.post(
            "/api/v1/applications",
            json={"job_id": gh_job_id, "initial_status": "shortlisted"},
        )
        assert created_app.status_code == 201
        app_id = created_app.json()["id"]
        assert (
            client.post(
                f"/api/v1/applications/{app_id}/transition",
                json={"to_status": "applied", "notes": "Applied via Greenhouse"},
            ).status_code
            == 200
        )

        # Step 15: Global FTS5 search finds surviving job and never returns merged/deleted ID
        search_res = client.get("/api/v1/search?q=ForestCraft&types=jobs").json()
        job_group = next(g for g in search_res["groups"] if g["entity_type"] == "jobs")
        returned_job_ids = {hit["id"] for hit in job_group["results"]}
        assert gh_job_id in returned_job_ids
        assert man_job_id not in returned_job_ids

        # Step 16: Analytics overview reflects accurate KPIs & funnel after merge
        overview = client.get("/api/v1/analytics/overview").json()
        assert overview["kpis"]["jobs"]["total_jobs"] == total_jobs_after
        assert overview["kpis"]["applications"]["total_applications"] == 1

        # Step 17: Verify secret masking across /api/v1/settings and feeds endpoint
        settings_text = client.get("/api/v1/settings").text
        feeds_text = client.get("/api/v1/feeds/sources").text
        for secret_val in (
            "super_secret_himalayas_token_12345",
            "secret_adzuna_app_id_999",
            "secret_adzuna_app_key_999",
        ):
            assert secret_val not in settings_text
            assert secret_val not in feeds_text

        # Step 18: SQLite integrity + FK checks clean
        with app.state.db.connection() as conn:
            assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
            assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
