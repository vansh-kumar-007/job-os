"""P12.03 Atomic Backups, Restore Drill, CSV/JSON Export, Security Audit & Full 20-Step E2E Verification."""

from __future__ import annotations

import csv
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import sqlite3
import threading
import zipfile

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from app.core.config import Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app
from app.schemas.autofill import (
    AutofillPrepareRequest,
    BatchFieldApprovalRequest,
    DocumentApprovalRequest,
    FieldApprovalUpdateItem,
    SessionApproveRequest,
    SessionExecuteRequest,
)
from app.schemas.form_analyzer import FormAnalyzeRequest
from app.schemas.submission import (
    BrowserVerifyRequest,
    PreSubmitReviewRequest,
    SubmissionHandoffRequest,
)
from app.schemas.system_hardening import BackupCreateRequest, BackupPolicyUpdateRequest, RestoreRequest
from app.services import (
    autofill_service,
    backup_service,
    form_analyzer_service,
    submission_verification_service,
)
from app.services.autofill_browser_manager import AutofillBrowserRegistry
from app.services.export_service import sanitize_csv_cell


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


def test_p12_03_backup_integrity_failure_shortage_retention_and_restore_drill(tmp_path: Path):
    client, settings = _make_client(tmp_path)
    with client:
        comp_id = client.post("/api/v1/companies", json={"name": "VaultCo"}).json()["id"]
        # Real vault file + excluded junk (.venv, node_modules, .env, temp_proof_)
        doc_path = settings.jobos_data_dir / "Companies" / "VaultCo" / "02_Resume" / "resume.pdf"
        doc_sha = _write_pdf(doc_path)
        (settings.jobos_data_dir / "Companies" / "VaultCo" / "node_modules").mkdir(parents=True, exist_ok=True)
        (settings.jobos_data_dir / "Companies" / "VaultCo" / "node_modules" / "skip.js").write_text("x", encoding="utf-8")
        (settings.jobos_data_dir / "Companies" / "VaultCo" / ".env").write_text("SECRET=should_skip", encoding="utf-8")

        # Configure retention=2
        backup_service.save_backup_policy(
            client.app.state.db,
            BackupPolicyUpdateRequest(retention_count=2, retention_days=30, min_free_disk_mb=10),
        )

        # Backup 1 verified (includes resume.pdf + auto-created VaultCo company workspace doc)
        b1 = client.post("/api/v1/system/backups/run").json()
        assert b1["status"] == "verified"
        assert b1["included_artifact_count"] >= 1
        manifest_file = settings.jobos_data_dir / b1["manifest_rel_path"]
        manifest_json = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest_paths = [f["rel_path"] for f in manifest_json["files"]]
        assert "artifacts/Companies/VaultCo/02_Resume/resume.pdf" in manifest_paths
        assert all("node_modules" not in p and ".env" not in p for p in manifest_paths)

        # Backup failure (simulated interrupt) + disk space shortage MUST preserve b1 cleanly!
        b_fail_int = backup_service.create_atomic_backup(
            client.app.state.db,
            client.app.state.vault,
            BackupCreateRequest(),
            simulate_interrupt_after_db=True,
        )
        assert b_fail_int.status == "failed"
        b_fail_disk = backup_service.create_atomic_backup(
            client.app.state.db,
            client.app.state.vault,
            BackupCreateRequest(),
            disk_free_override_bytes=512,
        )
        assert b_fail_disk.status == "failed"
        assert (settings.jobos_data_dir / b1["backup_rel_path"] / "manifest.json").is_file()

        # Retention pruning after creating b2 & b3 verified backups cleanly keeps latest 2
        b2 = client.post("/api/v1/system/backups/run").json()
        b3 = client.post("/api/v1/system/backups/run").json()
        assert b2["status"] == "verified" and b3["status"] == "verified"
        verified_list = [b for b in client.get("/api/v1/system/workspace").json()["backups"] if b["status"] == "verified"]
        assert len(verified_list) == 2

        # Missing DB-referenced file detection -> MUST mark 'incomplete' rather than 'verified'!
        with client.app.state.db.transaction() as conn:
            conn.execute(
                "INSERT INTO resume_documents (version_number, version_label, file_kind, original_filename, stored_rel_path, mime_type, file_size_bytes, sha256_checksum, uploaded_at, created_at) VALUES (1, 'v1', 'pdf', 'ghost.pdf', 'Career_Vault/Master_Resume/missing_ghost.pdf', 'application/pdf', 100, 'abc', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');"
            )
        b_missing = client.post("/api/v1/system/backups/run").json()
        assert b_missing["status"] == "incomplete"
        assert "Career_Vault/Master_Resume/missing_ghost.pdf" in b_missing["missing_files"]

        # Remove missing phantom ref cleanly & verify Restore safeguards + staging & new_directory drill against b3
        with client.app.state.db.transaction() as conn:
            conn.execute("DELETE FROM resume_documents;")

        # Reject active replacement without explicit phrase
        bad_act = client.post(
            "/api/v1/system/backups/restore",
            json={"backup_id": b3["backup_id"], "restore_mode": "active_replacement", "confirm_destructive_replacement": True, "confirmation_phrase": "WRONG"},
        )
        assert bad_act.status_code == 400

        # Execute staging_drill & new_directory restore verification cleanly
        drill = client.post(
            "/api/v1/system/backups/restore",
            json={"backup_id": b3["backup_id"], "restore_mode": "staging_drill"},
        )
        assert drill.status_code == 200
        d = drill.json()
        assert d["status"] == "staged_verified"
        assert d["manifest_verified"] is True
        assert d["db_integrity_ok"] is True
        assert d["fk_check_ok"] is True
        assert d["artifact_hashes_matched"] == d["total_artifacts_checked"]

        new_dir_res = client.post(
            "/api/v1/system/backups/restore",
            json={"backup_id": b3["backup_id"], "restore_mode": "new_directory", "target_new_dir": "safe_verify_dir"},
        ).json()
        assert new_dir_res["status"] == "staged_verified"
        restored_pdf = settings.jobos_data_dir / "Restored_Snapshots" / "safe_verify_dir" / "artifacts" / "Companies" / "VaultCo" / "02_Resume" / "resume.pdf"
        assert restored_pdf.is_file()
        assert hashlib.sha256(restored_pdf.read_bytes()).hexdigest() == doc_sha


