"""P11.01 Strictly Read-Only Playwright ATS Form Analyzer Integration, Security & E2E Tests."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import threading
from typing import Iterator

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app
from app.schemas.form_analyzer import FormAnalyzeRequest
from app.services import form_analyzer_service
from app.services.form_dom_extractor import detect_ats_platform

# --- Representative Local HTML Fixtures ---

GREENHOUSE_V1_HTML = """<!DOCTYPE html>
<html><head><title>Apply for Backend Intern at Nimbus</title></head>
<body>
  <form id="application_form" action="https://boards.greenhouse.io/nimbus/jobs/101" data-source="greenhouse">
    <input type="hidden" name="authenticity_token" value="SECRET-CSRF-TOKEN-NEVER-STORE" />
    <section>
      <h2>Applicant Information</h2>
      <div class="field">
        <label for="first_name">First Name *</label>
        <input id="first_name" name="job_application[first_name]" type="text" required maxlength="80" value="PREFILLED_APPLICANT_SECRET_VALUE" />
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
        <label for="phone">Phone</label>
        <input id="phone" name="job_application[phone]" type="tel" />
      </div>
      <div class="field">
        <label for="linkedin_url">LinkedIn Profile (Optional)</label>
        <input id="linkedin_url" name="job_application[linkedin]" type="url" />
      </div>
      <div class="field">
        <label for="unlabeled_code_input"></label>
        <input id="unlabeled_code_input" name="custom_ref" type="text" />
      </div>
    </section>
    <section>
      <h2>Documents</h2>
      <div class="field">
        <label for="resume_file">Resume/CV *</label>
        <input id="resume_file" name="job_application[resume]" type="file" required accept=".pdf,.docx" />
        <small>Maximum file size: 5 MB</small>
      </div>
    </section>
    <section>
      <h2>Work Authorization &amp; Screening</h2>
      <div class="field">
        <label for="sponsorship">Will you now or in the future require visa sponsorship? *</label>
        <select id="sponsorship" name="job_application[sponsorship]" required>
          <option value="">-- Select --</option>
          <option value="yes">Yes</option>
          <option value="no">No</option>
        </select>
      </div>
      <fieldset>
        <legend>Are you open to relocating? (Optional)</legend>
        <label><input type="radio" name="reloc_choice" value="yes" /> Yes</label>
        <label><input type="radio" name="reloc_choice" value="no" /> No</label>
      </fieldset>
      <div class="field" style="display:none" data-conditional="reloc_details">
        <label for="cond_city">Preferred Relocation City</label>
        <input id="cond_city" name="cond_city" type="text" />
      </div>
    </section>
    <section>
      <h2>Voluntary Self-Identification (EEOC)</h2>
      <div class="field">
        <label for="gender_opt">Gender</label>
        <select id="gender_opt" name="gender_opt">
          <option value="">Please select</option>
          <option value="decline">Decline to self-identify</option>
        </select>
      </div>
      <div class="field">
        <label for="skills_box">Technical Skills</label>
        <div id="skills_box" role="combobox" aria-label="Technical Skills" aria-multiselectable="true">
          <div role="option">Python</div>
          <div role="option">SQLite</div>
        </div>
      </div>
      <canvas aria-label="Digital Signature Pad" width="200" height="60"></canvas>
    </section>
    <button id="submit_app" type="submit">Submit Application</button>
  </form>
  <script>
    window.__readOnlyAudit = { inputs: 0, changes: 0, submits: 0, clicks: 0 };
    document.addEventListener("input", () => window.__readOnlyAudit.inputs++);
    document.addEventListener("change", () => window.__readOnlyAudit.changes++);
    document.addEventListener("submit", (e) => { e.preventDefault(); window.__readOnlyAudit.submits++; });
    document.addEventListener("click", () => window.__readOnlyAudit.clicks++);
  </script>
