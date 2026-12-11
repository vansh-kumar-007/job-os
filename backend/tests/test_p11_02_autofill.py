"""P11.02 Approval-Gated Playwright Autofill Runner Tests (Real Local Fixtures & Safety Gates)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
    SessionCancelRequest,
    SessionExecuteRequest,
    SessionPauseRequest,
    SessionResumeRequest,
)
from app.schemas.form_analyzer import FormAnalyzeRequest
from app.services import autofill_service, form_analyzer_service
from app.services.autofill_browser_manager import AutofillBrowserRegistry

APPLY_GREENHOUSE_HTML = """<!DOCTYPE html>
<html><head><title>Apply — Backend Engineer</title></head>
<body>
  <form id="application_form" action="/submit_app" method="post" data-source="greenhouse">
    <input type="hidden" name="csrf_tok" value="CSRF_SECRET_123" />
    <div class="field">
      <label for="first_name">First Name *</label>
      <input id="first_name" name="job_application[first_name]" type="text" required />
    </div>
    <div class="field">
      <label for="last_name">Last Name *</label>
      <input id="last_name" name="job_application[last_name]" type="text" required />
    </div>
    <div class="field">
      <label for="email">Email *</label>
      <input id="email" name="job_application[email]" type="email" required />
    </div>
    <div class="field">
      <label for="li_url">LinkedIn Profile</label>
      <input id="li_url" name="urls[LinkedIn]" type="url" />
    </div>
    <div class="field">
      <label for="resume_file">Resume/CV *</label>
      <input id="resume_file" name="job_application[resume]" type="file" accept=".pdf,.docx" required />
    </div>
    <div class="field">
      <label for="why_role">Why do you want to join our team?</label>
      <textarea id="why_role" name="custom_why" maxlength="500"></textarea>
    </div>
    <div class="field">
      <label for="work_auth">Are you legally authorized to work in India? *</label>
      <select id="work_auth" name="work_auth" required>
        <option value="">-- Select --</option>
        <option value="yes">Yes</option>
        <option value="no">No</option>
      </select>
    </div>
    <div class="field">
      <label><input id="consent_box" name="consent_terms" type="checkbox" required /> I agree to the privacy policy and certify accuracy *</label>
    </div>
    <button id="submit_btn" type="submit">Submit Application</button>
  </form>
</body></html>"""

APPLY_GREENHOUSE_DRIFTED_HTML = APPLY_GREENHOUSE_HTML.replace(
    "</form>",
    """<div class="field"><label for="extra_drift">Unexpected Added Question *</label><input id="extra_drift" name="drift_q" type="text" required /></div></form>""",
)

APPLY_OTP_HTML = """<!DOCTYPE html>
<html><head><title>Verify Email Code</title></head>
<body>
  <form id="application_form" data-source="greenhouse">
    <div class="field">
      <label for="email">Email *</label>
      <input id="email" name="job_application[email]" type="email" required />
    </div>
    <div class="field">
      <label for="otp_code">Verification Code (OTP) *</label>
      <input id="otp_code" name="otp_code" type="text" autocomplete="one-time-code" required />
    </div>
  </form>
</body></html>"""

APPLY_MULTISTEP_HTML = """<!DOCTYPE html>
<html><head><title>Ashby Multi Step</title></head>
<body>
  <div id="ashby-app">
    <div role="progressbar">Step 1 of 2</div>
    <form action="/ashby_submit" method="post">
      <label for="ash_email">Email *</label>
      <input id="ash_email" name="email" type="email" required />
      <button type="button" onclick="window.location='/step2_never'">Next</button>
    </form>
  </div>
</body></html>"""

APPLY_AUTOSAVE_POST_HTML = """<!DOCTYPE html>
<html><head><title>Autosave POST Trap</title></head>
<body>
  <form id="application_form" data-source="greenhouse">
    <div class="field">
      <label for="email">Email *</label>
      <input id="email" name="job_application[email]" type="email" oninput="fetch('/autosave_trap', {method:'POST', body:'leak'})" required />
    </div>
    <div class="field">
      <label for="first_name">First Name *</label>
      <input id="first_name" name="job_application[first_name]" type="text" required />
    </div>
  </form>
