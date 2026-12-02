"""Tests for P2.08: 16-State Application Lifecycle, Immutable Events, and Rollback Safety."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app), app


def _seed_job(client: TestClient, title: str = "Backend Engineer") -> int:
    resp = client.post(
        "/api/v1/jobs",
        json={
            "title": title,
            "company_name": f"AppCo {title}",
            "jd_raw_text": f"Role: {title}\nBuild Python and SQL backends cleanly.",
            "import_method": "manual_paste",
            "allow_duplicate": True,
        },
    )
    assert resp.status_code == 201
    return int(resp.json()["id"])


def test_16_states_separation_and_duplicate_attempt_guard(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        states = client.get("/api/v1/applications/states").json()
        assert len(states) == 16
        assert {s["id"] for s in states} == {
            "discovered",
            "shortlisted",
            "preparing",
            "ready_to_apply",
            "applied",
            "assessment",
            "recruiter_screening",
            "technical_interview",
            "hr_interview",
            "final_round",
            "offer",
            "rejected",
            "ghosted",
            "withdrawn",
            "job_closed",
            "on_hold",
        }

        job_id = _seed_job(client)
        # Importing a job MUST NOT silently create an application
        assert client.get("/api/v1/applications").json() == []

        # Cannot initialize directly in terminal/mid state
        bad_init = client.post(
            "/api/v1/applications",
            json={"job_id": job_id, "initial_status": "offer"},
        )
        assert bad_init.status_code == 422

        created = client.post(
            "/api/v1/applications",
            json={
                "job_id": job_id,
                "initial_status": "discovered",
                "next_action": "Tailor resume",
            },
        )
        assert created.status_code == 201
        app_body = created.json()
        assert app_body["attempt_number"] == 1
        assert app_body["current_status"] == "discovered"
        assert app_body["history_consistent"] is True
        assert len(app_body["events"]) == 1
        assert app_body["events"][0]["event_type"] == "created"

        # Duplicate prevented by default
        dup = client.post(
            "/api/v1/applications",
            json={"job_id": job_id, "initial_status": "shortlisted"},
        )
        assert dup.status_code == 409

        # Explicit new attempt allowed cleanly
        retry = client.post(
            "/api/v1/applications",
            json={
                "job_id": job_id,
                "initial_status": "shortlisted",
                "allow_new_attempt": True,
            },
        )
        assert retry.status_code == 201
        assert retry.json()["attempt_number"] == 2


def test_valid_transitions_offer_outcomes_and_invalid_transition_rejections(
    tmp_path: Path,
) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        j1 = _seed_job(client, "Happy Path Role")
        app1 = client.post(
            "/api/v1/applications",
            json={"job_id": j1, "initial_status": "discovered"},
        ).json()
        app1_id = app1["id"]

        # Invalid shortcut directly to offer blocked with allowed_transitions
        bad = client.post(
            f"/api/v1/applications/{app1_id}/transition",
            json={"to_status": "offer"},
        )
        assert bad.status_code == 400
        assert "shortlisted" in bad.json()["error"]["details"]["allowed_transitions"]

        happy_path = [
            "shortlisted",
            "preparing",
            "ready_to_apply",
            "applied",
            "recruiter_screening",
            "assessment",
            "technical_interview",
            "hr_interview",
            "final_round",
            "offer",
        ]
        for target in happy_path:
            tr = client.post(
                f"/api/v1/applications/{app1_id}/transition",
                json={"to_status": target, "notes": f"Moved to {target}"},
            )
            assert tr.status_code == 200
            assert tr.json()["current_status"] == target
            assert tr.json()["history_consistent"] is True

        # Cannot move terminal offer back to interview
        backwards = client.post(
            f"/api/v1/applications/{app1_id}/transition",
            json={"to_status": "technical_interview"},
        )
        assert backwards.status_code == 400

        # Record offer_accepted disposition cleanly via immutable outcome_decision event
        accept = client.post(
            f"/api/v1/applications/{app1_id}/events",
            json={
                "event_type": "outcome_decision",
                "outcome_disposition": "offer_accepted",
                "notes": "Signed offer letter.",
            },
        )
        assert accept.status_code == 201
        assert accept.json()["outcome_disposition"] == "offer_accepted"

        # Accepted offer cannot silently revert to offer_declined
        revert = client.patch(
            f"/api/v1/applications/{app1_id}",
            json={"outcome_disposition": "offer_declined"},
        )
        assert revert.status_code == 400

        # Also exercise pause -> resume and terminal rejection/ghosted/withdrawn/job_closed
        for terminal in ("rejected", "ghosted", "withdrawn", "job_closed"):
            jx = _seed_job(client, f"Path {terminal}")
            ax = client.post(
                "/api/v1/applications",
                json={"job_id": jx, "initial_status": "applied"},
            ).json()["id"]
            if terminal in {"rejected", "ghosted"}:
                client.post(
                    f"/api/v1/applications/{ax}/transition", json={"to_status": "on_hold"}
                )
            res_term = client.post(
                f"/api/v1/applications/{ax}/transition", json={"to_status": terminal}
            )
            assert res_term.status_code == 200
            assert res_term.json()["is_terminal"] is True


def test_event_immutability_triggers_and_transaction_rollback(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    with client:
        job_id = _seed_job(client, "Immutable Audit Role")
        created = client.post(
            "/api/v1/applications",
            json={"job_id": job_id, "initial_status": "applied"},
        ).json()
        app_id = created["id"]

        # Append correction event cleanly without modifying past records
        corr = client.post(
            f"/api/v1/applications/{app_id}/events",
            json={"event_type": "correction", "notes": "Corrected submission portal timestamp."},
        )
        assert corr.status_code == 201
        assert len(corr.json()["events"]) == 2

        db = app.state.db  # type: ignore[attr-defined]
        # SQLite trigger MUST reject UPDATE or DELETE on application_events
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with db.transaction() as conn:
                conn.execute("UPDATE application_events SET notes = 'tampered';")

        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            with db.transaction() as conn:
                conn.execute("DELETE FROM application_events WHERE application_id = ?;", (app_id,))

        # Simulate event insertion failure during transition -> status update MUST roll back
        with db.transaction() as conn:
            conn.execute(
                """
                CREATE TRIGGER trg_fail_next_event
                BEFORE INSERT ON application_events
                WHEN NEW.new_state = 'assessment'
                BEGIN
                    SELECT RAISE(ABORT, 'Simulated event write failure');
                END;
                """
            )

        with pytest.raises(sqlite3.IntegrityError, match="Simulated event write failure"):
            client.post(
                f"/api/v1/applications/{app_id}/transition",
                json={"to_status": "assessment"},
            )

        # Verify current_status stayed 'applied' and remains consistent with latest event
        after_fail = client.get(f"/api/v1/applications/{app_id}").json()
        assert after_fail["current_status"] == "applied"
        assert after_fail["history_consistent"] is True
