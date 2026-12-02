"""Tests for P2.02: Skills Matrix (L0-L5), Evidence Linking, and Proficiency History."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    data_dir = tmp_path / "vault_data"
    settings = Settings(jobos_data_dir=data_dir, jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app), app


def test_skill_crud_custom_category_and_dedup(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        empty_resp = client.get("/api/v1/skills")
        assert empty_resp.status_code == 200
        assert empty_resp.json()["skills"] == []
        assert empty_resp.json()["summary"]["total_skills"] == 0

        create_py = client.post(
            "/api/v1/skills",
            json={
                "display_name": "FastAPI",
                "category": "framework",
                "proficiency_level": "L3",
                "experience_months": 14,
                "last_practiced_at": "2026-11-30",
                "is_core_target_skill": True,
                "notes": "Built modular REST backends.",
            },
        )
        assert create_py.status_code == 201
        created = create_py.json()
        assert created["canonical_name"] == "fastapi"
        assert created["verification_state"] == "unverified"
        assert len(created["history"]) == 1
        assert created["history"][0]["new_level"] == "L3"
        assert created["history"][0]["previous_level"] is None

        # Custom category works cleanly
        custom_cat = client.post(
            "/api/v1/skills",
            json={
                "display_name": "RAG Pipelines",
                "category": "Applied LLM Engineering",
                "proficiency_level": "L2",
            },
        )
        assert custom_cat.status_code == 201
        assert custom_cat.json()["category"] == "applied_llm_engineering"

        # Case-insensitive & whitespace duplicate blocked with 409 Conflict
        dup_resp = client.post(
            "/api/v1/skills",
            json={
                "display_name": "  fastapi  ",
                "category": "framework",
                "proficiency_level": "L4",
            },
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["error"]["code"] == "CONFLICT"


def test_evidence_verification_integrity_and_history_audit(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    with client:
        skill = client.post(
            "/api/v1/skills",
            json={
                "display_name": "Python",
                "category": "language",
                "proficiency_level": "L3",
                "is_core_target_skill": True,
            },
        ).json()
        skill_id = skill["id"]

        # Self-declared evidence must stay user_declared, not verified
        declared_resp = client.post(
            f"/api/v1/skills/{skill_id}/evidence",
            json={
                "evidence_type": "coursework",
                "title": "Scripting coursework notes",
                "verification_status": "user_declared",
            },
        )
        assert declared_resp.status_code == 201
        assert declared_resp.json()["verification_state"] == "user_declared"
        declared_ev_id = declared_resp.json()["evidence"][0]["id"]

        # Verified evidence without reference URL/path or excerpt must fail validation
        blank_verified = client.post(
            f"/api/v1/skills/{skill_id}/evidence",
            json={
                "evidence_type": "project",
                "title": "Claimed production API",
                "verification_status": "verified",
            },
        )
        assert blank_verified.status_code == 422

        # Verified evidence with URL upgrades overall verification_state to verified
        verified_resp = client.post(
            f"/api/v1/skills/{skill_id}/evidence",
            json={
                "evidence_type": "project",
                "title": "JOB OS FastAPI Backend",
                "reference_url_or_path": "https://github.com/example/job-os",
                "source_excerpt": "Implemented FastAPI routers and Pydantic schemas.",
                "verification_status": "verified",
                "evidence_date": "2026-12-01",
            },
        )
        assert verified_resp.status_code == 201
        detail = verified_resp.json()
        assert detail["verification_state"] == "verified"
        assert detail["verified_evidence_count"] == 1
        assert detail["user_declared_count"] == 1
        verified_ev_id = next(
            ev["id"] for ev in detail["evidence"] if ev["verification_status"] == "verified"
        )

        # Updating proficiency appends immutable proficiency history
        patch_resp = client.patch(
            f"/api/v1/skills/{skill_id}",
            json={
                "proficiency_level": "L4",
                "change_reason": "Completed full API test suite",
            },
        )
        assert patch_resp.status_code == 200
        patched = patch_resp.json()
        assert patched["proficiency_level"] == "L4"
        assert len(patched["history"]) == 2
        assert patched["history"][0]["previous_level"] == "L3"
        assert patched["history"][0]["new_level"] == "L4"

        # Filtering works cleanly
        filtered = client.get("/api/v1/skills?verification_state=verified&core_only=true")
        assert filtered.status_code == 200
        assert len(filtered.json()["skills"]) == 1

        # Deleting verified evidence degrades verification_state honestly to user_declared
        after_del = client.delete(f"/api/v1/skills/{skill_id}/evidence/{verified_ev_id}")
        assert after_del.status_code == 200
        assert after_del.json()["verification_state"] == "user_declared"

        # Removing remaining evidence leaves it unverified
        after_del2 = client.delete(f"/api/v1/skills/{skill_id}/evidence/{declared_ev_id}")
        assert after_del2.status_code == 200
        assert after_del2.json()["verification_state"] == "unverified"

        # Deleting skill cascades to history and evidence
        del_skill = client.delete(f"/api/v1/skills/{skill_id}")
        assert del_skill.status_code == 204
        with app.state.db.connection() as conn:
            hist_cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM skill_proficiency_history WHERE skill_id = ?;",
                (skill_id,),
            ).fetchone()["c"]
            assert hist_cnt == 0
