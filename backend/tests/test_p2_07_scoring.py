"""Tests for P2.07: Explainable Job-Fit Scoring Formula, Coverage, and Eligibility Separation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app)


def test_deterministic_fit_formula_math_reproducibility_and_evidence_effect(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Fit Tester",
                "current_city": "Bengaluru",
                "preferred_locations": ["Bengaluru"],
                "relocation_preference": "open",
                "target_roles": ["Machine Learning Engineer", "Backend Engineer"],
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "cgpa": 8.3,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
            },
        )
        py = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L4"},
        ).json()
        sql = client.post(
            "/api/v1/skills",
            json={"display_name": "SQL", "category": "database", "proficiency_level": "L3"},
        ).json()
        # Verify Python evidence, leave SQL unverified initially
        client.post(
            f"/api/v1/skills/{py['id']}/evidence",
            json={
                "evidence_type": "project",
                "title": "ML API Project",
                "reference_url_or_path": "https://github.com/example/ml-api",
                "verification_status": "verified",
            },
        )

        job_id = client.post(
            "/api/v1/jobs",
            json={
                "title": "Junior Machine Learning Engineer",
                "company_name": "MetricLabs",
                "location": "Bengaluru",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "jd_raw_text": (
                    "Requirements:\n"
                    "- Python and SQL required.\n"
                    "- B.Tech required; All branches eligible.\n"
                    "- Graduating batch 2027, minimum CGPA 7.0/10.0, zero active backlogs.\n"
                    "- Freshers eligible.\n"
                    "Preferred:\n"
                    "- Docker and PyTorch preferred.\n"
                ),
                "import_method": "manual_paste",
            },
        ).json()["id"]

        run1 = client.post(f"/api/v1/jobs/{job_id}/fit/evaluate")
        assert run1.status_code == 200
        fit1 = run1.json()

        run2 = client.post(f"/api/v1/jobs/{job_id}/fit/evaluate")
        fit2 = run2.json()

        assert fit1["formula_version"] == "fit_v1.0"
        assert fit1["fit_score"] == fit2["fit_score"]
        assert fit1["data_confidence_pct"] == fit2["data_confidence_pct"] == 100.0
        assert 0.0 <= fit1["fit_score"] <= 100.0

        # Exact mathematical sum check
        norm_sum = round(sum(f["normalized_contribution"] for f in fit1["factors"]), 1)
        assert abs(norm_sum - fit1["fit_score"]) <= 0.2

        by_key = {f["factor_key"]: f for f in fit1["factors"]}
        assert by_key["mandatory_skills"]["actual_match_ratio"] == 1.0
        assert by_key["preferred_skills"]["actual_match_ratio"] == 0.0
        assert by_key["preferred_skills"]["polarity"] == "negative"
        assert by_key["target_role_alignment"]["actual_match_ratio"] == 1.0
        ev_before = by_key["evidence_strength"]["earned_points"]

        # Adding verified evidence for SQL increases evidence_strength deterministically
        client.post(
            f"/api/v1/skills/{sql['id']}/evidence",
            json={
                "evidence_type": "certification",
                "title": "SQL Verified Cert",
                "reference_url_or_path": "https://example.com/cert",
                "verification_status": "verified",
            },
        )
        fit3 = client.post(f"/api/v1/jobs/{job_id}/fit/evaluate").json()
        by_key3 = {f["factor_key"]: f for f in fit3["factors"]}
        assert by_key3["evidence_strength"]["earned_points"] > ev_before
        assert fit3["fit_score"] > fit1["fit_score"]


def test_unknown_factor_normalization_and_ineligible_separation(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Candidate has 100% matching technical skills (Python) EXCEPT branch fails CS/IT restriction!
        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Civil Candidate",
                "graduation_year": 2027,
                "degree": "B.Tech",
                "branch": "Civil Engineering",
                "cgpa": 9.0,
                "cgpa_scale": 10.0,
                "active_backlogs": 0,
            },
        )
        py = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L5"},
        ).json()
        client.post(
            f"/api/v1/skills/{py['id']}/evidence",
            json={
                "evidence_type": "project",
                "title": "Repo",
                "reference_url_or_path": "https://github.com/example/py",
                "verification_status": "verified",
            },
        )

        # Notice: no target_roles, no preferred skills, no experience bounds -> unknown coverage < 100%
        job_id = client.post(
            "/api/v1/jobs",
            json={
                "title": "Core Python Developer",
                "company_name": "StrictGate Corp",
                "location": "Mumbai",
                "work_mode": "onsite",
                "employment_type": "full_time",
                "jd_raw_text": (
                    "Requirements:\n"
                    "- Python required.\n"
                    "- CS/IT branch strictly required.\n"
                ),
                "import_method": "manual_paste",
            },
        ).json()["id"]

        fit = client.post(f"/api/v1/jobs/{job_id}/fit/evaluate").json()
        # Unknown factors omitted cleanly -> data confidence < 100%, yet high skill alignment on known weight
        assert fit["data_confidence_pct"] < 100.0
        assert fit["fit_score"] >= 80.0
        # Crucial rule: High fit score NEVER hides or overrides definite ineligibility!
        assert fit["eligibility_status_snapshot"] == "ineligible"
        assert fit["priority_recommendation"] == "low_priority"
        assert "does not guarantee an interview" in fit["disclaimer_note"]

        # Verify bundle history stores evaluation snapshots
        bundle = client.get(f"/api/v1/jobs/{job_id}/fit").json()
        assert bundle["latest"]["id"] == fit["id"]
        assert len(bundle["history"]) == 1
