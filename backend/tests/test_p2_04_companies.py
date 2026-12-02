"""Tests for P2.04: Company Records, Normalized Dedup, Auto Workspaces, and Section 6 E2E."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    data_dir = tmp_path / "vault_data"
    settings = Settings(jobos_data_dir=data_dir, jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app), app


def test_company_creation_workspace_dedup_and_security(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    data_dir = tmp_path / "vault_data"

    with client:
        # Empty initial list
        assert client.get("/api/v1/companies").json() == []

        # Create primary company -> auto-generates Companies/<Slug>/ and company.json
        resp = client.post(
            "/api/v1/companies",
            json={
                "name": "Acme Robotics, Inc.",
                "website_url": "https://acmerobotics.example.com",
                "industry": "AI & Robotics",
                "hq_location": "Bengaluru",
                "india_locations": ["Bengaluru", "Pune"],
                "priority": "high",
            },
        )
        assert resp.status_code == 201
        company = resp.json()
        cid = company["id"]
        assert company["slug"] == "Acme_Robotics_Inc"
        assert company["workspace_rel_path"] == "Companies/Acme_Robotics_Inc"
        assert company["workspace_status"] == "initialized"
        assert company["company_json_exists"] is True
        assert len(company["workspace_subdirs"]) == 11
        assert all(sd["exists"] is True for sd in company["workspace_subdirs"])

        meta_file = data_dir / "Companies" / "Acme_Robotics_Inc" / "company.json"
        assert meta_file.is_file()
        meta_json = json.loads(meta_file.read_text(encoding="utf-8"))
        assert meta_json["name"] == "Acme Robotics, Inc."
        assert meta_json["priority"] == "high"

        # Case-insensitive & punctuation-normalized duplicate blocked with 409
        dup = client.post(
            "/api/v1/companies",
            json={"name": "  acme   robotics  inc  ", "priority": "medium"},
        )
        assert dup.status_code == 409
        assert dup.json()["error"]["code"] == "CONFLICT"

        # Similar name raises warning conflict unless allow_similar_duplicate=True
        sim = client.post("/api/v1/companies", json={"name": "Acme Robotics"})
        assert sim.status_code == 409

        # Unsafe/reserved names rejected before disk write
        assert client.post("/api/v1/companies", json={"name": "CON"}).status_code == 400
        assert client.post("/api/v1/companies", json={"name": "../escape"}).status_code == 403
        assert (
            client.post("/api/v1/companies", json={"name": "C:\\Windows\\Sys"}).status_code
            == 403
        )

        # Match lookup finds exact normalized match cleanly
        match_check = client.get("/api/v1/companies/match?name=ACME+ROBOTICS+INC")
        assert match_check.status_code == 200
        assert match_check.json()["exact_match"]["id"] == cid

        # PATCH syncs company.json while preserving workspace folder path
        upd = client.patch(
            f"/api/v1/companies/{cid}",
            json={"company_size": "50-200", "notes": "Target backend/AI team"},
        )
        assert upd.status_code == 200
        assert upd.json()["company_size"] == "50-200"
        updated_meta = json.loads(meta_file.read_text(encoding="utf-8"))
        assert updated_meta["company_size"] == "50-200"


def test_workspace_failure_honest_reporting_and_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, app = _make_client(tmp_path)
    data_dir = tmp_path / "vault_data"

    with client:
        orig_ensure = app.state.vault.ensure_company_workspace

        def _failing_ensure(*args, **kwargs):
            raise OSError("Simulated disk write failure")

        monkeypatch.setattr(app.state.vault, "ensure_company_workspace", _failing_ensure)

        resp = client.post(
            "/api/v1/companies",
            json={"name": "SilverOak Labs", "priority": "medium"},
        )
        assert resp.status_code == 201
        failed_comp = resp.json()
        cid = failed_comp["id"]
        assert failed_comp["workspace_status"] == "failed"
        assert "Simulated disk write failure" in (failed_comp["workspace_error"] or "")
        assert failed_comp["company_json_exists"] is False
        assert not (data_dir / "Companies" / "SilverOak_Labs").exists()

        # Save a job linked to this failed-workspace company
        job_resp = client.post(
            "/api/v1/jobs",
            json={
                "title": "Python Data Engineer",
                "company_name": "SilverOak Labs",
                "company_id": cid,
                "jd_raw_text": "Role: Python Data Engineer at SilverOak Labs using SQL and ETL pipelines.",
                "import_method": "manual_paste",
            },
        )
        assert job_resp.status_code == 201
        job = job_resp.json()
        assert job["company_id"] == cid
        assert job["workspace_jd_path"] is None  # Honest: folder didn't exist yet

        # Restore disk capability and recover workspace + pending JD snapshot
        monkeypatch.setattr(app.state.vault, "ensure_company_workspace", orig_ensure)
        recovered = client.post(f"/api/v1/companies/{cid}/workspace/sync")
        assert recovered.status_code == 200
        rec_body = recovered.json()
        assert rec_body["workspace_status"] == "initialized"
        assert rec_body["workspace_error"] is None
        assert rec_body["company_json_exists"] is True
        assert all(sd["exists"] is True for sd in rec_body["workspace_subdirs"])

        job_refreshed = client.get(f"/api/v1/jobs/{job['id']}").json()
        assert job_refreshed["workspace_jd_path"] is not None
        assert (data_dir / job_refreshed["workspace_jd_path"]).is_file()


def test_full_section6_end_to_end_career_flow(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    data_dir = tmp_path / "vault_data"

    with client:
        # 1. Save candidate profile & education
        prof = client.put(
            "/api/v1/profile",
            json={
                "full_name": "Candidate Example",
                "current_city": "Delhi NCR",
                "preferred_locations": ["Bengaluru", "Remote"],
                "relocation_preference": "open",
                "target_roles": ["Backend Engineer", "Applied AI Engineer"],
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "cgpa": 8.4,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
            },
        )
        assert prof.status_code == 200
        edu = client.post(
            "/api/v1/profile/education",
            json={
                "institution": "Institute of Engineering",
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "start_year": 2023,
                "end_year": 2027,
                "status": "current",
                "score_type": "cgpa",
                "score_value": 8.4,
                "score_scale": 10.0,
            },
        )
        assert edu.status_code == 201

        # 2. Add skills + verified evidence
        sk = client.post(
            "/api/v1/skills",
            json={
                "display_name": "Python",
                "category": "language",
                "proficiency_level": "L4",
                "is_core_target_skill": True,
            },
        )
        assert sk.status_code == 201
        sk_id = sk.json()["id"]
        ev = client.post(
            f"/api/v1/skills/{sk_id}/evidence",
            json={
                "evidence_type": "project",
                "title": "JOB OS Backend Engine",
                "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os",
                "verification_status": "verified",
            },
        )
        assert ev.status_code == 201
        assert ev.json()["verification_state"] == "verified"

        # 3. Parse pasted JD & save job -> auto-creates company + workspace + JD snapshot
        raw_jd = (
            "Role: Backend API Developer\n"
            "Company: Verdant Stack\n"
            "Location: Bengaluru (Hybrid)\n"
            "Requirements:\n"
            "- Build FastAPI services in Python with SQLite and Docker.\n"
        )
        preview = client.post("/api/v1/jobs/import/parse", json={"jd_raw_text": raw_jd})
        assert preview.status_code == 200
        draft = preview.json()["draft"]

        saved_job1 = client.post(
            "/api/v1/jobs",
            json={
                "title": draft["title"],
                "company_name": draft["company_name"],
                "location": draft["location"],
                "work_mode": draft["work_mode"],
                "employment_type": "full_time",
                "salary_disclosed": False,
                "extracted_skills": draft["extracted_skills"],
                "jd_raw_text": raw_jd,
                "import_method": "manual_paste",
            },
        )
        assert saved_job1.status_code == 201
        j1 = saved_job1.json()
        assert j1["company_id"] is not None
        assert j1["workspace_jd_path"].startswith("Companies/Verdant_Stack/01_Job_Description/")
        assert (data_dir / j1["workspace_jd_path"]).is_file()

        # 4. Save a second job using punctuation variant "verdant stack." -> reuses SAME company & workspace!
        raw_jd2 = (
            "Role: ML Platform Intern\n"
            "Company: verdant stack.\n"
            "Location: Remote\n"
            "Build Python and PyTorch pipelines.\n"
        )
        saved_job2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "ML Platform Intern",
                "company_name": "verdant stack.",
                "location": "Remote",
                "work_mode": "remote",
                "employment_type": "internship",
                "salary_disclosed": False,
                "jd_raw_text": raw_jd2,
                "import_method": "manual_paste",
            },
        )
        assert saved_job2.status_code == 201
        j2 = saved_job2.json()
        assert j2["company_id"] == j1["company_id"]

        # Verify Company detail lists 2 jobs and 2 files in 01_Job_Description
        comp_detail = client.get(f"/api/v1/companies/{j1['company_id']}").json()
        assert comp_detail["linked_job_count"] == 2
        assert len(comp_detail["linked_jobs"]) == 2
        jd_dir = next(
            sd for sd in comp_detail["workspace_subdirs"] if sd["name"] == "01_Job_Description"
        )
        assert jd_dir["file_count"] == 2
