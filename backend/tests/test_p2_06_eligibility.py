"""Tests for P2.06: Deterministic Eligibility Checker Rules, Ambiguity, and History."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app)


def _seed_profile(client: TestClient, **overrides) -> None:
    payload = {
        "full_name": "Candidate Example",
        "current_city": "Bengaluru",
        "preferred_locations": ["Bengaluru", "Remote"],
        "relocation_preference": "open",
        "target_roles": ["Backend Engineer"],
        "graduation_year": 2027,
        "degree": "B.Tech",
        "branch": "Civil Engineering",
        "cgpa": 8.2,
        "cgpa_scale": 10.0,
        "active_backlogs": 0,
        **overrides,
    }
    resp = client.put("/api/v1/profile", json=payload)
    assert resp.status_code == 200


def _seed_skill(client: TestClient, name: str, level: str = "L4") -> None:
    resp = client.post(
        "/api/v1/skills",
        json={"display_name": name, "category": "language", "proficiency_level": level},
    )
    assert resp.status_code == 201


def _create_job(client: TestClient, jd_raw_text: str, title: str = "Backend Engineer") -> int:
    resp = client.post(
        "/api/v1/jobs",
        json={
            "title": title,
            "company_name": f"Comp {title}",
            "location": "Bengaluru",
            "work_mode": "hybrid",
            "employment_type": "full_time",
            "jd_raw_text": jd_raw_text,
            "import_method": "manual_paste",
            "allow_duplicate": True,
        },
    )
    assert resp.status_code == 201
    return int(resp.json()["id"])


def test_eligible_candidate_and_preferred_missing_does_not_disqualify(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        _seed_profile(client)
        _seed_skill(client, "Python", "L4")
        # Intentionally DO NOT add Docker (preferred)
        job_id = _create_job(
            client,
            (
                "Requirements:\n"
                "- Python required.\n"
                "- B.Tech degree required; All branches eligible.\n"
                "- Graduating batch 2027 with minimum CGPA 7.0/10.0 and zero active backlogs.\n"
                "- Freshers eligible.\n"
                "Preferred:\n"
                "- Docker preferred.\n"
            ),
        )
        # Note: job metadata location defaulted to needs_review; confirm location as preferred/mandatory
        reqs = client.get(f"/api/v1/jobs/{job_id}/requirements").json()["requirements"]
        loc_req = next((r for r in reqs if r["subcategory"] == "location"), None)
        if loc_req:
            client.patch(
                f"/api/v1/jobs/{job_id}/requirements/{loc_req['id']}",
                json={"classification": "mandatory"},
            )

        ev = client.post(f"/api/v1/jobs/{job_id}/eligibility/evaluate")
        assert ev.status_code == 200
        body = ev.json()
        assert body["overall_status"] == "eligible"
        assert body["failed_count"] == 0
        assert body["unknown_count"] == 0
        assert body["passed_count"] >= 5


def test_definite_ineligibility_on_cgpa_and_explicit_cs_it_branch(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        _seed_profile(client, cgpa=6.8, cgpa_scale=10.0, branch="Civil Engineering")
        job_id = _create_job(
            client,
            (
                "Requirements:\n"
                "- B.Tech degree required.\n"
                "- CS/IT branch strictly required.\n"
                "- Minimum CGPA 7.0/10.0.\n"
            ),
            title="Systems Engineer",
        )
        body = client.post(f"/api/v1/jobs/{job_id}/eligibility/evaluate").json()
        assert body["overall_status"] == "ineligible"
        assert body["failed_count"] == 2
        fail_labels = {i["criterion_label"] for i in body["items"] if i["item_status"] == "fail"}
        assert any("CGPA" in lbl for lbl in fail_labels)
        assert any("Branch" in lbl for lbl in fail_labels)


def test_missing_profile_fields_and_scale_ambiguity_stay_unknown_never_fail(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        # Missing degree, missing grad year, missing CGPA
        _seed_profile(client, degree=None, branch=None, graduation_year=None, cgpa=None)
        job_id = _create_job(
            client,
            (
                "Requirements:\n"
                "- B.Tech required.\n"
                "- Graduating batch 2027.\n"
                "- Minimum CGPA 7.0.\n"
                "- SQL required.\n"
            ),
            title="Missing Data Role",
        )
        body = client.post(f"/api/v1/jobs/{job_id}/eligibility/evaluate").json()
        assert body["overall_status"] == "needs_review"
        assert body["failed_count"] == 0  # Critical: missing info NEVER becomes definite fail!
        assert body["unknown_count"] >= 4
        assert "degree" in body["missing_profile_fields"]
        assert "graduation_year" in body["missing_profile_fields"]

        # Branch ambiguity & CGPA scale mismatch (4.0 vs 10.0) also stay unknown
        _seed_profile(client, degree="B.Tech", branch="Civil Engineering", cgpa=3.6, cgpa_scale=4.0)
        _seed_skill(client, "SQL", "L3")
        job_id_2 = _create_job(
            client,
            (
                "Requirements:\n"
                "- CS/IT or related engineering discipline.\n"
                "- Minimum CGPA 7.0/10.0.\n"
                "- 2+ years of experience.\n"
            ),
            title="Ambiguous Role",
        )
        body2 = client.post(f"/api/v1/jobs/{job_id_2}/eligibility/evaluate").json()
        assert body2["overall_status"] == "needs_review"
        assert body2["failed_count"] == 0
        assert any("scale conversion blocked" in r for r in body2["reasons"])


def test_profile_update_marks_history_stale_and_preserves_audit_trail(
    tmp_path: Path,
) -> None:
    with _make_client(tmp_path) as client:
        _seed_profile(client, cgpa=6.5, cgpa_scale=10.0)
        job_id = _create_job(
            client,
            "Requirements:\n- B.Tech required.\n- Minimum CGPA 7.0/10.0.\n",
            title="Tracked Audit Role",
        )
        first = client.post(f"/api/v1/jobs/{job_id}/eligibility/evaluate").json()
        assert first["overall_status"] == "ineligible"

        # Update candidate CGPA above cutoff and ensure first snapshot stays immutable
        _seed_profile(client, cgpa=8.5, cgpa_scale=10.0)
        reqs = client.get(f"/api/v1/jobs/{job_id}/requirements").json()["requirements"]
        loc_req = next((r for r in reqs if r["subcategory"] == "location"), None)
        if loc_req:
            client.delete(f"/api/v1/jobs/{job_id}/requirements/{loc_req['id']}")

        stale_check = client.get(f"/api/v1/jobs/{job_id}/eligibility").json()
        assert stale_check["latest"]["id"] == first["id"]
        assert stale_check["latest"]["is_stale"] is True

        second = client.post(f"/api/v1/jobs/{job_id}/eligibility/evaluate").json()
        assert second["overall_status"] == "eligible"

        full_bundle = client.get(f"/api/v1/jobs/{job_id}/eligibility").json()
        assert len(full_bundle["history"]) == 2
        assert full_bundle["history"][0]["overall_status"] == "eligible"
        assert full_bundle["history"][1]["overall_status"] == "ineligible"