</body></html>"""

GREENHOUSE_V2_HTML = GREENHOUSE_V1_HTML.replace(
    '<label for="phone">Phone</label>',
    '<label for="phone">Mobile Phone</label>',
).replace(
    '<input id="linkedin_url" name="job_application[linkedin]" type="url" />',
    '<input id="linkedin_url" name="job_application[linkedin]" type="url" required />',
).replace(
    '<option value="no">No</option>',
    '<option value="no">No</option>\n          <option value="unsure">Prefer not to say</option>',
).replace(
    '<input id="first_name" name="job_application[first_name]" type="text" required maxlength="80" value="PREFILLED_APPLICANT_SECRET_VALUE" />',
    '<input id="first_name" name="job_application[first_name]" type="text" required maxlength="120" value="PREFILLED_APPLICANT_SECRET_VALUE" />',
).replace(
    "</section>\n    <section>\n      <h2>Documents</h2>",
    '  <div class="field"><label for="portfolio_url">Portfolio URL</label><input id="portfolio_url" name="portfolio_url" type="url" /></div>\n    </section>\n    <section>\n      <h2>Documents</h2>',
)

LEVER_HTML = """<!DOCTYPE html>
<html><head><title>Lever Application</title></head>
<body>
  <form class="application-form" data-qa="application-form" action="https://jobs.lever.co/acme/apply">
    <div class="application-field">
      <label class="application-label" for="lv_name">Full name ✱</label>
      <input id="lv_name" name="name" type="text" required />
    </div>
    <div class="application-field">
      <label class="application-label" for="lv_email">Email ✱</label>
      <input id="lv_email" name="email" type="email" required />
    </div>
    <div class="application-field">
      <label class="application-label" for="lv_org">Current company</label>
      <input id="lv_org" name="org" type="text" />
    </div>
    <div class="application-field">
      <label class="application-label" for="lv_li">LinkedIn URL</label>
      <input id="lv_li" name="urls[LinkedIn]" type="url" />
    </div>
    <button type="submit">Submit application</button>
  </form>
</body></html>"""

ASHBY_HTML = """<!DOCTYPE html>
<html><head><title>Ashby Posting</title></head>
<body>
  <div id="ashby-app" data-testid="ashby-application">
    <form action="https://jobs.ashbyhq.com/synth/apply">
      <label for="ash_name">Name *</label>
      <input id="ash_name" name="_systemfield_name" type="text" required />
      <label for="ash_grad">Graduation Year</label>
      <input id="ash_grad" name="grad_year" type="number" min="2020" max="2032" />
      <label for="ash_auth">Are you legally authorized to work in India? *</label>
      <select id="ash_auth" name="work_auth" required>
        <option value="yes">Yes</option>
        <option value="no">No</option>
      </select>
    </form>
  </div>
</body></html>"""

EMBEDDED_HOST_HTML = """<!DOCTYPE html>
<html><head><title>Custom Careers</title></head>
<body>
  <h1>Engineering Careers at Custom Co</h1>
  <iframe id="grnhse_iframe" src="/greenhouse_v1.html" width="900" height="600"></iframe>
</body></html>"""

MULTISTEP_HTML = """<!DOCTYPE html>
<html><head><title>Multi-step Form</title></head>
<body>
  <div id="ashby-app">
    <div role="progressbar" aria-valuenow="1" aria-valuemax="3">Step 1 of 3</div>
    <form action="https://jobs.ashbyhq.com/multi/apply">
      <label for="ms_name">Full Name *</label>
      <input id="ms_name" type="text" required />
      <button type="button">Next</button>
    </form>
  </div>
</body></html>"""

LOGIN_WALL_HTML = """<!DOCTYPE html>
<html><head><title>Sign In Required</title></head>
<body>
  <form action="/login">
    <label for="u_email">Work Email</label>
    <input id="u_email" type="email" required />
    <label for="u_pw">Password</label>
    <input id="u_pw" type="password" required />
    <button type="submit">Sign in</button>
  </form>
</body></html>"""

CAPTCHA_HTML = """<!DOCTYPE html>
<html><head><title>Verify Human</title></head>
<body>
  <div class="g-recaptcha">Please verify you are human</div>
