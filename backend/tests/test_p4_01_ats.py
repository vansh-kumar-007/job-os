"""Comprehensive tests for P4.01: Official/Public ATS Connectors (Greenhouse, Lever, Ashby)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.applications import ApplicationCreate
from app.schemas.ats import (
    ATSIdentifierExtractRequest,
    ATSSourceCreate,
    ATSSyncRequest,
    ATSTestConnectionRequest,
)
from app.schemas.jobs import JobCreatePayload, JobUpdatePayload
from app.schemas.requirements import RequirementUpdate
from app.services import ats_service
from app.services.applications_service import create_application
from app.services.ats import (
    ATSFetchError,
    GreenhouseConnector,
    LeverConnector,
    extract_board_identifier,
    html_to_clean_text,
)
from app.services.ats.http_client import fetch_provider_json
from app.services.ats_service import (
    create_ats_source,
    delete_ats_source,
    extract_identifier_preview,
    list_ats_sync_runs,
    preview_ats_source,
    sync_ats_source,
    test_ats_connection as check_ats_connection,
    update_ats_source,
)
from app.services.jobs_service import create_job, get_job_detail, update_job
from app.services.requirements_service import list_job_requirements, update_requirement


def _make_app(tmp_path: Path):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def test_board_identifier_extraction_and_validation_guards() -> None:
    gh = extract_board_identifier("https://boards.greenhouse.io/acme-robotics/jobs/9988")
    assert gh.provider == "greenhouse"
    assert gh.board_identifier == "acme-robotics"
    assert gh.ats_region == "global"
    assert gh.board_url == "https://boards.greenhouse.io/acme-robotics"

    gh_modern = extract_board_identifier("https://job-boards.greenhouse.io/figma")
    assert gh_modern.provider == "greenhouse"
    assert gh_modern.board_identifier == "figma"

    lever_global = extract_board_identifier("https://jobs.lever.co/Linear-Labs")
    assert lever_global.provider == "lever"
    assert lever_global.board_identifier == "Linear-Labs"
    assert lever_global.ats_region == "global"

    lever_eu = extract_board_identifier("https://jobs.eu.lever.co/euro-fintech/1234-uuid")
    assert lever_eu.provider == "lever"
    assert lever_eu.board_identifier == "euro-fintech"
    assert lever_eu.ats_region == "eu"

    ashby = extract_board_identifier("https://jobs.ashbyhq.com/Perplexity")
    assert ashby.provider == "ashby"
    assert ashby.board_identifier == "Perplexity"

    with pytest.raises(Exception):
        extract_board_identifier("https://evil.example.com/boards/acme")
    with pytest.raises(Exception):
        extract_board_identifier("../secret", provider_hint="greenhouse")
    with pytest.raises(Exception):
        extract_board_identifier("https://jobs.lever.co/foo", provider_hint="greenhouse")


def test_html_to_clean_text_strips_scripts_and_unescapes_entities() -> None:
    encoded = (
        "&lt;p&gt;Build &lt;strong&gt;FastAPI&lt;/strong&gt; APIs &amp; microservices.&lt;/p&gt;"
        "&lt;script&gt;alert('xss')&lt;/script&gt;"
        "&lt;ul&gt;&lt;li&gt;Python 3.13&lt;/li&gt;&lt;li&gt;SQLite WAL&lt;/li&gt;&lt;/ul&gt;"
    )
    cleaned = html_to_clean_text(encoded)
    assert "Build FastAPI APIs & microservices." in cleaned
    assert "- Python 3.13" in cleaned
    assert "- SQLite WAL" in cleaned
    assert "script" not in cleaned.lower()
    assert "alert" not in cleaned.lower()


def test_http_client_security_allowlist_redirects_retries_and_size_caps() -> None:
    # Disallow non-HTTPS and non-allowlisted hosts
    with pytest.raises(ATSFetchError) as exc_http:
        fetch_provider_json(
            "http://boards-api.greenhouse.io/v1/boards/acme/jobs",
            provider="greenhouse",
            board_identifier="acme",
        )
    assert exc_http.value.status_kind == "disallowed_url"

    with pytest.raises(ATSFetchError) as exc_host:
        fetch_provider_json(
            "https://evil.example.com/v1/boards/acme/jobs",
            provider="greenhouse",
            board_identifier="acme",
        )
    assert exc_host.value.status_kind == "disallowed_url"

    # Disallow redirect to external unallowlisted domain
    redirect_transport = httpx.MockTransport(
        lambda req: httpx.Response(302, headers={"Location": "https://127.0.0.1/steal"})
    )
    with pytest.raises(ATSFetchError) as exc_redir:
        fetch_provider_json(
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
            provider="greenhouse",
            board_identifier="acme",
            transport=redirect_transport,
            sleep_fn=lambda _: None,
        )
    assert exc_redir.value.status_kind == "disallowed_url"

    # Retry on HTTP 429 with Retry-After and succeed
    attempts = {"count": 0}
    sleeps: list[float] = []

    def _retry_handler(_req: httpx.Request) -> httpx.Response:
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(200, json={"jobs": []})

    data, _ = fetch_provider_json(
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
        provider="greenhouse",
        board_identifier="acme",
        transport=httpx.MockTransport(_retry_handler),
        sleep_fn=lambda sec: sleeps.append(sec),
    )
    assert data == {"jobs": []}
    assert attempts["count"] == 2
    assert len(sleeps) == 1

    # Response size limit enforcement
    oversized = httpx.MockTransport(
        lambda _req: httpx.Response(200, content=b"x" * 2048)
    )
    with pytest.raises(ATSFetchError) as exc_size:
        fetch_provider_json(
            "https://boards-api.greenhouse.io/v1/boards/acme/jobs",
            provider="greenhouse",
            board_identifier="acme",
            max_bytes=512,
            transport=oversized,
        )
    assert exc_size.value.status_kind == "invalid_payload"


def test_greenhouse_preview_selective_import_dedup_resync_edit_preserve_and_delist(
    tmp_path: Path,
) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        # Pre-seed an existing manual job matching job #202 URL for duplicate flag verification
        manual_existing = create_job(
            db,
            JobCreatePayload(
                title="Platform Engineer",
                company_name="Acme Robotics",
                canonical_url="https://boards.greenhouse.io/acmerobotics/jobs/202",
                jd_raw_text="Manual existing posting for Platform Engineer in Bengaluru working on Go and Docker.",
                import_method="manual_paste",
            ),
            vault=vault,
        )

        # Connect Greenhouse source attached to existing Acme Robotics company
        src = create_ats_source(
            db,
            vault,
            ATSSourceCreate(
                company_id=manual_existing.company_id,
                board_url_or_token="https://boards.greenhouse.io/acmerobotics",
                notes="Main engineering board",
            ),
        )
        assert src.provider == "greenhouse"
        assert src.board_identifier == "acmerobotics"
        assert src.company_id == manual_existing.company_id

        # Duplicate board registration must return ConflictError
        with pytest.raises(Exception):
            create_ats_source(
                db,
                vault,
                ATSSourceCreate(
                    company_id=manual_existing.company_id,
                    board_url_or_token="https://boards.greenhouse.io/AcmeRobotics",
                ),
            )

        feed_state: dict[str, Any] = {
            "jobs": [
                {
                    "id": 101,
                    "internal_job_id": 9001,
                    "title": "Backend Engineer",
                    "location": {"name": "Bengaluru, India"},
                    "departments": [{"name": "Platform"}],
                    "offices": [{"name": "Bengaluru"}],
                    "first_published": "2026-11-20T09:00:00Z",
                    "updated_at": "2026-11-25T10:00:00Z",
                    "absolute_url": "https://boards.greenhouse.io/acmerobotics/jobs/101?utm_source=test",
                    "requisition_id": "REQ-101",
                    "content": (
                        "&lt;p&gt;Build scalable Python and FastAPI microservices using SQLite &amp; Docker.&lt;/p&gt;"
                        "&lt;ul&gt;&lt;li&gt;Required: Python, FastAPI, SQL&lt;/li&gt;&lt;/ul&gt;"
                    ),
                },
                {
                    "id": 202,
                    "title": "Platform Engineer",
                    "location": {"name": "Remote - India"},
                    "departments": [{"name": "Infra"}],
                    "offices": [],
                    "first_published": "2026-11-21T09:00:00Z",
                    "updated_at": "2026-11-21T09:00:00Z",
                    "absolute_url": "https://boards.greenhouse.io/acmerobotics/jobs/202",
                    "content": "&lt;p&gt;Manage Kubernetes clusters and Go services.&lt;/p&gt;",
                },
                {
                    "id": 303,
                    "title": "AI Systems Intern",
                    "location": {"name": "Hybrid - Hyderabad"},
                    "departments": [{"name": "AI"}],
                    "offices": [{"name": "Hyderabad"}],
                    "first_published": "2026-11-22T09:00:00Z",
                    "updated_at": "2026-11-22T09:00:00Z",
                    "absolute_url": "https://boards.greenhouse.io/acmerobotics/jobs/303",
                    "content": "&lt;p&gt;Work on Python LLM tooling.&lt;/p&gt;",
                },
            ]
        }

        def _gh_handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "boards-api.greenhouse.io"
            assert request.url.path == "/v1/boards/acmerobotics/jobs"
            return httpx.Response(200, json=feed_state)

        transport = httpx.MockTransport(_gh_handler)

        # Step A: Preview BEFORE import — must NOT write new rows to jobs table
        preview = preview_ats_source(db, src.id, transport=transport)
        assert preview.total_retrieved == 3
        assert preview.new_count == 2
        assert preview.potential_duplicate_count == 1
        statuses = {p.external_posting_id: p.status for p in preview.postings}
        assert statuses == {
            "101": "new",
            "202": "potential_duplicate",
            "303": "new",
        }
        with db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0] == 1

        # Step B: Selective import (import #101 & #303, skip duplicate #202)
        sync1 = sync_ats_source(
            db,
            vault,
            src.id,
            ATSSyncRequest(selected_external_ids=["101", "202", "303"], allow_all_duplicates=False),
            transport=transport,
        )
        assert sync1.run.new_count == 2
        assert sync1.run.duplicate_count == 1
        assert sync1.run.status == "completed"

        job101_id = next(i.job_id for i in sync1.items if i.external_posting_id == "101")
        job303_id = next(i.job_id for i in sync1.items if i.external_posting_id == "303")
        assert job101_id is not None and job303_id is not None

        detail101 = get_job_detail(db, job101_id)
        assert detail101.company_id == manual_existing.company_id
        assert detail101.sources[0].source_name == "ats_greenhouse"
        assert detail101.workspace_jd_path is not None
        assert vault.resolve_safe_path(detail101.workspace_jd_path).is_file()
        assert "Python" in detail101.extracted_skills
        assert "FastAPI" in detail101.extracted_skills

        # Attach an active application to #303 to verify delisting NEVER breaks applications
        create_application(
            db,
            ApplicationCreate(job_id=job303_id, application_date="2026-11-26"),
        )

        # Step C: Unchanged re-sync is strictly idempotent
        preview2 = preview_ats_source(db, src.id, transport=transport)
        assert preview2.unchanged_count == 2
        assert preview2.potential_duplicate_count == 1

        sync2 = sync_ats_source(
            db, vault, src.id, ATSSyncRequest(import_all=True), transport=transport
        )
        assert sync2.run.new_count == 0
        assert sync2.run.updated_count == 0
        assert sync2.run.unchanged_count == 2
        assert sync2.run.duplicate_count == 1

        # Step D: User edits title + location & confirms a requirement on #101;
        # then provider updates #101 description & location and removes #303 from board!
        update_job(
            db,
            job101_id,
            JobUpdatePayload(title="Backend Engineer (User Custom)", location="Remote Custom"),
        )
        reqs101 = list_job_requirements(db, job101_id).requirements
        assert len(reqs101) > 0
        update_requirement(
            db,
            job101_id,
            reqs101[0].id,
            RequirementUpdate(user_confirmed=True, notes="Confirmed personally"),
        )

        feed_state["jobs"] = [
            {
                "id": 101,
                "internal_job_id": 9001,
                "title": "Senior Backend Engineer",
                "location": {"name": "Pune, India"},
                "departments": [{"name": "Platform"}],
                "offices": [{"name": "Pune"}],
                "first_published": "2026-11-20T09:00:00Z",
                "updated_at": "2026-12-01T12:00:00Z",
                "absolute_url": "https://boards.greenhouse.io/acmerobotics/jobs/101",
                "content": "&lt;p&gt;Updated Python, FastAPI, PostgreSQL, and Redis requirements.&lt;/p&gt;",
            }
        ]

        preview3 = preview_ats_source(db, src.id, transport=transport)
        p101 = next(p for p in preview3.postings if p.external_posting_id == "101")
        assert p101.status == "updated"
        assert "title" in p101.preserved_user_fields
        assert "location" in p101.preserved_user_fields
        assert preview3.would_delist_count == 1

        sync3 = sync_ats_source(
            db, vault, src.id, ATSSyncRequest(import_all=True), transport=transport
        )
        assert sync3.run.updated_count == 1
        assert sync3.run.delisted_count == 1

        refreshed101 = get_job_detail(db, job101_id)
        # User edits preserved while JD updated
        assert refreshed101.title == "Backend Engineer (User Custom)"
        assert refreshed101.location == "Remote Custom"
        assert "PostgreSQL" in refreshed101.jd_raw_text
        confirmed_after = [r for r in list_job_requirements(db, job101_id).requirements if r.user_confirmed]
        assert len(confirmed_after) == 1
        assert confirmed_after[0].notes == "Confirmed personally"

        # #303 removed from board is flagged inactive & not deleted; application stays intact
        refreshed303 = get_job_detail(db, job303_id)
        assert refreshed303.is_active is False
        with db.connection() as conn:
            link303 = conn.execute(
                "SELECT is_present_on_board FROM ats_posting_links WHERE job_id = ?;",
                (job303_id,),
            ).fetchone()
            assert link303["is_present_on_board"] == 0
            app_count = conn.execute(
                "SELECT COUNT(*) FROM applications WHERE job_id = ?;", (job303_id,)
            ).fetchone()[0]
            assert app_count == 1

        # Deleting ATS source keeps jobs and files intact
        delete_ats_source(db, src.id)
        assert get_job_detail(db, job101_id).title == "Backend Engineer (User Custom)"


def test_lever_global_eu_and_pagination(tmp_path: Path) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        # Generate 115 Lever postings to test multi-page pagination (100 + 15)
        all_lever = [
            {
                "id": f"lev-{i}",
                "text": f"Software Engineer {i}",
                "categories": {
                    "location": "Berlin, Germany",
                    "department": "Engineering",
                    "team": "Core",
                    "commitment": "Full-time" if i > 0 else "Internship",
                    "allLocations": ["Berlin, Germany", "Remote - EU"],
                },
                "workplaceType": "hybrid" if i > 0 else "remote",
                "descriptionPlain": f"Work on Python and backend systems role #{i}.",
                "lists": [
                    {
                        "text": "Requirements",
                        "content": "<li>Python experience</li><li>REST APIs</li>",
                    }
                ],
                "hostedUrl": f"https://jobs.eu.lever.co/eurocorp/lev-{i}",
                "applyUrl": f"https://jobs.eu.lever.co/eurocorp/lev-{i}/apply",
                "createdAt": 1732579200000,
                **(
                    {
                        "salaryRange": {
                            "min": 75000,
                            "max": 95000,
                            "currency": "EUR",
                            "interval": "per-year-salary",
                        }
                    }
                    if i == 0
                    else {}
                ),
            }
            for i in range(115)
        ]

        seen_skips: list[str] = []

        def _lever_eu_handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "api.eu.lever.co"
            skip = int(request.url.params.get("skip", "0"))
            limit = int(request.url.params.get("limit", "100"))
            seen_skips.append(str(skip))
            return httpx.Response(200, json=all_lever[skip : skip + limit])

        src = create_ats_source(
            db,
            vault,
            ATSSourceCreate(
                board_url_or_token="https://jobs.eu.lever.co/eurocorp",
                company_name="EuroCorp GmbH",
            ),
        )
        assert src.provider == "lever"
        assert src.ats_region == "eu"

        res = LeverConnector().fetch_board_postings(
            "eurocorp",
            company_name="EuroCorp GmbH",
            ats_region="eu",
            transport=httpx.MockTransport(_lever_eu_handler),
        )
        assert seen_skips == ["0", "100"]
        assert len(res.postings) == 115

        first = res.postings[0]
        assert first.employment_type == "internship"
        assert first.work_mode == "remote"
        assert first.salary_disclosed is True
        assert first.salary_currency == "EUR"
        assert first.salary_min == 75000.0
        assert first.salary_max == 95000.0
        assert first.salary_period == "annual"
        assert "Requirements" in first.jd_raw_text
        assert "- Python experience" in first.jd_raw_text
        assert first.posted_at is not None

        second = res.postings[1]
        assert second.salary_disclosed is False
        assert second.salary_currency is None
        assert second.employment_type == "full_time"
        assert second.work_mode == "hybrid"

        # Verify empty Lever board handled cleanly
        empty_test = check_ats_connection(
            db,
            ATSTestConnectionRequest(board_url_or_token="https://jobs.lever.co/empty-co"),
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=[])),
        )
        assert empty_test.ok is True
        assert empty_test.total_postings == 0


def test_ashby_filters_unlisted_and_preserves_compensation_honestly(tmp_path: Path) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        ashby_payload = {
            "apiVersion": "1",
            "jobs": [
                {
                    "id": "ashby-pub-1",
                    "title": "Applied AI Engineer",
                    "department": "AI Research",
                    "team": "Agents",
                    "location": "Bengaluru",
                    "secondaryLocations": [{"location": "Remote"}],
                    "isRemote": False,
                    "workplaceType": "Hybrid",
                    "employmentType": "FullTime",
                    "isListed": True,
                    "publishedAt": "2026-11-28T08:30:00.000Z",
                    "jobUrl": "https://jobs.ashbyhq.com/gammaai/ashby-pub-1",
                    "applyUrl": "https://jobs.ashbyhq.com/gammaai/ashby-pub-1/application",
                    "descriptionPlain": "Build deterministic AI workflows in Python and TypeScript.",
                    "compensation": {
                        "compensationTierSummary": "$120K – $160K",
                        "summaryComponents": [
                            {
                                "compensationType": "Salary",
                                "currencyCode": "USD",
                                "interval": "YEARLY",
                                "minValue": 120000,
                                "maxValue": 160000,
                            }
                        ],
                    },
                },
                {
                    "id": "ashby-unlisted-secret",
                    "title": "Confidential Executive Role",
                    "location": "San Francisco",
                    "isListed": False,
                    "jobUrl": "https://jobs.ashbyhq.com/gammaai/ashby-unlisted-secret",
                    "descriptionPlain": "Should never be exposed or imported.",
                },
                {
                    "id": "ashby-pub-no-loc",
                    "title": "Systems Engineer",
                    "location": None,
                    "isListed": True,
                    "employmentType": "Intern",
                    "isRemote": True,
                    "jobUrl": "https://jobs.ashbyhq.com/gammaai/ashby-pub-no-loc",
                    "descriptionHtml": "<p>Low-level Rust and C++ systems development.</p>",
                },
            ],
        }

        transport = httpx.MockTransport(
            lambda req: httpx.Response(200, json=ashby_payload)
        )

        src = create_ats_source(
            db,
            vault,
            ATSSourceCreate(
                board_url_or_token="https://jobs.ashbyhq.com/gammaai",
                company_name="Gamma AI",
            ),
        )
        preview = preview_ats_source(db, src.id, transport=transport)
        assert preview.total_retrieved == 2
        assert preview.excluded_unlisted_count == 1
        ext_ids = {p.external_posting_id for p in preview.postings}
        assert "ashby-unlisted-secret" not in ext_ids

        pub1 = next(p for p in preview.postings if p.external_posting_id == "ashby-pub-1")
        assert pub1.salary_disclosed is True
        assert pub1.salary_currency == "USD"
        assert pub1.salary_min == 120000.0
        assert pub1.salary_max == 160000.0
        assert pub1.salary_period == "annual"
        assert pub1.work_mode == "hybrid"
        assert pub1.employment_type == "full_time"

        pub2 = next(p for p in preview.postings if p.external_posting_id == "ashby-pub-no-loc")
        assert pub2.location is None
        assert pub2.work_mode == "remote"
        assert pub2.employment_type == "internship"
        assert pub2.salary_disclosed is False

        sync_res = sync_ats_source(
            db, vault, src.id, ATSSyncRequest(import_all=True), transport=transport
        )
        assert sync_res.run.new_count == 2
        assert sync_res.excluded_unlisted_count == 1

        # Confirm unlisted role never entered SQLite
        with db.connection() as conn:
            titles = {r[0] for r in conn.execute("SELECT title FROM jobs;").fetchall()}
            assert "Confidential Executive Role" not in titles


def test_partial_failure_transaction_safety_disabled_board_and_api_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        src = create_ats_source(
            db,
            vault,
            ATSSourceCreate(
                board_url_or_token="https://boards.greenhouse.io/partialco",
                company_name="Partial Co",
            ),
        )

        # Simulate DB failure on the 2nd item while 1st succeeds cleanly
        gh_payload = {
            "jobs": [
                {
                    "id": 1,
                    "title": "Valid Role One",
                    "location": {"name": "Bengaluru"},
                    "absolute_url": "https://boards.greenhouse.io/partialco/jobs/1",
                    "content": "&lt;p&gt;Valid role with Python and SQL requirements.&lt;/p&gt;",
                },
                {
                    "id": 2,
                    "title": "Failing Role Two",
                    "location": {"name": "Mumbai"},
                    "absolute_url": "https://boards.greenhouse.io/partialco/jobs/2",
                    "content": "&lt;p&gt;Second role with FastAPI and Docker.&lt;/p&gt;",
                },
            ]
        }
        transport = httpx.MockTransport(lambda _r: httpx.Response(200, json=gh_payload))

        original_create_job = ats_service.create_job

        def _flaky_create_job(db_arg, job_payload, *, vault=None):
            if job_payload.title == "Failing Role Two":
                raise RuntimeError("Simulated SQLite write error")
            return original_create_job(db_arg, job_payload, vault=vault)

        monkeypatch.setattr(ats_service, "create_job", _flaky_create_job)

        sync_partial = sync_ats_source(
            db, vault, src.id, ATSSyncRequest(import_all=True), transport=transport
        )
        assert sync_partial.run.status == "partial_success"
        assert sync_partial.run.new_count == 1
        assert sync_partial.run.failed_count == 1

        # Verify zero orphan job rows for the failed role
        with db.connection() as conn:
            titles = [r[0] for r in conn.execute("SELECT title FROM jobs;").fetchall()]
            assert titles == ["Valid Role One"]

        # Upstream 404 logs failed run and updates source validation_status='invalid'
        not_found_transport = httpx.MockTransport(lambda _r: httpx.Response(404))
        with pytest.raises(Exception):
            preview_ats_source(db, src.id, transport=not_found_transport)

        runs = list_ats_sync_runs(db, src.id)
        assert runs[0].status == "failed"
        assert "404" in (runs[0].error_summary or "")

        # Disabled board blocks preview/sync cleanly with 409 via FastAPI endpoints
        patch_resp = client.patch(f"/api/v1/ats/sources/{src.id}", json={"enabled": False})
        assert patch_resp.status_code == 200
        assert patch_resp.json()["enabled"] is False

        preview_disabled = client.post(f"/api/v1/ats/sources/{src.id}/preview")
        assert preview_disabled.status_code == 409

        # Extract identifier + list runs + delete via HTTP endpoints
        extract_resp = client.post(
            "/api/v1/ats/extract-identifier",
            json={"input_value": "https://jobs.lever.co/sample-co"},
        )
        assert extract_resp.status_code == 200
        assert extract_resp.json()["provider"] == "lever"

        runs_resp = client.get(f"/api/v1/ats/sources/{src.id}/runs")
        assert runs_resp.status_code == 200
        assert len(runs_resp.json()) >= 2

        del_resp = client.delete(f"/api/v1/ats/sources/{src.id}")
        assert del_resp.status_code == 204
