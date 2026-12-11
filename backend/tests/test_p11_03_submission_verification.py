"""P11.03 Submission Verification, Confirmation ID Extraction & Screenshot Proof E2E Tests."""

from __future__ import annotations

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import threading

from fastapi.testclient import TestClient
from pypdf import PdfWriter
import pytest

from app.core.config import Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app
from app.schemas.autofill import (
    AutofillPrepareRequest,
    DocumentApprovalRequest,
    SessionExecuteRequest,
)
from app.schemas.form_analyzer import FormAnalyzeRequest
from app.schemas.submission import (
    BrowserVerifyRequest,
    ConfirmationIdUpdateRequest,
    ManualVerificationRequest,
    PreSubmitReviewRequest,
    ProofApprovalRequest,
    SubmissionHandoffRequest,
)
from app.services import (
    autofill_service,
    form_analyzer_service,
    submission_verification_service,
)
from app.services.autofill_browser_manager import (
    AutofillBrowserRegistry,
    PostSubmitInspectionResult,
)

FORM_HTML = """<!DOCTYPE html>
<html><head><title>Apply — Backend Engineer</title></head>
<body>
  <form id="application_form" action="/submit_app" method="post" data-source="greenhouse">
    <div class="field">
      <label for="first_name">First Name *</label>
      <input id="first_name" name="job_application[first_name]" type="text" required />
    </div>
    <div class="field">
      <label for="email">Email *</label>
      <input id="email" name="job_application[email]" type="email" required />
    </div>
    <div class="field">
      <label for="resume_file">Resume/CV *</label>
      <input id="resume_file" name="job_application[resume]" type="file" accept=".pdf" required />
    </div>
    <div class="field">
      <label><input id="legal_box" name="legal_certify" type="checkbox" required /> I certify all facts are accurate *</label>
    </div>
    <button id="submit_btn" type="submit">Submit Application</button>
  </form>
</body></html>"""

CONFIRMATION_HTML = """<!DOCTYPE html>
<html><head><title>Application Received</title></head>
<body>
  <div id="pii_banner" data-pii="true">Candidate Private Header: vansh@dtu.example | +91 9876543210</div>
  <div id="application_confirmation" style="padding: 24px; border: 2px solid #354C3C; background: #fff;">
    <h1>Thank you for applying to Nimbus AI</h1>
    <p>We have received your application for Backend Engineer.</p>
    <p>Confirmation ID: <strong>GH-CONF-94821</strong></p>
  </div>
</body></html>"""

URL_ONLY_FALSE_POSITIVE_HTML = """<!DOCTYPE html>
<html><head><title>Redirected Page</title></head>
<body>
  <div>Loading portal status...</div>
</body></html>"""

FAILED_SUBMIT_HTML = """<!DOCTYPE html>
<html><head><title>Submission Error</title></head>
<body>
  <div role="alert" class="application-error">Submission failed: required acknowledgment missing.</div>
  <form id="application_form" action="/submit_app" method="post">
    <button type="submit">Submit Application</button>
  </form>
</body></html>"""


class _SubState:
    post_hits: int = 0
    captured_body_seen: bool = False


def _start_server() -> tuple[ThreadingHTTPServer, str, _SubState]:
    state = _SubState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            routes = {
                "/apply_greenhouse.html": FORM_HTML,
                "/confirmation.html": CONFIRMATION_HTML,
                "/url_only_empty.html": URL_ONLY_FALSE_POSITIVE_HTML,
                "/failed_submit.html": FAILED_SUBMIT_HTML,
            }
            if path in routes:
                body = routes[path].encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            state.post_hits += 1
            length = int(self.headers.get("Content-Length") or "0")
            if length:
                _ = self.rfile.read(length)
            if path == "/submit_app":
                self.send_response(302)
                self.send_header("Location", "/confirmation.html?token=SECRET_RECEIPT_TOK")
                self.end_headers()
                return
            self.send_response(500)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}", state


