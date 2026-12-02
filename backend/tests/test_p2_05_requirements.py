"""Tests for P2.05: Structured Job Requirements Extraction, Provenance, and CRUD."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app)


def test_extract_separates_mandatory_preferred_educational_experience_and_missing(
    tmp_path: Path,
) -> None:
    raw_jd = (
        "Role: Junior Machine Learning Engineer\n"
        "Company: Aurora Neural Labs\n"
        "Location: Bengaluru\n\n"
        "Requirements:\n"
        "- Strong Python and SQL skills.\n"
        "- Machine Learning fundamentals.\n"
        "- B.Tech degree required; CS/IT or related engineering discipline.\n"
        "- Graduating batch 2027 eligible with minimum CGPA 7.0/10.0 and zero active backlogs.\n"
        "- Freshers eligible (0-2 years experience).\n\n"
        "Preferred:\n"
        "- Experience with PyTorch, FastAPI, Docker, AWS, and RAG LLMs preferred.\n"
    )
    with _make_client(tmp_path) as client:
        # Seed Skills Matrix so Python auto-links cleanly
        py_skill = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L4"},
        ).json()

        saved = client.post(
            "/api/v1/jobs",
            json={
                "title": "Junior Machine Learning Engineer",
                "company_name": "Aurora Neural Labs",
                "location": "Bengaluru",
                "work_mode": "hybrid",
                "employment_type": "full_time",
                "salary_disclosed": False,
                "jd_raw_text": raw_jd,
                "import_method": "manual_paste",
            },
        )
        assert saved.status_code == 201
        job_id = saved.json()["id"]

        bundle = client.get(f"/api/v1/jobs/{job_id}/requirements")
        assert bundle.status_code == 200
        data = bundle.json()
        reqs = data["requirements"]
        by_key = {(r["subcategory"], r["normalized_key"]): r for r in reqs}

        # Mandatory skills & skill link
        assert by_key[("language", "python")]["classification"] == "mandatory"
        assert by_key[("language", "python")]["matched_skill_id"] == py_skill["id"]
        assert by_key[("database", "sql")]["classification"] == "mandatory"
        assert by_key[("ai_ml", "machine learning")]["classification"] == "mandatory"

        # Preferred items MUST NOT be marked mandatory
        assert by_key[("library", "pytorch")]["classification"] == "preferred"
        assert by_key[("framework", "fastapi")]["classification"] == "preferred"
        assert by_key[("tool", "docker")]["classification"] == "preferred"
        assert by_key[("cloud", "aws")]["classification"] == "preferred"

        # Educational & Experience parsing + provenance + ambiguity flagging
        assert by_key[("degree", "degree")]["classification"] == "mandatory"
        assert by_key[("branch", "branch")]["classification"] == "needs_review"  # "CS/IT or related"
        assert by_key[("graduation_year", "graduation_year")]["value_text"] == "2027"
        cgpa_req = by_key[("min_cgpa", "min_cgpa")]
        assert cgpa_req["value_numeric"] == 7.0
        assert cgpa_req["value_unit_or_scale"] == "10.0"
        assert by_key[("backlog_policy", "backlog_policy")]["classification"] == "mandatory"
        assert by_key[("fresher_eligibility", "fresher_eligibility")]["classification"] == "mandatory"
        assert by_key[("min_yoe", "min_yoe")]["value_numeric"] == 0.0
        assert by_key[("max_yoe", "max_yoe")]["value_numeric"] == 2.0

        # Provenance retained
        assert by_key[("language", "python")]["source_excerpt"] is not None
        assert by_key[("library", "pytorch")]["source_section"] == "preferred"

        # Missing university policy must not be fabricated
        assert not any(r["subcategory"] == "university" for r in reqs)


def test_missing_cgpa_scale_not_fabricated_and_manual_edits_preserve_jd(
    tmp_path: Path,
) -> None:
    raw_jd = (
        "Role: Software Engineer\n"
        "Requirements:\n"
        "- Minimum CGPA: 7.5\n"
        "- Python programming.\n"
    )
    with _make_client(tmp_path) as client:
        saved = client.post(
            "/api/v1/jobs",
            json={
                "title": "Software Engineer",
                "company_name": "ScaleCheck Tech",
                "jd_raw_text": raw_jd,
                "import_method": "manual_paste",
            },
        ).json()
        job_id = saved["id"]

        reqs = client.get(f"/api/v1/jobs/{job_id}/requirements").json()["requirements"]
        cgpa_req = next(r for r in reqs if r["subcategory"] == "min_cgpa")
        assert cgpa_req["value_numeric"] == 7.5
        assert cgpa_req["value_unit_or_scale"] is None  # Never fabricated!

        # Edit, confirm, and reclassify an extracted requirement
        patch_resp = client.patch(
            f"/api/v1/jobs/{job_id}/requirements/{cgpa_req['id']}",
            json={
                "value_unit_or_scale": "10.0",
                "display_label": "Minimum CGPA: 7.5 / 10.0 (verified)",
                "classification": "preferred",
                "user_confirmed": True,
                "notes": "Confirmed via campus placement brochure.",
            },
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["user_confirmed"] is True
        assert patch_resp.json()["classification"] == "preferred"

        # Add manual requirement + delete another requirement
        add_resp = client.post(
            f"/api/v1/jobs/{job_id}/requirements",
            json={
                "category_group": "other",
                "subcategory": "communication",
                "classification": "mandatory",
                "display_label": "Strong written technical documentation",
                "source_excerpt": "Recruiter phone note",
            },
        )
        assert add_resp.status_code == 201
        added_id = add_resp.json()["id"]

        # Re-extract unconfirmed does NOT overwrite confirmed edit
        re_ext = client.post(
            f"/api/v1/jobs/{job_id}/requirements/extract",
            json={"replace_unconfirmed": True},
        )
        assert re_ext.status_code == 200
        after_reqs = {r["id"]: r for r in re_ext.json()["requirements"]}
        assert after_reqs[cgpa_req["id"]]["classification"] == "preferred"
        assert after_reqs[cgpa_req["id"]]["value_unit_or_scale"] == "10.0"

        # Delete requirement and confirm original jd_raw_text is untouched
        del_resp = client.delete(f"/api/v1/jobs/{job_id}/requirements/{added_id}")
        assert del_resp.status_code == 204
        job_after = client.get(f"/api/v1/jobs/{job_id}").json()
        assert job_after["jd_raw_text"] == raw_jd.strip()
