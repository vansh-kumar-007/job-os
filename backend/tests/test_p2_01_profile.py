"""Tests for P2.01: Candidate Profile and Education CRUD + persistence."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_app(data_dir: Path):
    settings = Settings(jobos_data_dir=data_dir, jobos_env="test")
    return create_app(settings, enable_file_logging=False, init_db=True, init_vault=False)


def test_profile_empty_state_and_upsert_persistence(tmp_path: Path) -> None:
    data_dir = tmp_path / "vault"
    app = _make_app(data_dir)

    with TestClient(app) as client:
        r_init = client.get("/api/v1/profile")
        assert r_init.status_code == 200
        init_body = r_init.json()
        assert init_body["profile"]["is_initialized"] is False
        assert init_body["profile"]["full_name"] == ""
        assert init_body["education"] == []

        payload = {
            "full_name": "Vansh Kumar",
            "email": "candidate@example.com",
            "phone": "+91-9000000000",
            "linkedin_url": "https://linkedin.com/in/example",
            "github_url": "https://github.com/vansh-kumar-007",
            "portfolio_url": "https://example.dev",
            "current_city": "New Delhi",
            "preferred_locations": ["Delhi NCR", "Bengaluru", "Remote"],
            "relocation_preference": "open",
            "target_roles": ["AI/ML Engineer", "Backend Developer"],
            "career_interests": ["Applied AI", "LLM Automation"],
            "preferred_employment_types": ["Full-time", "Internship"],
            "availability": "2027 Graduate",
            "career_summary": "Civil engineering undergraduate pivoting into applied AI and backend systems.",
            "preferred_industries": ["AI Infrastructure", "FinTech"],
            "graduation_year": 2027,
            "degree": "B.Tech",
            "branch": "Civil Engineering",
            "university": "Delhi Technological University (DTU)",
            "cgpa": 8.4,
            "cgpa_scale": 10.0,
            "active_backlogs": 0,
            "work_authorization": "India",
        }
        r_put = client.put("/api/v1/profile", json=payload)
        assert r_put.status_code == 200
        saved = r_put.json()["profile"]
        assert saved["is_initialized"] is True
        assert saved["full_name"] == "Vansh Kumar"
        assert saved["graduation_year"] == 2027
        assert saved["preferred_locations"] == ["Delhi NCR", "Bengaluru", "Remote"]

    # Confirm persistence across fresh app instance
    app2 = _make_app(data_dir)
    with TestClient(app2) as client2:
        r_read = client2.get("/api/v1/profile")
        assert r_read.status_code == 200
        assert r_read.json()["profile"]["university"] == "Delhi Technological University (DTU)"


def test_profile_and_education_validation_errors(tmp_path: Path) -> None:
    app = _make_app(tmp_path / "vault")

    with TestClient(app) as client:
        r_bad_profile = client.put(
            "/api/v1/profile",
            json={
                "full_name": "  ",
                "email": "not-an-email",
                "github_url": "ftp://invalid.example",
                "cgpa": 11.0,
                "cgpa_scale": 10.0,
            },
        )
        assert r_bad_profile.status_code == 422
        assert r_bad_profile.json()["error"]["code"] == "VALIDATION_ERROR"

        r_bad_edu = client.post(
            "/api/v1/profile/education",
            json={
                "institution": "DTU",
                "degree": "B.Tech",
                "start_year": 2027,
                "end_year": 2023,
                "status": "current",
                "score_type": "percentage",
                "score_value": 105.0,
            },
        )
        assert r_bad_edu.status_code == 422


def test_education_crud_and_cascade_persistence(tmp_path: Path) -> None:
    data_dir = tmp_path / "vault"
    app = _make_app(data_dir)

    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/profile/education",
            json={
                "institution": "Delhi Technological University",
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "start_year": 2023,
                "end_year": 2027,
                "status": "current",
                "score_type": "cgpa",
                "score_value": 8.4,
                "score_scale": 10.0,
                "notes": "Software and AI electives",
            },
        )
        assert r1.status_code == 201
        edu1_id = r1.json()["id"]

        r2 = client.post(
            "/api/v1/profile/education",
            json={
                "institution": "Senior Secondary School",
                "degree": "Class XII (CBSE)",
                "branch": "PCM + CS",
                "start_year": 2021,
                "end_year": 2023,
                "status": "completed",
                "score_type": "percentage",
                "score_value": 94.2,
            },
        )
        assert r2.status_code == 201
        edu2_id = r2.json()["id"]

        r_list = client.get("/api/v1/profile/education")
        assert r_list.status_code == 200
        assert len(r_list.json()) == 2

        r_upd = client.put(
            f"/api/v1/profile/education/{edu1_id}",
            json={
                "institution": "Delhi Technological University (DTU)",
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "start_year": 2023,
                "end_year": 2027,
                "status": "current",
                "score_type": "cgpa",
                "score_value": 8.5,
                "score_scale": 10.0,
                "notes": "Updated CGPA",
            },
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["score_value"] == 8.5

        r_del = client.delete(f"/api/v1/profile/education/{edu2_id}")
        assert r_del.status_code == 204

        r_del_missing = client.delete(f"/api/v1/profile/education/{edu2_id}")
        assert r_del_missing.status_code == 404

    app2 = _make_app(data_dir)
    with TestClient(app2) as client2:
        bundle = client2.get("/api/v1/profile").json()
        assert len(bundle["education"]) == 1
        assert bundle["education"][0]["institution"] == "Delhi Technological University (DTU)"
