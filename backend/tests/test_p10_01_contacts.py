"""Tests for Phase 10 P10.01 Contact Manager, Deduplication, Interaction History & Follow-Up Integration."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import create_app


def _make_p10_app(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        tectonic_cache_dir=tmp_path / "tectonic_cache",
        latex_temp_dir=tmp_path / "latex_tmp",
        jobos_env="test",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def test_p10_01_contact_crud_multi_job_dedup_merge_and_audit_preservation(
    tmp_path: Path,
) -> None:
    app, client = _make_p10_app(tmp_path)
    with client:
        # 1. Seed company & two jobs
        comp = client.post(
            "/api/v1/companies",
            json={"name": "Nimbus Data", "industry": "Cloud Data"},
        ).json()
        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Intern",
                "company_name": "Nimbus Data",
                "jd_raw_text": "Build Python FastAPI endpoints and SQL schemas.",
            },
        ).json()
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Junior ML Engineer",
                "company_name": "Nimbus Data",
                "jd_raw_text": "Train and evaluate Python ML models.",
            },
        ).json()

        # 2. Create primary contact cleanly with optional fields blank where omitted
        c1_res = client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Priya Sharma",
                "current_title": "Technical Recruiter",
                "primary_company_id": comp["id"],
                "category": "recruiter",
                "email": "Priya.Sharma@NimbusData.io",
                "linkedin_url": "https://www.linkedin.com/in/Priya-Sharma-Talent/?trk=public",
                "private_notes": "Met via official campus career talk.",
                "initial_opportunities": [{"job_id": j1["id"], "relationship_role": "recruiter"}],
            },
        )
        assert c1_res.status_code == 201
        c1 = c1_res.json()
        assert c1["phone"] is None  # optional field stayed NULL, never fabricated!
        assert c1["relationship_status"] == "new"
        assert len(c1["opportunity_links"]) == 1

        # Link second job to SAME contact (no duplicate contact created!)
        c1_linked = client.post(
            f"/api/v1/contacts/{c1['id']}/opportunities",
            json={"job_id": j2["id"], "relationship_role": "recruiter"},
        ).json()
        assert len(c1_linked["opportunity_links"]) == 2
        assert c1_linked["linked_jobs_count"] == 2

        # 3. Create near-duplicate contact (different URL formatting / email case) -> flagged, NOT silently merged!
        c2 = client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Priya Sharma",
                "category": "recruiter",
                "email": "priya.sharma@nimbusdata.io",
                "linkedin_url": "https://linkedin.com/in/priya-sharma-talent/",
                "phone": "+91-90000-00001",
                "private_notes": "Alternate entry from LinkedIn.",
            },
        ).json()
        assert len(c2["duplicate_candidates"]) == 1
        assert c2["duplicate_candidates"][0]["contact_id"] == c1["id"]

        # Log an interaction on duplicate before merging -> MUST survive merge cleanly!
        client.post(
            f"/api/v1/contacts/{c2['id']}/interactions",
            json={
                "channel": "linkedin_connection",
                "direction": "outgoing",
                "interaction_type": "connection_request",
                "summary": "Sent short LinkedIn intro referencing Backend Intern role.",
            },
        )

        # Log incoming positive email on survivor -> NEVER auto-infers referral_discussed!
        c1_reply = client.post(
            f"/api/v1/contacts/{c1['id']}/interactions",
            json={
                "channel": "email",
                "direction": "incoming",
                "interaction_type": "email_received",
                "summary": "Thanks for reaching out, happy to review your profile next week.",
                "private_notes": "Positive reply.",
                "company_id": comp["id"],
                "job_id": j1["id"],
            },
        ).json()
        assert c1_reply["relationship_status"] == "responded"
        assert c1_reply["relationship_status"] != "referral_discussed"

        # 4. Merge c2 into c1 explicitly -> preserves BOTH interactions, BOTH notes & fills missing phone!
        merged = client.post(
            f"/api/v1/contacts/{c1['id']}/merge",
            json={"duplicate_contact_id": c2["id"], "notes": "Confirmed same person"},
        ).json()
        assert len(merged["interactions"]) == 2
        assert "Alternate entry from LinkedIn." in merged["private_notes"]
        assert "Met via official campus career talk." in merged["private_notes"]
        assert merged["phone"] == "+91-90000-00001"

        # Edit interaction notes -> triggers audit snapshot preserving previous wording!
        first_int_id = merged["interactions"][0]["id"]
        edited = client.patch(
            f"/api/v1/contacts/{c1['id']}/interactions/{first_int_id}/notes",
            json={"private_notes": "Clarified portfolio link was shared.", "reason": "Add detail"},
        ).json()
        ed_int = next(i for i in edited["interactions"] if i["id"] == first_int_id)
        assert ed_int["is_edited"] is True
        assert any(a["action"] == "notes_edited" for a in ed_int["audit_logs"])

        # Removing an opportunity link MUST preserve all historical interactions!
        link_to_remove = edited["opportunity_links"][0]["id"]
        after_unlink = client.delete(
            f"/api/v1/contacts/{c1['id']}/opportunities/{link_to_remove}"
        ).json()
        assert len(after_unlink["interactions"]) == 2

        # DB append-only trigger check on status history
        with sqlite3.connect(app.state.db.db_path) as conn:
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute("DELETE FROM contact_status_history;")


def test_p10_01_dnc_guard_followups_search_pagination_and_distinct_dismiss(
    tmp_path: Path,
) -> None:
    _, client = _make_p10_app(tmp_path)
    with client:
        today_str = date.today().isoformat()
        past_str = (date.today() - timedelta(days=3)).isoformat()
        future_str = (date.today() + timedelta(days=4)).isoformat()

        alice = client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Alice Nair",
                "organization_name": "Vertex AI Labs",
                "category": "alumni",
                "email": "alice@vertexlabs.example",
            },
        ).json()
        bob = client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Bob Kulkarni",
                "organization_name": "Quantum Scale",
                "category": "hiring_manager",
            },
        ).json()
        alice_other = client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Alice Nair",
                "organization_name": "Vertex AI Labs",
                "category": "employee",
            },
        ).json()

        # Dismiss duplicate candidate explicitly -> no longer flagged
        assert len(alice_other["duplicate_candidates"]) == 1
        dis = client.post(
            f"/api/v1/contacts/{alice['id']}/duplicates/dismiss",
            json={"other_contact_id": alice_other["id"], "notes": "Different graduates"},
        )
        assert dis.status_code == 200
        assert client.get(f"/api/v1/contacts/{alice['id']}/duplicates").json() == []

        # Recent outgoing interaction warns user cleanly & schedule overdue/upcoming follow-ups
        alice_out = client.post(
            f"/api/v1/contacts/{alice['id']}/interactions",
            json={
                "channel": "linkedin_message",
                "direction": "outgoing",
                "interaction_type": "linkedin_message_sent",
                "summary": "Asked politely about alumni engineering experience.",
            },
        ).json()
        assert alice_out["recent_contact_warning"] is not None

        fu1 = client.post(
            f"/api/v1/contacts/{alice['id']}/follow-ups",
            json={"title": "Follow up with Alice", "due_date": past_str, "reason": "1-week check-in"},
        )
        assert fu1.status_code == 201
        client.post(
            f"/api/v1/contacts/{bob['id']}/follow-ups",
            json={"title": "Ping Bob", "due_date": future_str},
        )

        # Shared /follow-ups API lists contact reminder cleanly, and overdue filter hits Alice!
        all_fus = client.get(f"/api/v1/follow-ups?contact_id={alice['id']}").json()
        assert len(all_fus) == 1 and all_fus[0]["display_bucket"] == "overdue"
        overdue_contacts = client.get("/api/v1/contacts?follow_up_filter=overdue").json()
        assert overdue_contacts["total"] == 1 and overdue_contacts["items"][0]["id"] == alice["id"]

        # Completing follow-up clears next_follow_up_date on contact!
        client.post(f"/api/v1/follow-ups/{fu1.json()['id']}/complete")
        assert client.get(f"/api/v1/contacts/{alice['id']}").json()["next_follow_up_date"] is None

        # Mark Bob Do Not Contact -> blocks outgoing interaction AND new follow-up scheduling!
        client.patch(
            f"/api/v1/contacts/{bob['id']}/status",
            json={"to_status": "do_not_contact", "reason": "Requested no further outreach"},
        )
        assert (
            client.post(
                f"/api/v1/contacts/{bob['id']}/interactions",
                json={
                    "channel": "email",
                    "direction": "outgoing",
                    "interaction_type": "email_sent",
                    "summary": "Trying again anyway",
                },
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/contacts/{bob['id']}/follow-ups",
                json={"title": "Spam Bob", "due_date": today_str},
            ).status_code
            == 409
        )

        # Search & pagination
        page1 = client.get("/api/v1/contacts?limit=2&offset=0&sort_by=full_name&sort_order=asc").json()
        assert page1["total"] == 3 and len(page1["items"]) == 2
        g_search = client.get("/api/v1/search?q=Alice&types=contacts").json()
        assert g_search["groups"][0]["total_matches"] == 2
