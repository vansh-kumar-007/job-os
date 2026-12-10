"""Tests for P7.05A Formal Resume Version Approval Workflow, Traceability Lineage & Diff Summary."""

from __future__ import annotations

from pathlib import Path
import sqlite3
import subprocess

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.schemas.resume_tailoring import CompileTailoredVersionRequest
from app.services import latex_tailoring_service
from tests.test_p7_02_evidence_mapping import _seed_rich_candidate_db
from tests.test_p7_03_tailoring_and_e2e import (
    SAMPLE_TEMPLATE_TEX,
    _build_pdf_bytes,
    _make_app_with_fake_tectonic,
    _upload_baseline_pair,
)


def _setup_tailoring_fixture(
    tmp_path: Path,
    *,
    page_count: int = 1,
    text: str = "Vansh Kumar Python FastAPI SQLite pytest Automated Testing RESTful API",
) -> tuple[TestClient, Settings, Path, int, int, callable, dict]:
    """Create isolated app + seeded candidate + uploaded original PDF/TEX + analyzed JD."""
    app, client, settings, fake_bin = _make_app_with_fake_tectonic(tmp_path)
    return app, client, settings, fake_bin, page_count, text


def _populate_fixture(
    app,
    client: TestClient,
    *,
    page_count: int = 1,
    text: str = "Vansh Kumar Python FastAPI SQLite pytest Automated Testing RESTful API",
) -> tuple[int, int, callable, dict]:
    _seed_rich_candidate_db(app.state.db.db_path)

    pdf_bytes = _build_pdf_bytes(page_count=1, text=text)
    _upload_baseline_pair(client, pdf_bytes, SAMPLE_TEMPLATE_TEX)

    job_resp = client.post(
        "/api/v1/jobs",
        json={
            "title": "ML & Backend Platform Intern",
            "company_name": "Meridian Labs",
            "location": "Bengaluru",
            "jd_raw_text": (
                "Requirements:\n"
                "- Strong Python and FastAPI engineering skills.\n"
                "- Automated unit and integration testing.\n"
                "- Machine learning model deployment with Scikit-learn.\n"
            ),
        },
    )
    assert job_resp.status_code in (200, 201)
    job = job_resp.json()
    job_id = int(job["id"])

    with app.state.db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO applications (
                job_id, company_id, attempt_number, job_title_snapshot,
                company_name_snapshot, current_status, last_activity_at, created_at, updated_at
            ) VALUES (?, ?, 1, 'ML & Backend Platform Intern', 'Meridian Labs', 'preparing',
                      '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
            """,
            (job_id, job.get("company_id")),
        )
        app_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

    res_intl = client.post(
        f"/api/v1/jobs/{job_id}/resume-intelligence/analyze",
        json={"replace_unconfirmed": True},
    )
    assert res_intl.status_code == 200

    compiled_state = {"pages": page_count, "text": text, "calls": 0}

    def fake_runner(cmd, **kwargs):
        compiled_state["calls"] += 1
        outdir = None
        for idx, token in enumerate(cmd):
            if token == "--outdir" and idx + 1 < len(cmd):
                outdir = Path(cmd[idx + 1])
                break
        assert outdir is not None
        out_pdf = outdir / "tailored_resume.pdf"
        out_pdf.write_bytes(
            _build_pdf_bytes(
                page_count=compiled_state["pages"],
                text=f"{compiled_state['text']} build_{compiled_state['calls']}",
            )
        )
        return subprocess.CompletedProcess(cmd, 0, stdout="TeX pass ok", stderr="")

    return job_id, app_id, fake_runner, compiled_state


def test_p7_05_release_gates_lineage_hash_invalidation_and_append_only_events(
    tmp_path: Path,
) -> None:
    app, client, settings, fake_bin, page_count, text = _setup_tailoring_fixture(
        tmp_path, page_count=1
    )
    with client:
        job_id, app_id, fake_runner, compiled_state = _populate_fixture(
            app, client, page_count=page_count, text=text
        )

        draft_res = client.post(f"/api/v1/jobs/{job_id}/resume-tailoring/draft", json={"max_changes": 5})
        assert draft_res.status_code == 200
        draft = draft_res.json()
        run_id = draft["id"]
        changes = draft["changes"]
        assert len(changes) >= 2

        # Approve change #1, leave change #2 pending intentionally
        r_ch1 = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{changes[0]['id']}/review",
            json={"decision": "approved"},
        )
        assert r_ch1.status_code == 200

        # Compile v1 while change #2 is still pending -> allowed as DRAFT, NEVER auto-approved!
        v1_obj = latex_tailoring_service.compile_approved_tailored_version(
            client.app.state.db,
            client.app.state.vault,
            client.app.state.settings,
            job_id,
            run_id,
            CompileTailoredVersionRequest(),
            command_runner=fake_runner,
            executable_finder=lambda name: str(fake_bin) if "tectonic" in name else None,
        )
        assert v1_obj.version_number == 1
        assert v1_obj.approved_by_user is False
        assert v1_obj.version_status == "draft"
        assert v1_obj.parent_version_id is None
        assert v1_obj.jd_extraction_run_id is not None

        # Release Gate 1: Cannot approve or mark_changes_reviewed while change #2 is still pending!
        blocked_rev = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={"action": "mark_changes_reviewed"},
        )
        assert blocked_rev.status_code == 400
        assert "pending" in blocked_rev.json()["error"]["message"].lower()

        blocked_app = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={"action": "approve"},
        )
        assert blocked_app.status_code == 400
        assert "pending" in blocked_app.json()["error"]["message"].lower()

        # Resolve remaining changes -> mark changes reviewed & reject remaining so all resolved cleanly
        for ch in changes[1:]:
            r_rej = client.post(
                f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{ch['id']}/review",
                json={"decision": "rejected", "reviewer_note": "Keep original phrasing."},
            )
            assert r_rej.status_code == 200

        # Release Gate 2: Cannot approve before PDF QA runs!
        blocked_no_qa = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={"action": "approve"},
        )
        assert blocked_no_qa.status_code == 400
        assert "run pdf qa" in blocked_no_qa.json()["error"]["message"].lower()

        # Run PDF QA on v1 cleanly
        qa_res = client.post(
            "/api/v1/resumes/qa/run",
            json={
                "target_kind": "tailored_version",
                "tailored_version_id": v1_obj.id,
                "job_id": job_id,
                "page_limit_policy": "max_one_page",
                "strict_page_limit": True,
            },
        )
        assert qa_res.status_code == 200
        qa_data = qa_res.json()
        assert qa_data["overall_status"] in {"passed", "passed_with_warnings"}

        # Check detail + diff_summary + files on disk!
        det_res = client.get(f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}")
        assert det_res.status_code == 200
        det = det_res.json()
        assert det["version"]["latest_qa_run_id"] == qa_data["id"]
        assert det["diff_summary"]["sections_modified"]
        assert det["diff_summary"]["proposed_vs_rejected"]["approved"] >= 1
        assert det["diff_summary"]["proposed_vs_rejected"]["rejected"] >= 1
        assert det["diff_summary"]["evidence_links"]

        ver_dir = settings.jobos_data_dir / v1_obj.version_folder_rel_path
        assert (ver_dir / "diff_summary.md").is_file()
        assert (ver_dir / "diff_summary.json").is_file()

        # Approve v1 (passing acknowledge_warnings=True if warnings exist)
        needs_ack = qa_data["overall_status"] == "passed_with_warnings" or bool(v1_obj.qa_warnings)
        if needs_ack:
            no_ack_res = client.post(
                f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
                json={"action": "approve", "acknowledge_warnings": False},
            )
            assert no_ack_res.status_code == 400

        # Release gate: cannot release directly BEFORE approval
        bad_rel = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={"action": "release"},
        )
        assert bad_rel.status_code == 400

        app_res = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={
                "action": "approve",
                "acknowledge_warnings": True,
                "acknowledged_warnings": qa_data["warnings"],
                "reason": "Verified skill order & QA clean.",
            },
        )
        assert app_res.status_code == 200
        app_data = app_res.json()
        assert app_data["version"]["version_status"] == "approved"
        assert app_data["version"]["approved_by_user"] is True
        assert app_data["version"]["approved_pdf_sha256"] == v1_obj.compiled_pdf_sha256
        assert app_data["version"]["pdf_hash_matches_approval"] is True

        # Release v1 & bind to application
        rel_res = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}/transition",
            json={"action": "release", "application_id": app_id},
        )
        assert rel_res.status_code == 200
        rel_data = rel_res.json()
        assert rel_data["version"]["version_status"] == "released"
        assert rel_data["version"]["linked_application_id"] == app_id
        assert (ver_dir / "release_manifest.json").is_file()

        with client.app.state.db.connection() as conn:
            app_row = conn.execute("SELECT resume_version_ref FROM applications WHERE id = ?;", (app_id,)).fetchone()
            assert app_row["resume_version_ref"] and f"v{v1_obj.version_number}" in app_row["resume_version_ref"]

        # Build v2 from edited change -> check lineage parent_version_id == v1.id and v1 files untouched!
        r_edit = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{changes[1]['id']}/review",
            json={
                "decision": "edited_approved",
                "user_edited_text": str(changes[1]["original_text"]).rstrip(".") + " with pytest verification.",
            },
        )
        assert r_edit.status_code == 200

        compiled_state["pages"] = 2
        v2_obj = latex_tailoring_service.compile_approved_tailored_version(
            client.app.state.db,
            client.app.state.vault,
            client.app.state.settings,
            job_id,
            run_id,
            CompileTailoredVersionRequest(),
            command_runner=fake_runner,
            executable_finder=lambda name: str(fake_bin) if "tectonic" in name else None,
        )
        assert v2_obj.version_number == 2
        assert v2_obj.parent_version_id == v1_obj.id
        assert v2_obj.page_overflow_warning is True

        # Run QA on v2 -> gets passed_with_warnings due to page overflow (2 vs 1)!
        qa2_res = client.post(
            "/api/v1/resumes/qa/run",
            json={
                "target_kind": "tailored_version",
                "tailored_version_id": v2_obj.id,
                "job_id": job_id,
                "page_limit_policy": "max_one_page",
                "strict_page_limit": False,
            },
        )
        assert qa2_res.status_code == 200
        assert qa2_res.json()["overall_status"] == "passed_with_warnings"

        # Must check acknowledge_warnings=True because of page overflow warning!
        v2_no_ack = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v2_obj.id}/transition",
            json={"action": "approve", "acknowledge_warnings": False},
        )
        assert v2_no_ack.status_code == 400

        v2_app = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v2_obj.id}/transition",
            json={
                "action": "approve",
                "acknowledge_warnings": True,
                "supersede_prior_approved": True,
            },
        )
        assert v2_app.status_code == 200
        assert v2_app.json()["version"]["version_status"] == "approved"

        # Confirm v1 became 'superseded' while retaining all its disk files cleanly!
        v1_after = client.get(f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v1_obj.id}").json()
        assert v1_after["version"]["version_status"] == "superseded"
        assert v1_after["version"]["superseded_by_version_id"] == v2_obj.id
        assert (ver_dir / "tailored_resume.pdf").is_file()

        # Two-version comparison endpoint
        cmp_res = client.get(
            f"/api/v1/jobs/{job_id}/resume-tailoring/compare?version_a_id={v1_obj.id}&version_b_id={v2_obj.id}"
        )
        assert cmp_res.status_code == 200
        cmp_data = cmp_res.json()
        assert cmp_data["preamble_identical"] is True
        assert cmp_data["page_count_delta"] == 1
        assert "tailored_resume.tex" in cmp_data["unified_tex_diff"]

        # Tamper v2 PDF bytes on disk -> must auto-invalidate approval and record audit event!
        v2_pdf = settings.jobos_data_dir / str(v2_obj.compiled_pdf_rel_path)
        v2_pdf.write_bytes(_build_pdf_bytes(page_count=2, text="Modified externally outside approval"))

        v2_after_tamper = client.get(f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{v2_obj.id}").json()
        assert v2_after_tamper["version"]["version_status"] == "needs_revision"
        assert v2_after_tamper["version"]["approved_by_user"] is False
        assert v2_after_tamper["version"]["pdf_hash_matches_approval"] is False
        assert v2_after_tamper["version"]["qa_stale_due_to_hash"] is True
        event_types = [e["event_type"] for e in v2_after_tamper["events"]]
        assert "approval_invalidated_hash_mismatch" in event_types

        # Verify SQLite append-only ABORT triggers on resume_version_approval_events!
        with client.app.state.db.connection() as conn:
            try:
                conn.execute("UPDATE resume_version_approval_events SET reason = 'tampered' WHERE version_id = ?;", (v2_obj.id,))
                assert False, "Expected trigger to abort UPDATE on resume_version_approval_events"
            except sqlite3.DatabaseError as exc:
                assert "append-only" in str(exc)

            try:
                conn.execute("DELETE FROM resume_version_approval_events WHERE version_id = ?;", (v2_obj.id,))
                assert False, "Expected trigger to abort DELETE on resume_version_approval_events"
            except sqlite3.DatabaseError as exc:
                assert "append-only" in str(exc)


def test_p7_05_reject_and_revision_require_reason_and_fail_qa_blocks_approval(
    tmp_path: Path,
) -> None:
    app, client, settings, fake_bin, page_count, text = _setup_tailoring_fixture(
        tmp_path, page_count=1
    )
    with client:
        job_id, _app_id, fake_runner, compiled_state = _populate_fixture(
            app, client, page_count=page_count, text=text
        )

        draft = client.post(f"/api/v1/jobs/{job_id}/resume-tailoring/draft", json={"max_changes": 3}).json()
        run_id = draft["id"]
        for ch in draft["changes"]:
            client.post(
                f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{ch['id']}/review",
                json={"decision": "approved"},
            )

        # Compile 2-page PDF and run strict 1-page QA -> QA FAILS!
        compiled_state["pages"] = 2
        ver = latex_tailoring_service.compile_approved_tailored_version(
            client.app.state.db,
            client.app.state.vault,
            client.app.state.settings,
            job_id,
            run_id,
            CompileTailoredVersionRequest(),
            command_runner=fake_runner,
            executable_finder=lambda name: str(fake_bin) if "tectonic" in name else None,
        )
        qa_fail = client.post(
            "/api/v1/resumes/qa/run",
            json={
                "target_kind": "tailored_version",
                "tailored_version_id": ver.id,
                "job_id": job_id,
                "page_limit_policy": "exact_one_page",
                "strict_page_limit": True,
            },
        )
        assert qa_fail.status_code == 200
        assert qa_fail.json()["overall_status"] == "failed"

        # Approval blocked by failed QA
        blk = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{ver.id}/transition",
            json={"action": "approve", "acknowledge_warnings": True},
        )
        assert blk.status_code == 400
        assert "failed" in blk.json()["error"]["message"].lower()

        # Reject without reason blocked
        no_reason = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{ver.id}/transition",
            json={"action": "reject", "reason": "x"},
        )
        assert no_reason.status_code == 400

        # Reject with reason works
        rej = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{ver.id}/transition",
            json={"action": "reject", "reason": "Two pages fails strict one-page limit."},
        )
        assert rej.status_code == 200
        assert rej.json()["version"]["version_status"] == "rejected"
        assert rej.json()["version"]["approved_by_user"] is False