</body></html>"""

UNSUPPORTED_EMPTY_HTML = """<!DOCTYPE html>
<html><head><title>Marketing Page</title></head>
<body><h1>Welcome to Our Company</h1><p>Open positions loading dynamically elsewhere.</p></body></html>"""


class _FixtureState:
    post_hits: int = 0
    step2_hits: int = 0


def _start_fixture_server() -> tuple[ThreadingHTTPServer, str, _FixtureState]:
    state = _FixtureState()
    routes = {
        "/greenhouse_v1.html": GREENHOUSE_V1_HTML,
        "/greenhouse_v2.html": GREENHOUSE_V2_HTML,
        "/lever.html": LEVER_HTML,
        "/ashby.html": ASHBY_HTML,
        "/embedded_host.html": EMBEDDED_HOST_HTML,
        "/multistep.html": MULTISTEP_HTML,
        "/login_wall.html": LOGIN_WALL_HTML,
        "/captcha_gate.html": CAPTCHA_HTML,
        "/boards.greenhouse.io/empty": UNSUPPORTED_EMPTY_HTML,
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/redirect_ssrf":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
                return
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
            state.post_hits += 1
            self.send_response(200)
            self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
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


def _seed_candidate_vault(client: TestClient) -> dict[str, int]:
    client.put(
        "/api/v1/profile",
        json={
            "full_name": "Vansh Kumar",
            "email": "vansh@dtu.example",
            "github_url": "https://github.com/vansh-kumar-007",
            "linkedin_url": "https://www.linkedin.com/in/vansh-kumar-007",
            "university": "Delhi Technological University",
            "degree": "B.Tech",
            "branch": "Software Engineering",
            "graduation_year": 2027,
            "work_authorization": "Authorized in India",
        },
    )
    # Verified Python L4 vs L0 Rust (excluded!)
    client.post(
        "/api/v1/skills",
        json={"display_name": "Python", "category": "language", "proficiency_level": "L4"},
    )
    client.post(
        "/api/v1/skills",
        json={"display_name": "Rust", "category": "language", "proficiency_level": "L0"},
    )
    comp = client.post("/api/v1/companies", json={"name": "Nimbus AI"}).json()
    job = client.post(
        "/api/v1/jobs",
        json={
            "title": "Backend Engineer Intern",
            "company_name": "Nimbus AI",
            "company_id": comp["id"],
            "canonical_url": "https://boards.greenhouse.io/nimbusai/jobs/101?token=supersecret&gh_jid=101",
            "jd_raw_text": "Python & SQLite backend role.",
        },
    ).json()
    app = client.post(
        "/api/v1/applications",
        json={
            "job_id": job["id"],
            "initial_status": "shortlisted",
            "application_url": "https://boards.greenhouse.io/nimbusai/jobs/101?gh_jid=101",
        },
    ).json()
    return {"company_id": int(comp["id"]), "job_id": int(job["id"]), "application_id": int(app["id"])}


def test_p11_01_url_security_ssrf_redirects_and_browser_probe(tmp_path: Path):
    client, settings = _make_client(tmp_path)
    ids = _seed_candidate_vault(client)

    with client:
        # 1. Browser status endpoint works cleanly without downloading binaries
        bst = client.get("/api/v1/automation/form-analyzer/browser-status")
        assert bst.status_code == 200
        assert bst.json()["is_ready"] is True

        # 2. Target preview shows job/application URLs with tokens redacted
        prev = client.get(
            f"/api/v1/automation/form-analyzer/preview-target?job_id={ids['job_id']}&application_id={ids['application_id']}"
        ).json()
        assert len(prev["candidate_urls"]) >= 2
        assert any("[REDACTED]" in c["url_redacted"] for c in prev["candidate_urls"])
        assert prev["hinted_platform"] == "greenhouse"

        # 3. Attempting analysis WITHOUT explicit navigation confirmation returns 400
        no_conf = client.post(
            "/api/v1/automation/form-analyzer/analyze",
            json={
                "job_id": ids["job_id"],
                "target_url": "https://boards.greenhouse.io/nimbusai/jobs/101",
                "confirm_target_navigation": False,
            },
        )
        assert no_conf.status_code == 400

        # 4. SSRF / non-HTTPS / unsafe schemes / private IPs strictly blocked!
        for bad_url in (
            "http://boards.greenhouse.io/nimbus/jobs/1",
            "http://127.0.0.1:8000/secret",
            "https://localhost/admin",
            "https://169.254.169.254/latest/meta-data/",
            "https://10.0.0.5/careers",
            "file:///C:/Windows/System32/drivers/etc/hosts",
            "data:text/html,<form></form>",
        ):
            res = client.post(
                "/api/v1/automation/form-analyzer/analyze",
                json={
                    "job_id": ids["job_id"],
                    "target_url": bad_url,
                    "confirm_target_navigation": True,
                },
            )
            assert res.status_code == 200
            assert res.json()["run"]["status"] == "blocked_ssrf"
            assert res.json()["snapshot"] is None

        # 5. DNS rebinding target -> blocked!
        dns_res = form_analyzer_service.analyze_application_form(
            client.app.state.db,
            settings,
            FormAnalyzeRequest(
                job_id=ids["job_id"],
                target_url="https://rebinding.example/apply",
                confirm_target_navigation=True,
            ),
            dns_resolver=lambda _host: ["192.168.10.20"],
        )
        assert dns_res.run.status == "blocked_ssrf"
        assert dns_res.snapshot is None

        # 6. Platform detector must NEVER mark supported purely because URL mentions greenhouse!
        plat, conf, sup, req_man, _ = detect_ats_platform(
            "https://boards.greenhouse.io/fake",
            [{"signatures": {}, "controls": []}],
        )
        assert plat == "greenhouse"
        assert sup is False
        assert req_man is True


def test_p11_01_real_playwright_fixtures_all_ats_safeguards_and_e2e_diff(tmp_path: Path):
    srv, base_url, state = _start_fixture_server()
    try:
        client, settings = _make_client(tmp_path)
        ids = _seed_candidate_vault(client)

        with client:
            # 1. Greenhouse v1 inspection via REAL Playwright headless browser
            r1 = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/greenhouse_v1.html?token=SECRET_URL_TOK&gh_jid=101",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            assert r1.run.status in ("succeeded", "partial")
            assert r1.run.detected_platform == "greenhouse"
            assert r1.run.is_supported is True
            assert "[REDACTED]" in r1.run.requested_url_redacted
            snap1 = r1.snapshot
            assert snap1 is not None
            assert snap1.snapshot_version == 1
            assert snap1.required_fields_count >= 4
            assert snap1.required_file_uploads_count == 1
            assert snap1.unsupported_controls_count >= 1
            assert "voluntary_demographic" in snap1.summary_groups
            assert "document_uploads" in snap1.summary_groups
            assert state.post_hits == 0

            # Verify ZERO hidden CSRF values or prefilled values were persisted anywhere in DB!
            raw_db_text = json.dumps(snap1.model_dump())
            assert "SECRET-CSRF-TOKEN-NEVER-STORE" not in raw_db_text
            assert "PREFILLED_APPLICANT_SECRET_VALUE" not in raw_db_text
            assert "SECRET_URL_TOK" not in raw_db_text

            # Verify sensitive fields NEVER auto-select answers & Rust L0 is excluded!
            by_key = {f.stable_field_key: f for f in snap1.fields}
            assert by_key["email"].mapping.mapping_status == "high_confidence"
            assert by_key["email"].mapping.preview_value_hint == "vansh@dtu.example"
            assert by_key["first_name"].mapping.mapping_status == "medium_confidence"
            assert by_key["resume_file"].accepted_file_types == [".pdf", ".docx"]
            assert by_key["resume_file"].file_max_size_hint == "5 MB"
            assert by_key["resume_file"].mapping.mapping_status == "unmapped"
            assert by_key["sponsorship"].mapping.is_sensitive_field is True
            assert by_key["sponsorship"].mapping.mapping_status == "requires_user_confirmation"
            assert by_key["sponsorship"].mapping.suggested_source_entity == "sensitive_manual_only"
            assert by_key["gender_opt"].mapping.is_sensitive_field is True
            assert "Rust" not in json.dumps(by_key["skills_box"].model_dump())

            # 2. User corrects a mapping & marks snapshot v1 reviewed
            f_unlabeled = by_key["unlabeled_code_input"]
            assert f_unlabeled.requires_manual_review is True
            upd = client.patch(
                f"/api/v1/automation/form-analyzer/snapshots/{snap1.id}/fields/{f_unlabeled.id}/mapping",
                json={
                    "user_decision": "corrected",
                    "user_source_entity": "candidate_profile",
                    "user_source_field": "github_url",
                    "user_override_note": "Employer asks for code sample URL",
                },
            )
            assert upd.status_code == 200
            upd_map = {f["id"]: f["mapping"] for f in upd.json()["fields"]}[f_unlabeled.id]
            assert upd_map["user_decision"] == "corrected"
            assert upd_map["user_source_field"] == "github_url"

            rev = client.post(
                f"/api/v1/automation/form-analyzer/snapshots/{snap1.id}/review",
                json={"review_status": "reviewed", "note": "Reviewed before P11.02"},
            )
            assert rev.status_code == 200 and rev.json()["review_status"] == "reviewed"

            # Add an original uploaded PDF into Resume Vault before v2 so upload mapping activates cleanly!
            with client.app.state.db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO resume_documents (
                        version_number, version_label, file_kind, original_filename, stored_rel_path,
                        mime_type, file_size_bytes, sha256_checksum, extraction_status, uploaded_at, created_at
                    ) VALUES (1, 'v1', 'pdf', 'Vansh_Resume.pdf', 'Career_Vault/Master_Resume/Original/Original_Resume.pdf',
                              'application/pdf', 12345, 'sha256dummy', 'completed', '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z');
                    """
                )
                pdf_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
                conn.execute(
                    """
                    INSERT INTO resume_document_pairs (
                        version_number, version_label, title, pdf_doc_id, is_active, consistency_status, created_at, updated_at
                    ) VALUES (1, 'v1', 'Master Resume', ?, 1, 'single_file_only', '2026-12-10T10:00:00Z', '2026-12-10T10:00:00Z');
                    """,
                    (pdf_id,),
                )

            # 3. Rerun on changed greenhouse_v2.html -> v1 stays 'reviewed' + becomes stale, v2 computes exact diff!
            r2 = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(
                    job_id=ids["job_id"],
                    application_id=ids["application_id"],
                    target_url=f"{base_url}/greenhouse_v2.html",
                    confirm_target_navigation=True,
                ),
                allowed_loopback_origin=base_url,
            )
            snap2 = r2.snapshot
            assert snap2 is not None and snap2.snapshot_version == 2
            by_key2 = {f.stable_field_key: f for f in snap2.fields}
            assert by_key2["resume_file"].mapping.mapping_status == "requires_user_confirmation"
            assert by_key2["resume_file"].mapping.preview_value_hint == "Vansh_Resume.pdf"
            assert snap2.diff_from_parent is not None
            assert snap2.diff_from_parent.schema_changed is True
            assert any(f["stable_field_key"] == "portfolio_url" for f in snap2.diff_from_parent.added_fields)
            assert any(c["new_label"] == "Mobile Phone" for c in snap2.diff_from_parent.label_changes)
            assert any(c["stable_field_key"] == "linkedin_url" and c["new_required"] == "required" for c in snap2.diff_from_parent.required_changes)
            assert any(c["stable_field_key"] == "sponsorship" and "Prefer not to say" in c["added_options"] for c in snap2.diff_from_parent.option_changes)

            # Reviewed parent v1 preserved intact AND marked stale!
            old_snap1 = client.get(f"/api/v1/automation/form-analyzer/snapshots/{snap1.id}").json()
            assert old_snap1["review_status"] == "reviewed"
            assert old_snap1["is_stale"] is True

            # 4. Lever & Ashby real Playwright inspections + Embedded iframe inspection
            lv_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/lever.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert lv_res.run.detected_platform == "lever" and lv_res.run.is_supported is True
            assert any(f.canonical_field_type == "linkedin_url" for f in lv_res.snapshot.fields)

            ash_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/ashby.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert ash_res.run.detected_platform == "ashby" and ash_res.run.is_supported is True
            grad_f = next(f for f in ash_res.snapshot.fields if f.canonical_field_type == "graduation_year")
            assert grad_f.numeric_min == 2020 and grad_f.numeric_max == 2032
            assert grad_f.mapping.preview_value_hint == "2027"

            emb_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/embedded_host.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert emb_res.run.detected_platform == "greenhouse"
            assert any(f.is_embedded_frame for f in emb_res.snapshot.fields)

            # 5. Multi-step stops on Step 1 without clicking Next!
            ms_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/multistep.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert ms_res.run.status == "partial"
            assert ms_res.snapshot.has_uninspected_steps is True
            assert ms_res.snapshot.detected_step_label == "Step 1 of 3"

            # 6. Login wall & CAPTCHA & unsupported empty page & unsafe redirect stopped cleanly!
            login_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/login_wall.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert login_res.run.status == "login_required" and login_res.snapshot is None

            cap_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/captcha_gate.html", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert cap_res.run.status == "blocked_captcha" and cap_res.snapshot is None

            uns_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/boards.greenhouse.io/empty", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert uns_res.run.status == "unsupported" and uns_res.run.is_supported is False

            redir_res = form_analyzer_service.analyze_application_form(
                client.app.state.db,
                settings,
                FormAnalyzeRequest(target_url=f"{base_url}/redirect_ssrf", confirm_target_navigation=True),
                allowed_loopback_origin=base_url,
            )
            assert redir_res.run.status == "blocked_ssrf"
            assert state.post_hits == 0  # Strictly zero submissions across all fixtures!

            # 7. Append-only audit trigger verified
            with pytest.raises(sqlite3.IntegrityError):
                with client.app.state.db.transaction() as conn:
                    conn.execute("DELETE FROM form_analysis_audit_logs WHERE snapshot_id = ?;", (snap1.id,))
    finally:
        srv.shutdown()
        srv.server_close()