def test_p12_03_csv_formula_injection_json_export_pii_gates_and_security_audit(tmp_path: Path):
    client, settings = _make_client(tmp_path)
    with client:
        # Insert dangerous spreadsheet payloads inside application notes & company name
        assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'=CMD")
        assert sanitize_csv_cell("  +SUM(1,2)").startswith("'  +SUM")
        assert sanitize_csv_cell("-2+3").startswith("'-2+3")
        assert sanitize_csv_cell("@HYPERLINK()").startswith("'@")

        comp_id = client.post("/api/v1/companies", json={"name": "SafeCorp", "notes": "Private company note"}).json()["id"]
        client.post(
            "/api/v1/contacts",
            json={
                "full_name": "Recruiter Alice",
                "category": "recruiter",
                "email": "alice@safecorp.example",
                "private_notes": "=CMD|'bad'!A0",
            },
        )

        # Must fail if PII confirmation checkbox omitted
        rejected = client.post(
            "/api/v1/system/exports/run",
            json={"export_format": "csv_bundle", "entities": ["contacts_and_interactions"], "include_private_notes": False, "confirm_pii_export": False, "preview_only": False},
        )
        assert rejected.status_code == 400

        # Default export excludes private_notes & email cleanly
        csv_no_pii = client.post(
            "/api/v1/system/exports/run",
            json={"export_format": "csv_bundle", "entities": ["contacts_and_interactions", "companies_and_jobs"], "include_private_notes": False, "confirm_pii_export": True, "preview_only": False},
        )
        assert csv_no_pii.status_code == 200
        zip_path = settings.jobos_data_dir / csv_no_pii.json()["output_rel_path"]
        with zipfile.ZipFile(zip_path, "r") as zf:
            contacts_csv = zf.read("contacts.csv").decode("utf-8")
            assert "alice@safecorp.example" not in contacts_csv
            assert "=CMD" not in contacts_csv

        # Opt-in private notes neutralizes formula injection in CSV cleanly
        csv_with_pii = client.post(
            "/api/v1/system/exports/run",
            json={"export_format": "csv_bundle", "entities": ["contacts_and_interactions"], "include_private_notes": True, "confirm_pii_export": True, "preview_only": False},
        ).json()
        with zipfile.ZipFile(settings.jobos_data_dir / csv_with_pii["output_rel_path"], "r") as zf:
            rows = list(csv.DictReader(io.StringIO(zf.read("contacts.csv").decode("utf-8"))))
            assert rows[0]["private_notes"].startswith("'=CMD")

        # Portable JSON excludes resume binaries/secrets and includes non-recoverable disclaimer
        json_exp = client.post(
            "/api/v1/system/exports/run",
            json={"export_format": "json", "entities": ["companies_and_jobs"], "include_private_notes": False, "confirm_pii_export": True, "preview_only": False},
        ).json()
        exported_doc = json.loads((settings.jobos_data_dir / json_exp["output_rel_path"]).read_text(encoding="utf-8"))
        assert "non_recoverable_notice" in exported_doc
        assert exported_doc["integrity_manifest"]["record_counts"]["companies_and_jobs"] >= 1

        # Security audit & release verification checks
        sec = client.post("/api/v1/system/security-audit/run").json()
        assert sec["critical_count"] == 0
        assert "NOT a dynamic penetration test" in sec["disclaimer"]
        assert any(f["finding_key"] == "local_host_and_http_auth_boundary" for f in sec["findings"])

        rel = client.post("/api/v1/system/release-verification/run").json()
        assert rel["failed_count"] == 0
        checks_by_key = {c["check_key"]: c for c in rel["checks"]}
        assert checks_by_key["db_fresh_migration"]["status"] == "passed"
        assert checks_by_key["db_live_integrity"]["status"] == "passed"
        assert checks_by_key["manual_live_ats_and_push"]["status"] == "manual_verification_required"


