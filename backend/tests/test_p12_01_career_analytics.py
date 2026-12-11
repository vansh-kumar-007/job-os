"""P12.01 Conversion, Role/Source/Resume-Version & Response-Time Analytics Tests."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.main import create_app
from app.services import career_analytics_service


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


def test_p12_01_empty_database_and_date_validation(tmp_path: Path):
    client, _ = _make_client(tmp_path)
    with client:
        res = client.get("/api/v1/analytics/career/dashboard")
        assert res.status_code == 200
        d = res.json()
        assert d["summary"]["jobs_discovered"] == 0
        assert d["summary"]["applications_started"] == 0
        assert d["summary"]["applications_confirmed_submitted"] == 0
        for tr in d["funnel_transitions"]:
            assert tr["numerator"] == 0
            assert tr["denominator"] == 0
            assert tr["rate_pct"] is None
            assert tr["status"] == "unavailable_insufficient_data"
        assert len(d["data_quality"]["warnings"]) >= 1

        bad = client.get("/api/v1/analytics/career/dashboard?period_preset=custom")
        assert bad.status_code == 400
        bad_range = client.get(
            "/api/v1/analytics/career/dashboard?date_from=2026-12-10&date_to=2026-12-01"
        )
        assert bad_range.status_code == 400


def test_p12_01_full_conversions_no_double_counting_sources_resumes_and_response_times(
    tmp_path: Path,
):
    client, _ = _make_client(tmp_path)
    with client:
        comp_id = client.post("/api/v1/companies", json={"name": "Nimbus AI"}).json()["id"]

        # Create 5 diverse jobs covering roles & sources:
        # J1: Python Developer (from Remotive feed + hosted on Greenhouse), App A1 applied->screen->tech->hr->offer(accepted)
        j1 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Junior Python Engineer",
                "company_name": "Nimbus AI",
                "company_id": comp_id,
                "canonical_url": "https://boards.greenhouse.io/nimbus/jobs/101",
                "jd_raw_text": "Python FastAPI SQLite testing",
                "import_method": "manual_paste",
            },
        ).json()["id"]
        # J2: Machine Learning Intern (CSV import + Lever ATS), App A2 applied -> unanswered!
        j2 = client.post(
            "/api/v1/jobs",
            json={
                "title": "Machine Learning Engineer",
                "company_name": "Nimbus AI",
                "company_id": comp_id,
                "canonical_url": "https://jobs.lever.co/nimbus/202",
                "jd_raw_text": "PyTorch ML evaluation",
                "import_method": "manual_paste",
            },
        ).json()["id"]
        # J3: Ambiguous title -> Unclassified, App A3 applied -> rejected (with applied_at -> rejected_at)
        j3_res = client.post(
            "/api/v1/jobs",
            json={
                "title": "Graduate Rotational Associate",
                "company_name": "Nimbus AI",
                "company_id": comp_id,
                "jd_raw_text": "General engineering trainee rotation track",
                "import_method": "manual_entry",
            },
        )
        assert j3_res.status_code == 201
        j3 = j3_res.json()["id"]
        # J4: Pre-apply draft + autofill stopped (MUST NOT count as submitted!) + uncertain submission_status_unknown
        j4_res = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend Engineer",
                "company_name": "Nimbus AI",
                "company_id": comp_id,
                "jd_raw_text": "Backend API PostgreSQL distributed systems",
                "import_method": "url_fetch",
            },
        )
        assert j4_res.status_code == 201
        j4 = j4_res.json()["id"]
        # J5: Unshortlisted job with Unknown/Unrecorded source entry
        j5_res = client.post(
            "/api/v1/jobs",
            json={
                "title": "Systems Analyst",
                "company_name": "Nimbus AI",
                "company_id": comp_id,
                "jd_raw_text": "Enterprise systems support and operations",
                "import_method": "manual_paste",
            },
        )
        assert j5_res.status_code == 201
        j5 = j5_res.json()["id"]

        with client.app.state.db.transaction() as conn:
            # Attribution links for J1 (Remotive + Greenhouse ATS), J2 (CSV import), J5 (explicit unknown source)
            conn.execute(
                "INSERT INTO job_feed_sources (provider, display_name, enabled, availability_status, base_url, docs_url, attribution_text, attribution_url, created_at, updated_at) VALUES ('remotive', 'Remotive', 1, 'available', 'https://remotive.com', 'https://remotive.com', 'Remotive', 'https://remotive.com', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');"
            )
            conn.execute(
                "INSERT INTO job_source_links (job_id, source_provider, external_job_id, source_payload_hash, first_seen_at, last_seen_at, last_synced_at) VALUES (?, 'remotive', 'rem-101', 'h1', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j1,),
            )
            conn.execute(
                "INSERT INTO csv_import_batches (filename, encoding, total_rows, valid_rows, status, created_at) VALUES ('roles.csv', 'utf-8', 1, 1, 'completed', '2026-12-01T00:00:00Z');"
            )
            batch_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO csv_import_rows (batch_id, row_number, raw_row_json, validation_status, imported_job_id, outcome) VALUES (?, 1, '{}', 'valid', ?, 'imported');",
                (batch_id, j2),
            )
            conn.execute(
                "INSERT INTO job_sources (job_id, source_name, fetch_status, fetched_at) VALUES (?, 'unknown', 'manual_paste', '2026-12-01T00:00:00Z');",
                (j5,),
            )

            # Resume versions: rv1 approved+released & linked to A1; rv2 created-only & NOT linked anywhere (must stay 0 submitted!)
            conn.execute(
                "INSERT INTO resume_tailor_runs (job_id, company_id, provider, status, created_at, updated_at) VALUES (?, ?, 'deterministic', 'compiled', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (j1, comp_id),
            )
            tr_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                """
                INSERT INTO resume_tailored_versions (
                    job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                    tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                    compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                    diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                    approved_by_user, version_status, created_at
                ) VALUES (?, ?, ?, 1, 'Companies/Nimbus_AI/02_Resume/v1', 't1.tex', 's1', 'b1', 'p1.pdf', 'p1sha', 'succeeded', 'd', 'c', 'e', 'm', 1, 'released', '2026-12-01T00:00:00Z');
                """,
                (j1, tr_id, comp_id),
            )
            rv1_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

            conn.execute(
                """
                INSERT INTO resume_tailored_versions (
                    job_id, tailor_run_id, company_id, version_number, version_folder_rel_path,
                    tailored_tex_rel_path, tailored_tex_sha256, baseline_tex_sha256,
                    compiled_pdf_rel_path, compiled_pdf_sha256, compile_status,
                    diff_patch_rel_path, change_plan_rel_path, evidence_manifest_rel_path, build_metadata_rel_path,
                    approved_by_user, version_status, created_at
                ) VALUES (?, ?, ?, 2, 'Companies/Nimbus_AI/02_Resume/v2', 't2.tex', 's2', 'b2', 'p2.pdf', 'p2sha', 'succeeded', 'd', 'c', 'e', 'm', 0, 'draft', '2026-12-01T00:00:00Z');
                """,
                (j2, tr_id, comp_id),
            )

            # A1: Confirmed submitted 2026-12-02T00:00:00Z -> multiple repeated transitions & interview rounds -> offer accepted
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, applied_at, current_status, outcome_disposition, resume_version_ref, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'Junior Python Engineer', 'Nimbus AI', '2026-12-02T00:00:00Z', 'offer', 'offer_accepted', ?, '2026-12-10T00:00:00Z', '2026-12-01T10:00:00Z', '2026-12-10T00:00:00Z');",
                (j1, comp_id, f"tailored:{rv1_id}"),
            )
            a1 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute("UPDATE resume_tailored_versions SET linked_application_id = ? WHERE id = ?;", (a1, rv1_id))
            for st, occ in (
                ("shortlisted", "2026-12-01T10:00:00Z"),
                ("applied", "2026-12-02T00:00:00Z"),
                ("recruiter_screening", "2026-12-05T00:00:00Z"),  # +3.0d
                ("technical_interview", "2026-12-07T00:00:00Z"),  # +5.0d
                ("hr_interview", "2026-12-08T00:00:00Z"),  # repeated interview round - MUST NOT double count
                ("offer", "2026-12-10T00:00:00Z"),
            ):
                conn.execute(
                    "INSERT INTO application_events (application_id, new_state, event_type, occurred_at, actor) VALUES (?, ?, 'state_transition', ?, 'user');",
                    (a1, st, occ),
                )

            # Recruiter contact + genuine incoming interaction (+2.5d, earlier than screening) + outgoing message (EXCLUDED from first_response, INCLUDED as next_interaction!)
            conn.execute(
                "INSERT INTO contacts (full_name, category, primary_company_id, created_at, updated_at) VALUES ('Riya Sharma', 'recruiter', ?, '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');",
                (comp_id,),
            )
            cid = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            # Outgoing cold message BEFORE response -> must NEVER count as response!
            conn.execute(
                "INSERT INTO contact_interactions (contact_id, company_id, job_id, application_id, interaction_at, channel, direction, interaction_type, summary, created_at, updated_at) VALUES (?, ?, ?, ?, '2026-12-02T06:00:00Z', 'email', 'outgoing', 'email_sent', 'Cold note', '2026-12-02T06:00:00Z', '2026-12-02T06:00:00Z');",
                (cid, comp_id, j1, a1),
            )
            # Genuine incoming recruiter response on Dec 4 12:00Z = +2.50d
            conn.execute(
                "INSERT INTO contact_interactions (contact_id, company_id, job_id, application_id, interaction_at, channel, direction, interaction_type, summary, created_at, updated_at) VALUES (?, ?, ?, ?, '2026-12-04T12:00:00Z', 'email', 'incoming', 'email_received', 'Screening invite', '2026-12-05T00:00:00Z', '2026-12-05T00:00:00Z');",
                (cid, comp_id, j1, a1),
            )
            # Candidate reply next day (+1.0d from incoming response)
            conn.execute(
                "INSERT INTO contact_interactions (contact_id, company_id, job_id, application_id, interaction_at, channel, direction, interaction_type, summary, created_at, updated_at) VALUES (?, ?, ?, ?, '2026-12-05T12:00:00Z', 'email', 'outgoing', 'email_sent', 'Confirmed slot', '2026-12-05T12:00:00Z', '2026-12-05T12:00:00Z');",
                (cid, comp_id, j1, a1),
            )

            # A2: Submitted on 2026-12-06T19:00:00Z (= 2026-12-07 IST!), unlinked resume, UNANSWERED (must NOT count as 0d!)
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, applied_at, current_status, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'Machine Learning Engineer', 'Nimbus AI', '2026-12-06T19:00:00Z', 'applied', '2026-12-06T19:00:00Z', '2026-12-06T19:00:00Z', '2026-12-06T19:00:00Z');",
                (j2, comp_id),
            )
            a2 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO application_events (application_id, new_state, event_type, occurred_at, actor) VALUES (?, 'applied', 'created', '2026-12-06T19:00:00Z', 'user');",
                (a2,),
            )

            # A3: Submitted Dec 1 -> rejected Dec 8 (7.0d), unlinked resume
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, applied_at, current_status, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'Graduate Rotational Associate', 'Nimbus AI', '2026-12-01T00:00:00Z', 'rejected', '2026-12-08T00:00:00Z', '2026-12-01T00:00:00Z', '2026-12-08T00:00:00Z');",
                (j3, comp_id),
            )
            a3 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO application_events (application_id, new_state, event_type, occurred_at, actor) VALUES (?, 'applied', 'created', '2026-12-01T00:00:00Z', 'user');",
                (a3,),
            )
            conn.execute(
                "INSERT INTO application_events (application_id, previous_state, new_state, event_type, occurred_at, actor) VALUES (?, 'applied', 'rejected', 'state_transition', '2026-12-08T00:00:00Z', 'user');",
                (a3,),
            )

            # A4: Shortlisted draft with uncertain submission verification -> NOT submitted, counted under uncertain!
            conn.execute(
                "INSERT INTO applications (job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, current_status, last_activity_at, created_at, updated_at) VALUES (?, ?, 1, 'Backend Engineer', 'Nimbus AI', 'ready_to_apply', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z');",
                (j4, comp_id),
            )
            a4 = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
            conn.execute(
                "INSERT INTO application_events (application_id, new_state, event_type, occurred_at, actor) VALUES (?, 'shortlisted', 'created', '2026-12-07T00:00:00Z', 'user');",
                (a4,),
            )
            conn.execute(
                "INSERT INTO submission_verifications (application_id, job_id, platform, verification_state, created_at, updated_at) VALUES (?, ?, 'greenhouse', 'submission_status_unknown', '2026-12-07T00:00:00Z', '2026-12-07T00:00:00Z');",
                (a4, j4),
            )

        dash = client.get("/api/v1/analytics/career/dashboard").json()
        s = dash["summary"]
        assert s["jobs_discovered"] == 5
        assert s["jobs_shortlisted"] == 4
        assert s["applications_started"] == 4
        assert s["applications_submitted"] == 3  # Excludes A4 autofill/ready_to_apply draft!
        assert s["applications_confirmed_submitted"] == 3
        assert s["applications_uncertain_submission"] == 1
        assert s["applications_with_responses"] == 1
        assert s["interviews"] == 1  # Zero double counting between technical & HR!
        assert s["offers"] == 1
        assert s["offers_accepted"] == 1
        assert s["rejections"] == 1

        # Exact funnel conversion math
        by_key = {t["key"]: t for t in dash["funnel_transitions"]}
        assert (by_key["discovered_to_shortlisted"]["numerator"], by_key["discovered_to_shortlisted"]["denominator"]) == (4, 5)
        assert (by_key["shortlisted_to_applied"]["numerator"], by_key["shortlisted_to_applied"]["denominator"]) == (3, 4)
        assert (by_key["applied_to_responded"]["numerator"], by_key["applied_to_responded"]["denominator"]) == (1, 3)
        assert (by_key["responded_to_interview"]["numerator"], by_key["responded_to_interview"]["denominator"]) == (1, 1)
        assert (by_key["interview_to_offer"]["numerator"], by_key["interview_to_offer"]["denominator"]) == (1, 1)
        assert (by_key["offer_to_accepted"]["numerator"], by_key["offer_to_accepted"]["denominator"]) == (1, 1)

        # Role classification + manual reclassification without changing title
        cats = {c["role_category"]: c for c in dash["role_categories"]}
        assert "Python Development" in cats
        assert "AI/ML" in cats
        assert "Unclassified" in cats
        ov_res = client.put(
            f"/api/v1/analytics/career/role-categories/{j3}",
            json={"role_category": "Software Engineering", "reason": "Confirmed engineering rotation"},
        )
        assert ov_res.status_code == 200
        assert ov_res.json()["title"] == "Graduate Rotational Associate"
        assert ov_res.json()["role_category"] == "Software Engineering"
        assert ov_res.json()["classification_source"] == "user_override"

        # Discovery sources vs ATS platform + Unknown/Unrecorded
        srcs = dash["sources"]
        assert any(r["discovery_source"] == "remotive" and r["ats_platform"] == "greenhouse" for r in srcs)
        assert any(r["discovery_source"] == "csv_import" and r["ats_platform"] == "lever" for r in srcs)
        assert any(r["discovery_source"] == "Unknown/Unrecorded" for r in srcs)

        # Resume version lifecycle & Unknown/Unlinked separation
        rv_sec = dash["resume_versions"]
        assert rv_sec["versions_created_count"] == 2
        assert rv_sec["versions_approved_count"] == 1
        assert rv_sec["versions_released_count"] == 1
        assert rv_sec["associated_submitted_apps_count"] == 1
        assert rv_sec["unlinked_submitted_apps_count"] == 2
        rv_items = {r["version_ref_key"]: r for r in rv_sec["items"]}
        assert rv_items[f"tailored:{rv1_id}"]["submitted_count"] == 1
        assert rv_items[f"tailored:{rv1_id}"]["offers_count"] == 1
        # Unlinked v2 draft in J2 has 0 submitted associations (NOT guessed!)
        assert rv_items["Unknown/Unlinked"]["submitted_count"] == 2

        # Response time distribution (unanswered A2 kept strictly separate!)
        rt_map = {m["metric_key"]: m for m in dash["response_times"]["metrics"]}
        assert rt_map["submission_to_first_response"]["observation_count"] == 1
        assert rt_map["submission_to_first_response"]["median_days"] == 2.5
        assert rt_map["submission_to_first_response"]["unanswered_count"] == 1
        assert rt_map["submission_to_interview"]["median_days"] == 5.0
        assert rt_map["submission_to_rejection"]["median_days"] == 7.0
        assert rt_map["incoming_response_to_next_interaction"]["median_days"] == 1.0

        # Timezone boundary filter: 2026-12-06T19:00:00Z is 2026-12-07 IST (excluded when date_to=2026-12-06 in IST, included in UTC!)
        ist_cut = client.get(
            "/api/v1/analytics/career/conversion-funnel?tz=Asia/Kolkata&date_from=2026-12-07&date_to=2026-12-07"
        ).json()
        assert ist_cut["summary"]["applications_submitted"] == 1
        utc_cut = client.get(
            "/api/v1/analytics/career/conversion-funnel?tz=UTC&date_from=2026-12-06&date_to=2026-12-06"
        ).json()
        assert utc_cut["summary"]["applications_submitted"] == 1
        assert career_analytics_service.get_career_analytics_dashboard(
            client.app.state.db,
            period_preset="30d",
            now_utc=datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc),
        ).summary.applications_submitted == 3