</body></html>"""

APPLY_VALIDATION_HTML = """<!DOCTYPE html>
<html><head><title>Strict Pattern</title></head>
<body>
  <form id="application_form" data-source="greenhouse">
    <div class="field">
      <label for="pin_code">Numeric Code *</label>
      <input id="pin_code" name="pin_code" type="text" pattern="^[0-9]{6}$" required />
    </div>
  </form>
</body></html>"""


class _AutofillFixtureState:
    post_hits: int = 0
    autosave_hits: int = 0
    step2_hits: int = 0
    serve_drifted: bool = False


def _start_server() -> tuple[ThreadingHTTPServer, str, _AutofillFixtureState]:
    state = _AutofillFixtureState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/step2_never":
                state.step2_hits += 1
            routes = {
                "/apply_greenhouse.html": APPLY_GREENHOUSE_DRIFTED_HTML if state.serve_drifted else APPLY_GREENHOUSE_HTML,
                "/apply_otp.html": APPLY_OTP_HTML,
                "/apply_multistep.html": APPLY_MULTISTEP_HTML,
                "/apply_autosave.html": APPLY_AUTOSAVE_POST_HTML,
                "/apply_validation.html": APPLY_VALIDATION_HTML,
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
            if "autosave" in path:
                state.autosave_hits += 1
            else:
                state.post_hits += 1
            self.send_response(200)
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


def _write_minimal_pdf(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    with path.open("wb") as fh:
        writer.write(fh)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _seed_full_context(client: TestClient, settings: Settings, base_url: str) -> dict[str, Any]:
    client.put(
        "/api/v1/profile",
        json={
            "full_name": "Vansh Kumar",
            "email": "vansh@dtu.example",
            "linkedin_url": "https://www.linkedin.com/in/vansh-kumar-007",
            "github_url": "https://github.com/vansh-kumar-007",
            "work_authorization": "Authorized in India",
        },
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

    # Seed verified P7.05 approved/released PDF + matching P7.04 passed QA run, PLUS an unapproved/failed tailored PDF!
    rel_good = f"Companies/Nimbus_AI/02_Resume/job_{job['id']}_v2/tailored_resume.pdf"
    sha_good = _write_minimal_pdf(settings.jobos_data_dir / rel_good)

    rel_bad = f"Companies/Nimbus_AI/02_Resume/job_{job['id']}_v1/tailored_resume.pdf"
    sha_bad = _write_minimal_pdf(settings.jobos_data_dir / rel_bad)

    with client.app.state.db.transaction() as conn:
        # Insert tailor run
        conn.execute(
            """
            INSERT INTO resume_tailor_runs (job_id, company_id, provider, status, created_at, updated_at)
            VALUES (?, ?, 'deterministic', 'compiled', '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z');
            """,
            (job["id"], comp["id"]),
        )
        tr_run_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

        # v1 failed QA / draft
        conn.execute(
            """
            INSERT INTO resume_tailored_versions (
                job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                approved_by_user, version_status, created_at
            ) VALUES (?, ?, ?, 1, 'Companies/Nimbus_AI/02_Resume/job_1_v1',
                      'x.tex', 't1', 'b1', ?, ?, 'succeeded',
                      'd.patch', 'c.json', 'e.json', 'm.json',
                      0, 'draft', '2026-12-10T10:00:00Z');
            """,
            (job["id"], tr_run_id, comp["id"], rel_bad, sha_bad),
        )
        v1_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute(
            """
            INSERT INTO pdf_qa_runs (
                target_kind, tailored_version_id, job_id, pdf_rel_path, pdf_sha256,
                overall_status, summary_text, created_at
            ) VALUES ('tailored_version', ?, ?, ?, ?, 'failed', 'Failed page QA', '2026-12-10T10:05:00Z');
            """,
            (v1_id, job["id"], rel_bad, sha_bad),
        )

        # v2 P7.05 released + exact-hash P7.04 passed
        conn.execute(
            """
            INSERT INTO resume_tailored_versions (
                job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                approved_by_user, version_status, approved_pdf_sha256, latest_qa_status, created_at
            ) VALUES (?, ?, ?, 2, 'Companies/Nimbus_AI/02_Resume/job_1_v2',
                      'x2.tex', 't2', 'b1', ?, ?, 'succeeded',
                      'd2.patch', 'c2.json', 'e2.json', 'm2.json',
                      1, 'released', ?, 'passed', '2026-12-10T10:10:00Z');
            """,
            (job["id"], tr_run_id, comp["id"], rel_good, sha_good, sha_good),
        )
        v2_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute(
            """
            INSERT INTO pdf_qa_runs (
                target_kind, tailored_version_id, job_id, pdf_rel_path, pdf_sha256,
                overall_status, summary_text, created_at
            ) VALUES ('tailored_version', ?, ?, ?, ?, 'passed', 'Clean 1-page QA pass', '2026-12-10T10:15:00Z');
            """,
            (v2_id, job["id"], rel_good, sha_good),
        )
        qa2_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        conn.execute(
            "UPDATE resume_tailored_versions SET latest_qa_run_id = ? WHERE id = ?;",
            (qa2_id, v2_id),
        )

    return {
        "company_id": int(comp["id"]),
        "job_id": int(job["id"]),
        "application_id": int(app["id"]),
        "v1_bad_id": v1_id,
        "v2_good_id": v2_id,
        "rel_good": rel_good,
        "sha_good": sha_good,
    }


def test_p11_02_token_binding_drift_document_qa_gates_and_constraints(tmp_path: Path):
    srv, base_url, _ = _start_server()
    try:
        client, settings = _make_client(tmp_path)
        ids = _seed_full_context(client, settings, base_url)
        with client:
            # 1. Analyze form via P11.01 and confirm mappings in P11.01 (confirming P11.01 must NOT pre-approve autofill!)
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
            snap = an.snapshot
            assert snap is not None
            email_f = next(f for f in snap.fields if f.canonical_field_type == "email")
            client.patch(
                f"/api/v1/automation/form-analyzer/snapshots/{snap.id}/fields/{email_f.id}/mapping",
                json={"user_decision": "confirmed"},
            )

            # 2. Prepare P11.02 session -> zero fields pre-approved even when P11.01 confirmed!
            prep = client.post(
                "/api/v1/automation/autofill/sessions/prepare",
                json={"application_id": ids["application_id"], "snapshot_id": snap.id},
            )
            assert prep.status_code == 200
            sess = prep.json()
            sid = sess["id"]
            by_key = {f["stable_field_key"]: f for f in sess["fields"]}
            assert by_key["email"]["approval_status"] == "pending"
            assert by_key["work_auth"]["always_manual_only"] is True
            assert by_key["consent_box"]["always_manual_only"] is True
            assert by_key["why_role"]["proposed_value"] is None

            # 3. Attempting to auto-approve legal checkbox or work_auth or unedited subjective question must fail (400)!
            for bad_field_id in (by_key["work_auth"]["id"], by_key["consent_box"]["id"], by_key["why_role"]["id"]):
                r_bad = client.patch(
                    f"/api/v1/automation/autofill/sessions/{sid}/fields",
                    json={"decisions": [{"session_field_id": bad_field_id, "approval_status": "approved"}]},
                )
                assert r_bad.status_code == 400

            # 4. Attempting to approve rejected/failed v1 resume must fail! Approved v2 passes!
            r_doc_bad = client.patch(
                f"/api/v1/automation/autofill/sessions/{sid}/documents",
                json={
                    "session_field_id": by_key["resume_file"]["id"],
                    "document_kind": "resume_tailored_version",
                    "source_record_id": ids["v1_bad_id"],
                    "approve": True,
                },
            )
            assert r_doc_bad.status_code == 400

            r_doc_ok = client.patch(
                f"/api/v1/automation/autofill/sessions/{sid}/documents",
                json={
                    "session_field_id": by_key["resume_file"]["id"],
                    "document_kind": "resume_tailored_version",
                    "source_record_id": ids["v2_good_id"],
                    "approve": True,
                },
            )
            assert r_doc_ok.status_code == 200
            assert any(
                f["document_approval"] and f["document_approval"]["expected_sha256"] == ids["sha_good"]
                for f in r_doc_ok.json()["fields"]
            )

            # 5. Approve email & edited custom answer -> issue token -> verify invalidation on edit & candidate drift!
            r_fld = client.patch(
                f"/api/v1/automation/autofill/sessions/{sid}/fields",
                json={
                    "decisions": [
                        {"session_field_id": by_key["email"]["id"], "approval_status": "approved"},
                        {
                            "session_field_id": by_key["why_role"]["id"],
                            "approval_status": "approved",
                            "approved_value": "Building reliable SQLite + Python local tools.",
                            "user_edited": True,
                        },
                    ]
                },
            )
            assert r_fld.status_code == 200
            tok1_resp = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            )
            assert tok1_resp.status_code == 200
            tok1 = tok1_resp.json()["approval_token"]

            # Prepare a 2nd session to prove Session 1's token cannot execute Session 2!
            sess2 = client.post(
                "/api/v1/automation/autofill/sessions/prepare",
                json={"application_id": ids["application_id"], "snapshot_id": snap.id},
            ).json()
            assert (
                client.post(
                    f"/api/v1/automation/autofill/sessions/{sess2['id']}/execute",
                    json={"approval_token": tok1},
                ).status_code
                in (400, 409)
            )

            # Editing an approved value invalidates tok1 cleanly!
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sid}/fields",
                json={"decisions": [{"session_field_id": by_key["email"]["id"], "approval_status": "leave_blank"}]},
            )
            ex_invalid = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/execute",
                json={"approval_token": tok1},
            )
            assert ex_invalid.status_code in (400, 409)

            # Re-approve email, issue tok2, then tamper with PDF on disk -> execution blocked (409)!
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sid}/fields",
                json={"decisions": [{"session_field_id": by_key["email"]["id"], "approval_status": "approved"}]},
            )
            tok2 = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]

            pdf_path = settings.jobos_data_dir / ids["rel_good"]
            orig_bytes = pdf_path.read_bytes()
            pdf_path.write_bytes(orig_bytes + b"\n%tampered")
            ex_tamper = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/execute",
                json={"approval_token": tok2},
            )
            assert ex_tamper.status_code == 409
            pdf_path.write_bytes(orig_bytes)

            # Issue tok3, backdate expiry -> returns 409 and marks 'expired'!
            tok3 = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            with client.app.state.db.transaction() as conn:
                conn.execute(
                    "UPDATE autofill_sessions SET approval_expires_at = ? WHERE id = ?;",
                    ((datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat(), sid),
                )
            ex_exp = client.post(
                f"/api/v1/automation/autofill/sessions/{sid}/execute",
                json={"approval_token": tok3},
            )
            assert ex_exp.status_code == 409
            assert client.get(f"/api/v1/automation/autofill/sessions/{sid}").json()["status"] == "expired"

            # Modifying candidate profile data invalidates token & blocks stale-candidate approval on sess2 cleanly (409)!
            e2_id = next(f["id"] for f in sess2["fields"] if f["stable_field_key"] == "email")
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess2['id']}/fields",
                json={"decisions": [{"session_field_id": e2_id, "approval_status": "approved"}]},
            )
            tok_cand = client.post(
                f"/api/v1/automation/autofill/sessions/{sess2['id']}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            client.put(
                "/api/v1/profile",
                json={
                    "full_name": "Vansh Kumar Updated",
                    "email": "vansh@dtu.example",
                    "linkedin_url": "https://www.linkedin.com/in/vansh-kumar-007",
                    "github_url": "https://github.com/vansh-kumar-007",
                    "work_authorization": "Authorized in India",
                },
            )
            ex_cand_drift = client.post(
                f"/api/v1/automation/autofill/sessions/{sess2['id']}/execute",
                json={"approval_token": tok_cand},
            )
            assert ex_cand_drift.status_code == 409

            # Append-only trigger check on autofill_session_events
            with pytest.raises(sqlite3.IntegrityError):
                with client.app.state.db.transaction() as conn:
                    conn.execute("DELETE FROM autofill_session_events WHERE session_id = ?;", (sid,))
    finally:
        srv.shutdown()
        srv.server_close()


def test_p11_02_real_playwright_autofill_safeguards_pause_resume_and_network_isolation(tmp_path: Path):
    srv, base_url, state = _start_server()
    reg = AutofillBrowserRegistry()
    try:
        client, settings = _make_client(tmp_path)
        ids = _seed_full_context(client, settings, base_url)
        with client:
            # 1. Analyze /apply_greenhouse.html & prepare P11.02 session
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
            snap = an.snapshot
            assert snap is not None

            sess = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=snap.id),
                registry=reg,
            )
            by_key = {f.stable_field_key: f for f in sess.fields}

            # Approve ONLY first_name (user-edited!), email, resume_file (v2 PDF), custom why_role; leave last_name BLANK; leave li_url unapproved!
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess.id}/fields",
                json={
                    "decisions": [
                        {
                            "session_field_id": by_key["first_name"].id,
                            "approval_status": "approved",
                            "approved_value": "Vansh-Approved",
                            "user_edited": True,
                        },
                        {"session_field_id": by_key["last_name"].id, "approval_status": "leave_blank"},
                        {"session_field_id": by_key["email"].id, "approval_status": "approved"},
                        {
                            "session_field_id": by_key["why_role"].id,
                            "approval_status": "approved",
                            "approved_value": "Local AI + Career OS fit.",
                            "user_edited": True,
                        },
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
                    source_record_id=ids["v2_good_id"],
                    approve=True,
                ),
                registry=reg,
            )

            tok_res = client.post(
                f"/api/v1/automation/autofill/sessions/{sess.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()
            tok = tok_res["approval_token"]

            # Execute REAL headless Playwright Chrome autofill!
            exec_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess.id,
                SessionExecuteRequest(approval_token=tok),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert exec_res.status == "filled_pending_review"
            assert exec_res.browser_live is True
            assert exec_res.populated_fields_count == 4  # first_name, email, resume_file, why_role
            assert state.post_hits == 0  # Strictly zero Submit POSTs!

            # Verify live DOM inside the isolated Playwright page directly!
            actor = reg.get_actor(sess.id)
            assert actor is not None
            dom_vals = actor.call(
                lambda ctx: ctx["page"].evaluate(
                    """() => ({
                        first_name: document.getElementById('first_name').value,
                        last_name: document.getElementById('last_name').value,
                        email: document.getElementById('email').value,
                        li_url: document.getElementById('li_url').value,
                        why_role: document.getElementById('why_role').value,
                        consent: document.getElementById('consent_box').checked,
                        work_auth: document.getElementById('work_auth').value,
                        resume_files: document.getElementById('resume_file').files.length,
                    })"""
                )
            )
            assert dom_vals["first_name"] == "Vansh-Approved"
            assert dom_vals["email"] == "vansh@dtu.example"
            assert dom_vals["why_role"] == "Local AI + Career OS fit."
            assert dom_vals["resume_files"] == 1
            # Untouched fields stay untouched!
            assert dom_vals["last_name"] == ""
            assert dom_vals["li_url"] == ""
            assert dom_vals["consent"] is False
            assert dom_vals["work_auth"] == ""

            # One-time token replay MUST fail!
            with pytest.raises(Exception):
                autofill_service.execute_autofill_session(
                    client.app.state.db,
                    settings,
                    sess.id,
                    SessionExecuteRequest(approval_token=tok),
                    allowed_loopback_origin=base_url,
                    registry=reg,
                )

            # Application lifecycle MUST NOT advance silently to 'applied' before P11.03 submission!
            app_detail = client.get(f"/api/v1/applications/{ids['application_id']}").json()
            assert app_detail["current_status"] == "shortlisted"

            # Test Pause -> Resume -> Cancel closes browser cleanly
            paused = autofill_service.pause_autofill_session(
                client.app.state.db, sess.id, SessionPauseRequest(reason="Checking consent box"), registry=reg
            )
            assert paused.status == "paused_for_human" and reg.is_live(sess.id) is True
            resumed = autofill_service.resume_autofill_session(
                client.app.state.db,
                settings,
                sess.id,
                SessionResumeRequest(confirm_human_step_completed=True, note="Done manual check"),
                registry=reg,
            )
            assert resumed.status == "filled_pending_review"
            autofill_service.cancel_autofill_session(
                client.app.state.db, sess.id, SessionCancelRequest(reason="Finished test"), registry=reg
            )
            assert reg.is_live(sess.id) is False

            # 2. Live DOM Schema Drift detection pauses before typing anything!
            sess_drift = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=snap.id),
                registry=reg,
            )
            e_drift = next(f for f in sess_drift.fields if f.stable_field_key == "email")
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess_drift.id}/fields",
                json={"decisions": [{"session_field_id": e_drift.id, "approval_status": "approved"}]},
            )
            tok_drift = client.post(
                f"/api/v1/automation/autofill/sessions/{sess_drift.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]

            state.serve_drifted = True
            drift_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess_drift.id,
                SessionExecuteRequest(approval_token=tok_drift),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert drift_res.status == "paused_for_human"
            assert drift_res.pause_reason_code == "schema_drift"
            reg.close_session(sess_drift.id)
            state.serve_drifted = False

            # 3. OTP wall detection pauses immediately & never types email or OTP!
            an_otp = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/apply_otp.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            sess_otp = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=an_otp.snapshot.id),
                registry=reg,
            )
            otp_email = next(f for f in sess_otp.fields if f.stable_field_key == "email")
            otp_f = next(f for f in sess_otp.fields if f.canonical_field_type == "otp_verification")
            assert otp_f.approval_status == "manual_required"
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess_otp.id}/fields",
                json={"decisions": [{"session_field_id": otp_email.id, "approval_status": "approved"}]},
            )
            tok_otp = client.post(
                f"/api/v1/automation/autofill/sessions/{sess_otp.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            otp_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess_otp.id,
                SessionExecuteRequest(approval_token=tok_otp),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert otp_res.status == "paused_for_human" and otp_res.pause_reason_code == "otp_detected"
            reg.close_session(sess_otp.id)

            # 4. Network mutation write trap (oninput POST) blocked cleanly without reaching server!
            an_auto = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/apply_autosave.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            sess_net = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=an_auto.snapshot.id),
                registry=reg,
            )
            net_em = next(f for f in sess_net.fields if f.stable_field_key == "email")
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess_net.id}/fields",
                json={"decisions": [{"session_field_id": net_em.id, "approval_status": "approved"}]},
            )
            tok_net = client.post(
                f"/api/v1/automation/autofill/sessions/{sess_net.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            net_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess_net.id,
                SessionExecuteRequest(approval_token=tok_net),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert net_res.status == "paused_for_human"
            assert net_res.pause_reason_code == "network_write_blocked"
            assert state.autosave_hits == 0
            reg.close_session(sess_net.id)

            # 5. Multi-step pauses on Step 1 and NEVER clicks Next!
            an_ms = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/apply_multistep.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            sess_ms = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=an_ms.snapshot.id),
                registry=reg,
            )
            ms_em = next(f for f in sess_ms.fields if f.canonical_field_type == "email")
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess_ms.id}/fields",
                json={"decisions": [{"session_field_id": ms_em.id, "approval_status": "approved"}]},
            )
            tok_ms = client.post(
                f"/api/v1/automation/autofill/sessions/{sess_ms.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            ms_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess_ms.id,
                SessionExecuteRequest(approval_token=tok_ms),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert ms_res.status == "paused_for_human" and ms_res.pause_reason_code == "multi_step_handoff"
            assert state.step2_hits == 0

            # 5b. Live browser validation failure (pattern mismatch) pauses at validation_error cleanly!
            an_val = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/apply_validation.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            sess_val = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=ids["application_id"], snapshot_id=an_val.snapshot.id),
                registry=reg,
            )
            pin_f = next(f for f in sess_val.fields if f.stable_field_key == "pin_code")
            client.patch(
                f"/api/v1/automation/autofill/sessions/{sess_val.id}/fields",
                json={
                    "decisions": [
                        {
                            "session_field_id": pin_f.id,
                            "approval_status": "approved",
                            "approved_value": "NOT_SIX_DIGITS",
                            "user_edited": True,
                        }
                    ]
                },
            )
            tok_val = client.post(
                f"/api/v1/automation/autofill/sessions/{sess_val.id}/approve",
                json={"confirm_exact_application": True, "confirm_values_reviewed": True},
            ).json()["approval_token"]
            val_res = autofill_service.execute_autofill_session(
                client.app.state.db,
                settings,
                sess_val.id,
                SessionExecuteRequest(approval_token=tok_val),
                allowed_loopback_origin=base_url,
                registry=reg,
            )
            assert val_res.status == "paused_for_human" and val_res.pause_reason_code == "validation_error"
            reg.close_session(sess_val.id)

            # 6. Crash / server restart recovery transitions active 'filling' cleanly
            with client.app.state.db.transaction() as conn:
                conn.execute("UPDATE autofill_sessions SET status = 'filling' WHERE id = ?;", (sess_ms.id,))
            rec_ids = autofill_service.recover_interrupted_sessions_on_startup(client.app.state.db)
            assert sess_ms.id in rec_ids
            assert autofill_service.get_autofill_session(client.app.state.db, sess_ms.id, registry=reg).status == "paused_for_human"
            assert state.post_hits == 0
    finally:
        reg.close_all()
        srv.shutdown()
        srv.server_close()