def test_p12_03_full_20_step_integrated_e2e_workflow(tmp_path: Path):
    """Execute Steps 1–20 across Phases 2–12 inside isolated tmp_path without touching live DB."""
    post_hits = 0

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/apply.html":
                html = """<!DOCTYPE html><html><head><title>Apply Backend</title></head><body>
                <form id="application_form" action="/submit_app" method="post" data-source="greenhouse">
                  <label for="first_name">First Name *</label>
                  <input id="first_name" name="job_application[first_name]" type="text" required />
                  <label for="email">Email *</label>
                  <input id="email" name="job_application[email]" type="email" required />
                  <label for="resume_file">Resume/CV *</label>
                  <input id="resume_file" name="job_application[resume]" type="file" accept=".pdf" required />
                  <button id="submit_btn" type="submit">Submit Application</button>
                </form></body></html>"""
                b = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if path == "/confirmation.html":
                html = """<!DOCTYPE html><html><head><title>Received</title></head><body>
                <div id="application_confirmation"><h1>Thank you for applying</h1>
                <p>Confirmation ID: <strong>E2E-CONF-7788</strong></p></div></body></html>"""
                b = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:
            nonlocal post_hits
            post_hits += 1
            length = int(self.headers.get("Content-Length") or "0")
            if length:
                _ = self.rfile.read(length)
            self.send_response(302)
            self.send_header("Location", "/confirmation.html")
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    reg = AutofillBrowserRegistry()

    try:
        client, settings = _make_client(tmp_path)
        with client:
            # 1-2. Profile, Company (auto workspace) & Job import
            client.put("/api/v1/profile", json={"full_name": "Vansh Kumar", "email": "vansh@dtu.example", "graduation_year": 2027, "degree": "B.Tech", "branch": "Civil Engineering", "cgpa": 8.5, "cgpa_scale": 10.0, "target_roles": ["Python Backend Developer"]})
            comp = client.post("/api/v1/companies", json={"name": "E2E Systems"}).json()
            assert (settings.jobos_data_dir / comp["workspace_rel_path"]).is_dir()
            job = client.post(
                "/api/v1/jobs",
                json={
                    "title": "Python Backend Developer",
                    "company_name": "E2E Systems",
                    "company_id": comp["id"],
                    "canonical_url": f"{base_url}/apply.html",
                    "jd_raw_text": "Requirements: Python, FastAPI, SQLite mandatory. B.Tech 2027 eligible.",
                },
            ).json()

            # 3-4. Verified skills & evidence + requirement mapping
            sk = client.post("/api/v1/skills", json={"display_name": "Python", "category": "language", "proficiency_level": "L4"}).json()["id"]
            client.post(f"/api/v1/skills/{sk}/evidence", json={"evidence_type": "project", "title": "JobOS", "reference_url_or_path": "https://github.com/vansh-kumar-007/job-os", "verification_status": "verified"})
            reqs = client.get(f"/api/v1/jobs/{job['id']}/requirements").json()["requirements"]
            assert len(reqs) >= 1

            # 5-6. Released tailored resume + passing PDF QA
            rel_pdf = f"Companies/E2E_Systems/02_Resume/job_{job['id']}_v1/tailored.pdf"
            rel_tex = f"Companies/E2E_Systems/02_Resume/job_{job['id']}_v1/tailored.tex"
            sha = _write_pdf(settings.jobos_data_dir / rel_pdf)
            tex_path = settings.jobos_data_dir / rel_tex
            tex_path.write_text("\\documentclass{article}\\begin{document}Vansh\\end{document}", encoding="utf-8")
            tex_sha = hashlib.sha256(tex_path.read_bytes()).hexdigest()
            with client.app.state.db.transaction() as conn:
                conn.execute(
                    "INSERT INTO resume_tailor_runs (job_id, company_id, provider, status, created_at, updated_at) VALUES (?, ?, 'deterministic', 'compiled', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                    (job["id"], comp["id"]),
                )
                tr_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
                conn.execute(
                    """
                    INSERT INTO resume_tailored_versions (
                        job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                        tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                        compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                        diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                        approved_by_user, version_status, approved_pdf_sha256, latest_qa_status, created_at
                    ) VALUES (?, ?, ?, 1, 'Companies/E2E_Systems/02_Resume/job_1_v1', ?, ?, 'bs', ?, ?, 'succeeded', 'd', 'c', 'e', 'm', 1, 'released', ?, 'passed', '2026-12-01T00:00:00Z');
                    """,
                    (job["id"], tr_id, comp["id"], rel_tex, tex_sha, rel_pdf, sha, sha),
                )
                ver_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
                conn.execute(
                    "INSERT INTO pdf_qa_runs (target_kind, tailored_version_id, job_id, pdf_rel_path, pdf_sha256, overall_status, coverage_report_json, summary_text, created_at) VALUES ('tailored_version', ?, ?, ?, ?, 'passed', '{\"coverage_pct\": 100}', 'OK', '2026-12-01T00:00:00Z');",
                    (ver_id, job["id"], rel_pdf, sha),
                )
                qa_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
                conn.execute("UPDATE resume_tailored_versions SET latest_qa_run_id = ? WHERE id = ?;", (qa_id, ver_id))

            # 7-8. Create Application + record lifecycle transition -> shortlisted
            app_obj = client.post(
                "/api/v1/applications",
                json={"job_id": job["id"], "initial_status": "discovered", "application_url": f"{base_url}/apply.html", "resume_version_ref": f"tailored:{ver_id}"},
            ).json()
            assert client.post(f"/api/v1/applications/{app_obj['id']}/transition", json={"to_status": "shortlisted"}).status_code == 200

            # 9-10. Recruiter contact + interaction + truthful outreach draft
            ct = client.post("/api/v1/contacts", json={"full_name": "Neha Rao", "category": "recruiter", "primary_company_id": comp["id"]}).json()
            client.post(f"/api/v1/contacts/{ct['id']}/interactions", json={"company_id": comp["id"], "job_id": job["id"], "application_id": app_obj["id"], "interaction_at": "2026-12-02T09:00:00Z", "channel": "email", "direction": "outgoing", "interaction_type": "email_sent", "summary": "Intro sent"})
            draft_res = client.post("/api/v1/outreach/drafts", json={"contact_id": ct["id"], "job_id": job["id"], "application_id": app_obj["id"], "purpose": "referral_request", "channel": "email", "tone": "professional_direct"})
            assert draft_res.status_code == 200
            assert draft_res.json()["draft"]["id"] >= 1

            # 11-12. Learning Track + Mock Interview 1-question start
            tr_res = client.post("/api/v1/learning/tracks/starter", json={"canonical_key": "python", "display_name": "Python", "job_ids": [job["id"]]})
            assert tr_res.status_code in (200, 201)
            mock_res = client.post("/api/v1/interviews/sessions/start", json={"mode": "python", "difficulty": "beginner", "question_count": 1})
            assert mock_res.status_code == 201
            assert mock_res.json()["current_question"] is not None

            # 13-15. Form Analyzer -> Approval-gated Autofill -> Stops before Submit!
            an = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(job_id=job["id"], application_id=app_obj["id"], target_url=f"{base_url}/apply.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            sess = autofill_service.prepare_autofill_session(
                client.app.state.db,
                settings,
                AutofillPrepareRequest(application_id=app_obj["id"], snapshot_id=an.snapshot.id, visible_browser=False),
                registry=reg,
            )
            updates: list[FieldApprovalUpdateItem] = []
            resume_fid: int | None = None
            for f in sess.fields:
                if f.is_upload_field:
                    resume_fid = f.id
                elif f.proposed_value:
                    updates.append(
                        FieldApprovalUpdateItem(
                            session_field_id=f.id,
                            approval_status="approved",
                            approved_value=f.proposed_value,
                        )
                    )
            if updates:
                autofill_service.update_field_approvals(
                    client.app.state.db,
                    sess.id,
                    BatchFieldApprovalRequest(decisions=updates),
                )
            assert resume_fid is not None
            autofill_service.select_approved_document(
                client.app.state.db,
                settings,
                sess.id,
                DocumentApprovalRequest(
                    session_field_id=resume_fid,
                    document_kind="resume_tailored_version",
                    source_record_id=ver_id,
                    approve=True,
                ),
            )
            tok = autofill_service.approve_autofill_session(
                client.app.state.db,
                settings,
                sess.id,
                SessionApproveRequest(confirm_exact_application=True, confirm_values_reviewed=True),
                registry=reg,
            ).approval_token
            exec_res = autofill_service.execute_autofill_session(
                client.app.state.db, settings, sess.id, SessionExecuteRequest(approval_token=tok), allowed_loopback_origin=base_url, registry=reg
            )
            assert exec_res.status == "filled_pending_review"
            assert post_hits == 0

            # 16. Handoff -> human clicks submit -> verify confirmation ID & screenshot proof -> app moves to 'applied'
            submission_verification_service.preview_pre_submit_review(client.app.state.db, PreSubmitReviewRequest(application_id=app_obj["id"], autofill_session_id=sess.id))
            vh = submission_verification_service.authorize_manual_submission_handoff(
                client.app.state.db,
                SubmissionHandoffRequest(application_id=app_obj["id"], autofill_session_id=sess.id, confirm_application_reviewed=True, authorize_post_observation=True, allowed_form_action_path="/submit_app"),
                registry=reg,
            )
            reg.get_actor(sess.id).call(lambda ctx: (lambda p: p.locator("#submit_btn").click())(ctx["page"]))
            assert post_hits == 1
            ws_sub = submission_verification_service.get_submission_workspace(client.app.state.db, application_id=app_obj["id"], registry=reg)
            ver = submission_verification_service.verify_browser_submission(
                client.app.state.db, settings, ws_sub.latest_verification.id, BrowserVerifyRequest(user_confirmed_submitted=True, capture_screenshot_preview=True, update_application_lifecycle=True), registry=reg
            )
            assert ver.verification_state == "verified_submitted"
            assert ver.confirmation_id == "E2E-CONF-7788"

            # 17. Run P12.01 Analytics + P12.02 Readiness
            ca = client.get("/api/v1/analytics/career/dashboard").json()
            assert ca["summary"]["applications_confirmed_submitted"] == 1
            rd = client.get("/api/v1/readiness/overview").json()
            assert rd["readiness"]["score_pct"] > 0

            # 18-20. Hot Backup -> Isolated Restore Drill -> Compare DB counts & PDF SHA-256!
            bkp = client.post("/api/v1/system/backups/run").json()
            assert bkp["status"] == "verified"
            drill = client.post("/api/v1/system/backups/restore", json={"backup_id": bkp["backup_id"], "restore_mode": "new_directory", "target_new_dir": "e2e_restored"}).json()
            assert drill["status"] == "staged_verified"
            assert drill["report"]["table_counts"]["applications"] == 1
            restored_pdf = settings.jobos_data_dir / "Restored_Snapshots" / "e2e_restored" / "artifacts" / rel_pdf
            assert hashlib.sha256(restored_pdf.read_bytes()).hexdigest() == sha

            # Release verification summary endpoint + CLI backup runner (isolated)
            rel_res = client.post("/api/v1/system/release-verification/run")
            assert rel_res.status_code == 200
            assert rel_res.json()["overall_status"] in ("passed", "passed_with_manual_notes")
            assert rel_res.json()["passed_count"] >= 4
            import app.cli_backup as cli_backup_mod

            orig_get_settings = cli_backup_mod.get_settings
            cli_backup_mod.get_settings = lambda: settings
            try:
                assert cli_backup_mod.main() == 0
            finally:
                cli_backup_mod.get_settings = orig_get_settings
    finally:
        reg.close_all()
        srv.shutdown()
