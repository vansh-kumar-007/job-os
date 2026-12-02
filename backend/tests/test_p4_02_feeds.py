"""Comprehensive tests for P4.02: Permitted Free Job Feed Connectors & Source Manager."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import ConflictError, JobOSError
from app.main import create_app
from app.schemas.feeds import FeedSearchParams, FeedSourceUpdate, FeedSyncRequest
from app.schemas.jobs import JobUpdatePayload
from app.services.feeds.base import redact_url_secrets
from app.services.feeds.jobicy import JobicyConnector
from app.services.feeds_service import (
    check_jobicy_stored_expiries,
    list_feed_sources,
    list_feed_sync_runs,
    search_preview_feed,
    sync_feed_source,
    test_feed_connection as check_feed_connection,
    update_feed_source,
)
from app.services.jobs_service import browse_jobs, get_job_detail, update_job


def _make_app(
    tmp_path: Path,
    *,
    himalayas_key: str | None = None,
    adzuna_id: str | None = None,
    adzuna_key: str | None = None,
):
    settings = Settings(
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        himalayas_api_key=himalayas_key,  # type: ignore[arg-type]
        adzuna_app_id=adzuna_id,  # type: ignore[arg-type]
        adzuna_app_key=adzuna_key,  # type: ignore[arg-type]
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def test_remotive_geo_restriction_attribution_rate_limit_and_error_modes(
    tmp_path: Path,
) -> None:
    app, client, settings = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        sources = list_feed_sources(db, settings=settings)
        rem = next(s for s in sources if s.provider == "remotive")
        assert rem.enabled is True
        assert rem.attribution_text == "Remotive"
        assert rem.attribution_url == "https://remotive.com/"

        # US-only role vs Worldwide role vs India role
        remotive_payload = {
            "00-warning": "24h delay notice",
            "job-count": 3,
            "jobs": [
                {
                    "id": 9001,
                    "url": "https://remotive.com/remote-jobs/software-dev/ai-engineer-world-9001",
                    "title": "Applied AI Engineer",
                    "company_name": "GlobalMind Labs",
                    "company_logo": "https://remotive.com/logo1.png",
                    "category": "Software Development",
                    "tags": ["Python", "FastAPI", "LLM"],
                    "job_type": "full_time",
                    "publication_date": "2026-11-28T10:00:00",
                    "candidate_required_location": "Worldwide",
                    "salary": "$90,000 - $120,000 / year",
                    "description": "<p>Build LLM agents &amp; FastAPI APIs.<script>evil()</script></p>",
                },
                {
                    "id": 9002,
                    "url": "https://remotive.com/remote-jobs/software-dev/backend-us-9002",
                    "title": "Python Backend Developer",
                    "company_name": "StatesOnly Inc",
                    "category": "Software Development",
                    "tags": ["Python"],
                    "job_type": "full_time",
                    "publication_date": "2026-11-28T10:00:00",
                    "candidate_required_location": "USA Only",
                    "salary": "",
                    "description": "<p>Remote backend systems inside US timezones.</p>",
                },
                {
                    "id": 9003,
                    "url": "https://remotive.com/remote-jobs/data/bad-no-title",
                    "title": "",
                    "company_name": "BrokenCo",
                },
            ],
        }
        transport = httpx.MockTransport(lambda _r: httpx.Response(200, json=remotive_payload))

        # Preview with india_remote_only=True MUST exclude USA Only job cleanly
        prev_india = search_preview_feed(
            db,
            rem.id,
            FeedSearchParams(keyword="AI", india_remote_only=True),
            settings=settings,
            transport=transport,
        )
        assert prev_india.total_retrieved == 3
        assert prev_india.after_local_filter_count == 1
        assert prev_india.postings[0].external_job_id == "9001"
        assert prev_india.postings[0].india_eligible is True
        assert prev_india.postings[0].salary_currency == "USD"
        assert prev_india.postings[0].attribution_text == "Remotive"
        assert "verified" in " ".join(prev_india.local_filters_applied)

        # Verify without india_remote_only, USA Only shows india_eligible=False honestly
        prev_all = search_preview_feed(
            db,
            rem.id,
            FeedSearchParams(india_remote_only=False),
            settings=settings,
            transport=transport,
        )
        us_item = next(p for p in prev_all.postings if p.external_job_id == "9002")
        assert us_item.india_eligible is False

        # Sync selected job cleanly & preserve edits on idempotent re-sync
        sync1 = sync_feed_source(
            db,
            vault,
            rem.id,
            FeedSyncRequest(query=FeedSearchParams(india_remote_only=True), import_all=True),
            settings=settings,
            transport=transport,
        )
        assert sync1.run.new_count == 1
        job_id = sync1.items[0].job_id
        assert job_id is not None

        detail = get_job_detail(db, job_id)
        assert detail.source_links[0].source_provider == "remotive"
        assert detail.source_links[0].attribution_text == "Remotive"
        assert "<script>" not in detail.jd_raw_text
        assert "script" not in detail.jd_raw_text.lower()

        # Immediate repeat sync without cooldown bypass triggers Remotive rate-limit guard (429)
        with pytest.raises(JobOSError) as exc_rl:
            sync_feed_source(
                db,
                vault,
                rem.id,
                FeedSyncRequest(query=FeedSearchParams(), import_all=True),
                settings=settings,
                transport=transport,
            )
        assert exc_rl.value.status_code == 429

        # Daily 4/day cap enforcement
        with db.transaction() as conn:
            conn.execute(
                "UPDATE job_feed_sources SET syncs_today_count = 4 WHERE id = ?;",
                (rem.id,),
            )
        with pytest.raises(JobOSError) as exc_daily:
            sync_feed_source(
                db,
                vault,
                rem.id,
                FeedSyncRequest(query=FeedSearchParams(), import_all=True),
                settings=settings,
                transport=transport,
            )
        assert exc_daily.value.status_code == 429
        assert "Daily sync limit" in exc_daily.value.message

        # Malformed JSON & HTTP 429 retry-after handling
        bad_json = httpx.MockTransport(lambda _r: httpx.Response(200, content=b"{bad"))
        test_bad = check_feed_connection(db, rem.id, settings=settings, transport=bad_json)
        assert test_bad.ok is False
        assert test_bad.status_kind == "invalid_payload"

        retry_state = {"calls": 0}

        def _rate_handler(_req: httpx.Request) -> httpx.Response:
            retry_state["calls"] += 1
            if retry_state["calls"] == 1:
                return httpx.Response(429, headers={"Retry-After": "1"})
            return httpx.Response(200, json={"jobs": []})

        ok_after_retry = check_feed_connection(
            db,
            rem.id,
            settings=settings,
            transport=httpx.MockTransport(_rate_handler),
            sleep_fn=lambda _: None,
        )
        assert ok_after_retry.ok is True
        assert ok_after_retry.total_postings == 0
        assert retry_state["calls"] == 2


def test_himalayas_cursor_pagination_exact_application_link_and_expiry(tmp_path: Path) -> None:
    app, client, settings = _make_app(tmp_path, himalayas_key="secret-himalayas-token")
    with client:
        db = app.state.db
        vault = app.state.vault
        sources = list_feed_sources(db, settings=settings)
        him = next(s for s in sources if s.provider == "himalayas")
        assert him.credentials_configured is True

        future_epoch = int((datetime.now(timezone.utc) + timedelta(days=14)).timestamp())
        past_epoch = int((datetime.now(timezone.utc) - timedelta(days=2)).timestamp())
        seen_urls: list[str] = []
        seen_auth: list[str | None] = []

        exact_apply_link = (
            "https://himalayas.app/companies/tensorcloud/jobs/llm-engineer/apply"
            "?utm_source=himalayas&ref=partner-tracking-99"
        )

        def _him_handler(request: httpx.Request) -> httpx.Response:
            seen_urls.append(str(request.url))
            seen_auth.append(request.headers.get("authorization"))
            cursor = request.url.params.get("cursor")
            if cursor is None:
                return httpx.Response(
                    200,
                    json={
                        "offset": 0,
                        "limit": 20,
                        "totalCount": 2,
                        "nextCursor": "cur-page-2",
                        "jobs": [
                            {
                                "guid": "him-guid-1",
                                "title": "LLM Systems Engineer",
                                "companyName": "TensorCloud",
                                "companySlug": "tensorcloud",
                                "employmentType": "Full Time",
                                "seniority": ["Mid-Level"],
                                "locationRestrictions": [],
                                "timezoneRestrictions": [5],
                                "categories": ["AI & Machine Learning"],
                                "minSalary": 110000,
                                "maxSalary": 145000,
                                "salaryPeriod": "year",
                                "currency": "USD",
                                "pubDate": past_epoch,
                                "expiryDate": future_epoch,
                                "applicationLink": exact_apply_link,
                                "description": "<p>Build production LLM backends with Python &amp; FastAPI.</p>",
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "offset": 1,
                    "limit": 20,
                    "totalCount": 2,
                    "nextCursor": None,
                    "jobs": [
                        {
                            "guid": "him-guid-expired",
                            "title": "Expired Old Role",
                            "companyName": "TensorCloud",
                            "companySlug": "tensorcloud",
                            "employmentType": "Full Time",
                            "locationRestrictions": ["India"],
                            "pubDate": past_epoch,
                            "expiryDate": past_epoch,
                            "applicationLink": "https://himalayas.app/expired/apply",
                            "description": "<p>Old expired listing.</p>",
                        }
                    ],
                },
            )

        transport = httpx.MockTransport(_him_handler)
        sync_res = sync_feed_source(
            db,
            vault,
            him.id,
            FeedSyncRequest(
                query=FeedSearchParams(keyword="LLM", india_remote_only=True),
                import_all=True,
                force_bypass_cooldown=True,
            ),
            settings=settings,
            transport=transport,
        )
        # Cursor pagination used /jobs/api/search + nextCursor=cur-page-2
        assert len(seen_urls) == 2
        assert "/jobs/api/search" in seen_urls[0]
        assert "cursor=cur-page-2" in seen_urls[1]
        assert seen_auth[0] == "Bearer secret-himalayas-token"

        # Expired item excluded from import cleanly
        assert sync_res.run.new_count == 1
        assert sync_res.run.expired_count == 1
        job_id = sync_res.items[0].job_id
        assert job_id is not None

        # Exact applicationLink tracking params MUST remain UNALTERED
        detail = get_job_detail(db, job_id)
        assert detail.primary_apply_url == exact_apply_link
        assert detail.source_links[0].apply_url == exact_apply_link
        assert detail.source_links[0].attribution_text == "Himalayas"

        # User edits title; subsequent sync updates JD while keeping user title intact
        update_job(db, job_id, JobUpdatePayload(title="Custom LLM Systems Role"))
        # Change expiry to simulate expired update on provider
        resync = sync_feed_source(
            db,
            vault,
            him.id,
            FeedSyncRequest(
                query=FeedSearchParams(keyword="LLM"),
                import_all=True,
                force_bypass_cooldown=True,
            ),
            settings=settings,
            transport=transport,
        )
        assert resync.run.unchanged_count == 1
        assert get_job_detail(db, job_id).title == "Custom LLM Systems Role"


def test_jobicy_public_only_non_destructive_rolling_window_and_status_check(
    tmp_path: Path,
) -> None:
    app, client, settings = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault
        sources = list_feed_sources(db, settings=settings)
        jcy = next(s for s in sources if s.provider == "jobicy")

        calls: list[httpx.Request] = []

        def _jcy_handler(request: httpx.Request) -> httpx.Response:
            calls.append(request)
            assert "authorization" not in {k.lower() for k in request.headers.keys()}
            if request.url.path == "/api/jobs/status":
                return httpx.Response(200, json={"statuses": {"5501": "closed", "5502": "active"}})
            cursor = request.url.params.get("cursor")
            if cursor is None:
                return httpx.Response(
                    200,
                    json={
                        "apiVersion": "2.4.1",
                        "nextCursor": "jcy-cur-2",
                        "hasMore": True,
                        "jobs": [
                            {
                                "id": 5501,
                                "url": "https://jobicy.com/jobs/5501-data-engineer",
                                "jobTitle": "Data Engineer",
                                "companyName": "DataFlow Labs",
                                "companySlug": "dataflow-labs",
                                "jobIndustry": ["Data Science"],
                                "jobType": ["Full-Time"],
                                "jobGeo": "Anywhere",
                                "jobLevel": "Junior",
                                "jobDescription": "<p>Python and SQL pipelines with AWS.</p>",
                                "pubDate": "2026-11-29T00:00:00Z",
                                "salaryMin": 80000,
                                "salaryMax": 100000,
                                "salaryCurrency": "USD",
                                "salaryPeriod": "yearly",
                            }
                        ],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "apiVersion": "2.4.1",
                    "nextCursor": None,
                    "hasMore": False,
                    "jobs": [
                        {
                            "id": 5502,
                            "url": "https://jobicy.com/jobs/5502-ml-engineer",
                            "jobTitle": "ML Engineer",
                            "companyName": "VisionPeak",
                            "companySlug": "visionpeak",
                            "jobIndustry": ["Engineering"],
                            "jobType": ["Full-Time"],
                            "jobGeo": "India",
                            "jobLevel": "Entry",
                            "jobDescription": "<p>PyTorch computer vision &amp; FastAPI.</p>",
                            "pubDate": "2026-11-29T00:00:00Z",
                        }
                    ],
                },
            )

        transport = httpx.MockTransport(_jcy_handler)
        sync_res = sync_feed_source(
            db,
            vault,
            jcy.id,
            FeedSyncRequest(query=FeedSearchParams(), import_all=True, force_bypass_cooldown=True),
            settings=settings,
            transport=transport,
        )
        assert sync_res.run.new_count == 2
        job5501 = sync_res.items[0].job_id
        job5502 = sync_res.items[1].job_id
        assert job5501 is not None and job5502 is not None
        assert get_job_detail(db, job5501).primary_apply_url == "https://jobicy.com/jobs/5501-data-engineer"

        # Simulate rolling 7-day window drop: sync returning [] MUST NOT close 5501 or 5502!
        empty_feed = httpx.MockTransport(
            lambda _r: httpx.Response(200, json={"jobs": [], "hasMore": False, "nextCursor": None})
        )
        sync_empty = sync_feed_source(
            db,
            vault,
            jcy.id,
            FeedSyncRequest(query=FeedSearchParams(), import_all=True, force_bypass_cooldown=True),
            settings=settings,
            transport=empty_feed,
        )
        assert sync_empty.run.new_count == 0
        assert get_job_detail(db, job5501).is_active is True
        assert get_job_detail(db, job5502).is_active is True

        # Only explicit /api/jobs/status returning closed deactivates 5501 while keeping 5502 active
        status_check = check_jobicy_stored_expiries(
            db, jcy.id, settings=settings, transport=transport
        )
        assert status_check == {"checked": 2, "marked_closed": 1}
        assert get_job_detail(db, job5501).is_active is False
        assert get_job_detail(db, job5502).is_active is True


def test_the_muse_blocked_and_adzuna_optional_personal_security(tmp_path: Path) -> None:
    app, client, settings = _make_app(tmp_path)
    with client:
        db = app.state.db
        sources = list_feed_sources(db, settings=settings)
        muse = next(s for s in sources if s.provider == "the_muse")
        adzuna = next(s for s in sources if s.provider == "adzuna_in")

        assert muse.enabled is False
        assert muse.availability_status == "blocked"
        assert "403" in (muse.availability_reason or "")
        with pytest.raises(ConflictError):
            update_feed_source(db, muse.id, FeedSourceUpdate(enabled=True), settings=settings)
        muse_test = check_feed_connection(db, muse.id, settings=settings)
        assert muse_test.ok is False and muse_test.status_kind == "blocked"

        # Without personal credentials configured, Adzuna remains disabled and cannot be turned on
        assert adzuna.enabled is False
        assert adzuna.credentials_configured is False
        with pytest.raises(Exception):
            update_feed_source(db, adzuna.id, FeedSourceUpdate(enabled=True), settings=settings)

    # Now configure optional personal Adzuna creds in test Settings & verify India endpoint + prediction handling
    app2, client2, settings2 = _make_app(
        tmp_path / "with_adzuna", adzuna_id="TEST_APP_ID_SECRET", adzuna_key="TEST_APP_KEY_SECRET"
    )
    with client2:
        db2 = app2.state.db
        vault2 = app2.state.vault
        sources2 = list_feed_sources(db2, settings=settings2)
        adz2 = next(s for s in sources2 if s.provider == "adzuna_in")
        assert adz2.credentials_configured is True
        assert adz2.enabled is False  # Never auto-enabled without user opt-in!

        enabled_adz = update_feed_source(
            db2, adz2.id, FeedSourceUpdate(enabled=True), settings=settings2
        )
        assert enabled_adz.enabled is True

        def _adz_handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/v1/api/jobs/in/search/1"
            assert request.url.params.get("app_id") == "TEST_APP_ID_SECRET"
            assert request.url.params.get("app_key") == "TEST_APP_KEY_SECRET"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "az-101",
                            "title": "Python Engineer",
                            "description": "Build REST microservices in Bengaluru.",
                            "created": "2026-11-30T08:00:00Z",
                            "redirect_url": "https://www.adzuna.in/land/ad/az-101",
                            "salary_min": 900000,
                            "salary_max": 1200000,
                            "salary_is_predicted": 1,
                            "company": {"display_name": "Bengaluru Tech Pvt Ltd"},
                            "location": {"display_name": "Bengaluru, Karnataka", "area": ["India", "Karnataka", "Bengaluru"]},
                            "category": {"label": "IT Jobs"},
                            "contract_type": "permanent",
                        }
                    ]
                },
            )

        sync_az = sync_feed_source(
            db2,
            vault2,
            adz2.id,
            FeedSyncRequest(query=FeedSearchParams(keyword="Python", location="Bengaluru"), import_all=True),
            settings=settings2,
            transport=httpx.MockTransport(_adz_handler),
        )
        assert sync_az.run.new_count == 1
        az_job = get_job_detail(db2, sync_az.items[0].job_id)  # type: ignore[arg-type]
        # Adzuna predicted salary MUST NOT be recorded as verified disclosed salary!
        assert az_job.salary_disclosed is False
        assert az_job.salary_min is None
        # Credentials MUST NEVER leak into run details or response URLs!
        runs_az = list_feed_sync_runs(db2, adz2.id)
        serialized = json.dumps([r.model_dump() for r in runs_az])
        assert "TEST_APP_ID_SECRET" not in serialized
        assert "TEST_APP_KEY_SECRET" not in serialized
        assert "REDACTED" in redact_url_secrets(
            "https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=A&app_key=B"
        )
        assert "app_id=A" not in redact_url_secrets(
            "https://api.adzuna.com/v1/api/jobs/in/search/1?app_id=A&app_key=B"
        )

        # Verify FastAPI /feeds routes & browse ?source_provider= filter end-to-end
        api_sources = client2.get("/api/v1/feeds/sources")
        assert api_sources.status_code == 200
        assert len(api_sources.json()) == 5
        browsed = browse_jobs(db2, source_provider="adzuna_in")
        assert browsed.total == 1