def _make_client(tmp_path: Path) -> tuple[TestClient, Settings]:
    data_dir = tmp_path / "data"
    settings = Settings(
        _env_file=None,
        jobos_env="test",
        jobos_data_dir=data_dir,
        jobos_cache_dir=tmp_path / "cache",
        sqlite_db_path=data_dir / "System" / "job_os.db",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    apply_migrations(app.state.db, DEFAULT_MIGRATIONS_DIR)
    return TestClient(app), settings


def _write_pdf(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    with path.open("wb") as fh:
        w.write(fh)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed_app_and_resume(client: TestClient, settings: Settings, base_url: str) -> dict[str, int]:
    client.put(
        "/api/v1/profile",
        json={"full_name": "Vansh Kumar", "email": "vansh@dtu.example"},
    )
    comp = client.post("/api/v1/companies", json={"name": "Nimbus AI"}).json()
    job = client.post(
        "/api/v1/jobs",
        json={
            "title": "Backend Engineer",
            "company_name": "Nimbus AI",
            "company_id": comp["id"],
            "canonical_url": f"{base_url}/apply_greenhouse.html",
            "jd_raw_text": "Python FastAPI SQLite",
        },
    ).json()
    app = client.post(
        "/api/v1/applications",
        json={
            "job_id": job["id"],
            "initial_status": "shortlisted",
            "application_url": f"{base_url}/apply_greenhouse.html",
        },
    ).json()
    rel_pdf = f"Companies/Nimbus_AI/02_Resume/job_{job['id']}_v1/tailored_resume.pdf"
    sha = _write_pdf(settings.jobos_data_dir / rel_pdf)
    with client.app.state.db.transaction() as conn:
        conn.execute(
            "INSERT INTO resume_tailor_runs (job_id, company_id, provider, status, created_at, updated_at) VALUES (?, ?, 'deterministic', 'compiled', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z');",
            (job["id"], comp["id"]),
        )
        run_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute(
            """
            INSERT INTO resume_tailored_versions (
                job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                approved_by_user, version_status, approved_pdf_sha256, latest_qa_status, created_at
            ) VALUES (?, ?, ?, 1, 'Companies/Nimbus_AI/02_Resume/job_1_v1', 't.tex', 'tsha', 'bsha',
                      ?, ?, 'succeeded', 'd.p', 'c.j', 'e.j', 'm.j', 1, 'released', ?, 'passed', '2026-12-11T00:00:00Z');
            """,
            (job["id"], run_id, comp["id"], rel_pdf, sha, sha),
        )
        ver_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute(
            "INSERT INTO pdf_qa_runs (target_kind, tailored_version_id, job_id, pdf_rel_path, pdf_sha256, overall_status, summary_text, created_at) VALUES ('tailored_version', ?, ?, ?, ?, 'passed', 'OK', '2026-12-11T00:00:00Z');",
            (ver_id, job["id"], rel_pdf, sha),
        )
        qa_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute("UPDATE resume_tailored_versions SET latest_qa_run_id = ? WHERE id = ?;", (qa_id, ver_id))
    return {"company_id": int(comp["id"]), "job_id": int(job["id"]), "application_id": int(app["id"]), "resume_ver_id": ver_id}


def test_p11_03_full_phase11_e2e_manual_submit_confirmation_id_and_screenshot_proof(tmp_path: Path):
    srv, base_url, state = _start_server()
    reg = AutofillBrowserRegistry()
    try:
        client, settings = _make_client(tmp_path)
        ids = _seed_app_and_resume(client, settings, base_url)
        with client:
            # Step 1–5: P11.01 Analyze -> P11.02 Prepare, Approve Fields & Verified PDF, Issue Token, Populate!
            an = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/apply_greenhouse.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            sess = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=an.snapshot.id),
                registry=reg,
            )
            by_key = {f.stable_field_key: f for f in sess.fields}
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess.id}/fields",
                json={
                    "decisions": [
                        {"session_field_id": by_key["first_name"].id, "approval_status": "approved"},
                        {"session_field_id": by_key["email"].id, "approval_status": "approved"},
                    ]
                },
            )
            autofill_service.select_approved_document(
                client.app.state.db,
                settings,
                sess.id,
                DocumentApprovalRequest(
                    session_field_id=by_key["resume_file"].id,
                    document_kind="resume_tailored_version",
                    source_record_id=ids["resume_ver_id"],
                    approve=True,
                ),
                registry=reg,
            )
            tok = client.post(
                f"/api/v1/automation/autofill/sessions/{sess.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]

            exec_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess.id,
                SessionExecuteRequest(approval_token=tok),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert exec_res.status == "filled_pending_review"
            assert state.post_hits == 0  # Strictly zero automated submission!

            # Step 6: Pre-Submit Review Checklist & Authorized Single-POST Handoff
            pre = submission_verification_service.preview_pre_submit_review(
                client.app.state.db,
                PreSubmitReviewRequest(application_id=ids["application_id"], autofill_session_id=sess.id),
            )
            assert len(pre.populated_fields) == 3
            assert len(pre.legal_or_sensitive_fields) >= 1  # legal_box
            assert pre.duplicate_detected is False

            ver_handoff = submission_verification_service.authorize_manual_submission_handoff(
                client.app.state.db,
                SubmissionHandoffRequest(
                    application_id=ids["application_id"],
                    autofill_session_id=sess.id,
                    confirm_application_reviewed=True,
                    authorize_post_observation=True,
                    allowed_form_action_path="/submit_app",
                ),
                registry=reg,
            )
            assert ver_handoff.verification_state == "not_submitted"
            assert ver_handoff.pre_submit_review_confirmed is True
            assert state.post_hits == 0  # Still zero automated Submit clicks!

            # Check `not_submitted` cleanly BEFORE user actually clicks Submit
            ver_before = submission_verification_service.verify_browser_submission(
                client.app.state.db,
                settings,
                ver_handoff.id,
                BrowserVerifyRequest(user_confirmed_submitted=False, capture_screenshot_preview=True),
                registry=reg,
            )
            assert ver_before.verification_state == "not_submitted"
            assert len(ver_before.proofs) == 0

            # Re-arm single-POST observation cleanly & simulate HUMAN clicking legal box + Submit in browser!
            submission_verification_service.authorize_manual_submission_handoff(
                client.app.state.db,
                SubmissionHandoffRequest(
                    application_id=ids["application_id"],
                    autofill_session_id=sess.id,
                    confirm_application_reviewed=True,
                    authorize_post_observation=True,
                    allowed_form_action_path="/submit_app",
                ),
                registry=reg,
            )
            actor = reg.get_actor(sess.id)
            assert actor is not None

            def _human_submit(ctx):
                p = ctx["page"]
                p.locator("#legal_box").check()
                with p.expect_navigation():
                    p.locator("#submit_btn").click()

            actor.call(_human_submit)
            assert state.post_hits == 1  # Exactly ONE submission (zero retries)!

            # Verify browser outcome cleanly -> extracts Confirmation ID + redacted URL + preview screenshot PNG!
            ws_now = submission_verification_service.get_submission_workspace(
                client.app.state.db, application_id=ids["application_id"], registry=reg
            )
            latest_vid = ws_now.latest_verification.id
            ver_after = submission_verification_service.verify_browser_submission(
                client.app.state.db,
                settings,
                latest_vid,
                BrowserVerifyRequest(
                    user_confirmed_submitted=True,
                    capture_screenshot_preview=True,
                    update_application_lifecycle=True,
                ),
                registry=reg,
            )
            assert ver_after.verification_state == "verified_submitted"
            assert ver_after.user_confirmed_submitted is True
            assert ver_after.submission_observed_flag is True
            assert ver_after.submission_http_status in (200, 302)
            assert ver_after.employer_confirmation_detected is True
            assert ver_after.confirmation_id == "GH-CONF-94821"
            assert ver_after.confirmation_id_status == "detected"
            assert "SECRET_RECEIPT_TOK" not in (ver_after.confirmation_url_redacted or "")
            assert "[REDACTED]" in (ver_after.confirmation_url_redacted or "")
            assert ver_after.application_updated is True

            # Verify zero POST secrets/values logged & targeted proof staged pending user approval!
            raw_ver_dump = json.dumps(ver_after.model_dump())
            assert "SECRET_RECEIPT_TOK" not in raw_ver_dump
            assert len(ver_after.proofs) == 1
            proof = ver_after.proofs[0]
            assert proof.capture_mode == "targeted_region"
            assert proof.user_approved is False
            assert proof.preview_rel_path is not None
            assert proof.saved_rel_path is None

            # Fetch preview image via API and approve archival permanently into Company 07_Application!
            img_resp = client.get(proof.image_url)
            assert img_resp.status_code == 200
            assert hashlib.sha256(img_resp.content).hexdigest() == proof.screenshot_sha256

            approved_ver = submission_verification_service.review_screenshot_proof(
                client.app.state.db,
                settings,
                proof.id,
                ProofApprovalRequest(approve=True, note="Looks clean and PII-minimized"),
            )
            saved_proof = approved_ver.proofs[0]
            assert saved_proof.user_approved is True
            assert saved_proof.saved_rel_path is not None
            assert "07_Application/" in saved_proof.saved_rel_path
            assert (settings.jobos_data_dir / saved_proof.saved_rel_path).is_file()
            assert not (settings.jobos_data_dir / str(proof.preview_rel_path)).exists()

            # Application lifecycle moved ONLY to 'applied' cleanly (never beyond)!
            app_detail = client.get(f"/api/v1/applications/{ids['application_id']}").json()
            assert app_detail["current_status"] == "applied"

            # Duplicate submission attempt blocked cleanly with 409 Conflict unless explicitly overridden!
            dup_resp = client.post(
                "/api/v1/automation/submissions/pre-submit-review",
                json={"application_id": ids["application_id"]},
            )
            assert dup_resp.status_code == 409
            dup_ok = client.post(
                "/api/v1/automation/submissions/pre-submit-review",
                json={
                    "application_id": ids["application_id"],
                    "allow_duplicate_override": True,
                    "duplicate_override_reason": "Applying to a distinct team req ID manually",
                },
            )
            assert dup_ok.status_code == 200

            # Append-only trigger enforcement on submission_verification_events
            with pytest.raises(sqlite3.IntegrityError):
                with client.app.state.db.transaction() as conn:
                    conn.execute(
                        "DELETE FROM submission_verification_events WHERE verification_id = ?;",
                        (latest_vid,),
                    )
    finally:
        reg.close_all()
        srv.shutdown()
        srv.server_close()


def test_p11_03_anti_false_positive_unknown_failed_and_manual_fallbacks(tmp_path: Path):
    srv, base_url, _ = _start_server()
    try:
        client, settings = _make_client(tmp_path)
        ids = _seed_app_and_resume(client, settings, base_url)
        with client:
            # 1. URL-only redirect without confirmation text MUST stay 'submission_status_unknown'!
            h1 = submission_verification_service.authorize_manual_submission_handoff(
                client.app.state.db,
                SubmissionHandoffRequest(application_id=ids["application_id"], confirm_application_reviewed=True),
            )
            url_only_ver = submission_verification_service.verify_browser_submission(
                client.app.state.db,
                settings,
                h1.id,
                BrowserVerifyRequest(user_confirmed_submitted=True, capture_screenshot_preview=False),
                browser_inspector=lambda **_kw: PostSubmitInspectionResult(
                    browser_live=True,
                    final_origin=base_url,
                    final_url_redacted=f"{base_url}/url_only_empty.html",
                    observed_post_count=1,
                    observed_post_same_origin=True,
                    observed_post_status=200,
                    form_still_active=False,
                    confirmation_selector=None,
                    confirmation_text="Loading portal status...",
                    has_error_banner=False,
                ),
            )
            assert url_only_ver.verification_state == "submission_status_unknown"
            assert url_only_ver.confirmation_id is None
            assert url_only_ver.confirmation_id_status == "not_detected"
            assert any("do not resubmit" in w.lower() for w in url_only_ver.warnings)

            # 2. Failed submission classification on explicit error banner / 500
            fail_ver = submission_verification_service.verify_browser_submission(
                client.app.state.db,
                settings,
                h1.id,
                BrowserVerifyRequest(user_confirmed_submitted=True, capture_screenshot_preview=False),
                browser_inspector=lambda **_kw: PostSubmitInspectionResult(
                    browser_live=True,
                    final_origin=base_url,
                    final_url_redacted=f"{base_url}/failed_submit.html",
                    observed_post_count=1,
                    observed_post_status=500,
                    form_still_active=True,
                    has_error_banner=True,
                    error_text="Submission failed: server error",
                ),
            )
            assert fail_ver.verification_state == "submission_failed"

            # 3. Dropped browser connection -> submission_status_unknown cleanly -> manual fallback + manual ID + manual upload!
            lost_ver = submission_verification_service.verify_browser_submission(
                client.app.state.db,
                settings,
                h1.id,
                BrowserVerifyRequest(user_confirmed_submitted=True, capture_screenshot_preview=False),
                browser_inspector=lambda **_kw: PostSubmitInspectionResult(
                    browser_live=False,
                    browser_lost=True,
                    capture_warning="Browser crashed right after Submit.",
                ),
            )
            assert lost_ver.verification_state == "submission_status_unknown"

            # Candidate verifies portal/email manually and records confirmation ID + reviewed proof file!
            man_ver = client.post(
                f"/api/v1/automation/submissions/{h1.id}/manual-outcome",
                json={
                    "verification_state": "verified_submitted",
                    "user_confirmed_submitted": True,
                    "notes": "Confirmed via employer confirmation email.",
                    "update_application_lifecycle": True,
                },
            )
            assert man_ver.status_code == 200 and man_ver.json()["user_manually_verified"] is True

            cid_upd = submission_verification_service.update_confirmation_id_manually(
                client.app.state.db,
                h1.id,
                ConfirmationIdUpdateRequest(confirmation_id="EMAIL-REF-7741"),
            )
            assert cid_upd.confirmation_id == "EMAIL-REF-7741"
            assert cid_upd.confirmation_id_status == "user_entered"

            # Reject staged preview cleans file on disk cleanly + manual upload saves cleanly!
            png_bytes = b"\x89PNG\r\n\x1a\n" + b"0" * 64
            man_proof = client.post(
                f"/api/v1/automation/submissions/{h1.id}/proofs/manual-upload",
                json={
                    "filename": "email_receipt.png",
                    "content_base64": base64.b64encode(png_bytes).decode("ascii"),
                    "note": "Confirmation email screenshot",
                },
            )
            assert man_proof.status_code == 200
            mp = man_proof.json()["proofs"][0]
            assert mp["capture_mode"] == "user_uploaded_manual" and mp["user_approved"] is True

            # Rejection path removes staging preview cleanly
            with client.app.state.db.transaction() as conn:
                conn.execute("DELETE FROM submission_verifications WHERE id != ?;", (h1.id,))
            stage_path = "Applications/Application_History/app_1_proofs/temp_reject.png"
            (settings.jobos_data_dir / stage_path).parent.mkdir(parents=True, exist_ok=True)
            (settings.jobos_data_dir / stage_path).write_bytes(png_bytes)
            sha_rej = hashlib.sha256(png_bytes).hexdigest()
            with client.app.state.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO submission_proof_artifacts (
                        application_id, verification_id, platform, capture_mode, preview_rel_path,
                        screenshot_sha256, file_size_bytes, redaction_status, captured_at, created_at
                    ) VALUES (?, ?, 'greenhouse', 'targeted_region', ?, ?, ?, 'cropped_confirmation_only', '2026-12-11T00:00:00Z', '2026-12-11T00:00:00Z');
                    """,
                    (ids["application_id"], h1.id, stage_path, sha_rej, len(png_bytes)),
                )
                rej_pid = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

            rej_res = submission_verification_service.review_screenshot_proof(
                client.app.state.db, settings, rej_pid, ProofApprovalRequest(approve=False)
            )
            assert any(p.id == rej_pid and p.user_rejected is True for p in rej_res.proofs)
            assert not (settings.jobos_data_dir / stage_path).exists()
    finally:
        srv.shutdown()
        srv.server_close()
