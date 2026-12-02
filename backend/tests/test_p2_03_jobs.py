"""Tests for P2.03: Manual Job Import, SSRF/Robots Safeguards, JD Parsing, and Dedup."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.jobs import JobUrlPreviewRequest
from app.services.job_parser import MAX_FETCH_BYTES
from app.services.jobs_service import preview_job_url


def _make_client(tmp_path: Path) -> tuple[TestClient, object]:
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return TestClient(app), app


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "http://localhost:8000/internal",
        "http://127.0.0.1:9000/metrics",
        "http://[::1]/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.8/careers",
        "http://192.168.1.50/jobs",
        "http://intranet/openings",
        "https://user:pass@example.com/jobs/1",
        "ftp://example.com/jobs.txt",
    ],
)
def test_ssrf_and_unsafe_urls_blocked(tmp_path: Path, unsafe_url: str) -> None:
    client, _ = _make_client(tmp_path)
    with client:
        resp = client.post("/api/v1/jobs/import/preview-url", json={"url": unsafe_url})
        if unsafe_url.startswith("ftp://"):
            assert resp.status_code == 200
            assert resp.json()["fetch_status"] == "unsafe_url"
        else:
            assert resp.status_code == 200
            assert resp.json()["fetch_status"] == "unsafe_url"


def test_redirect_to_private_ip_and_dns_rebinding_blocked(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    db = app.state.db  # type: ignore[attr-defined]
    with client:
        # Case 1: DNS resolves public domain to RFC1918 IP
        res_dns = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/jobs/123"),
            dns_resolver=lambda _: ["10.24.1.5"],
        )
        assert res_dns.fetch_status == "unsafe_url"

        # Case 2: Safe public hop 302-redirects to AWS metadata IP
        def _redirect_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            return httpx.Response(
                302,
                headers={"Location": "http://169.254.169.254/latest/meta-data/"},
            )

        res_redir = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/jobs/123"),
            dns_resolver=lambda _: ["93.184.216.34"],
            transport=httpx.MockTransport(_redirect_handler),
        )
        assert res_redir.fetch_status == "unsafe_url"
        assert any("Blocked" in w for w in res_redir.warnings)


def test_robots_txt_bot_wall_timeout_and_size_fallbacks(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    db = app.state.db  # type: ignore[attr-defined]
    public_dns = lambda _: ["93.184.216.34"]  # noqa: E731

    with client:
        # Disallowed by robots.txt
        def _robots_block(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /private-jobs/\n")
            raise AssertionError("Page URL must not be requested when robots.txt disallows it!")

        r_robots = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/private-jobs/role-1"),
            dns_resolver=public_dns,
            transport=httpx.MockTransport(_robots_block),
        )
        assert r_robots.fetch_status == "blocked_by_robots"

        # Anti-bot / 403 wall returns clean fallback
        def _bot_wall(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(
                403,
                headers={"content-type": "text/html"},
                text="<html><body>Checking your browser before accessing</body></html>",
            )

        r_wall = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/jobs/1"),
            dns_resolver=public_dns,
            transport=httpx.MockTransport(_bot_wall),
        )
        assert r_wall.fetch_status == "blocked_fallback"

        # Oversized body triggers bounded cap cleanly
        def _oversized(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            return httpx.Response(
                200,
                headers={"content-type": "text/plain"},
                content=b"A" * (MAX_FETCH_BYTES + 1024),
            )

        r_size = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/jobs/huge"),
            dns_resolver=public_dns,
            transport=httpx.MockTransport(_oversized),
        )
        assert r_size.fetch_status == "fetch_failed"

        # Timeout triggers clean fallback
        def _timeout(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            raise httpx.ReadTimeout("timed out", request=request)

        r_timeout = preview_job_url(
            db,
            JobUrlPreviewRequest(url="https://careers.example.com/jobs/slow"),
            dns_resolver=public_dns,
            transport=httpx.MockTransport(_timeout),
        )
        assert r_timeout.fetch_status == "fetch_failed"


def test_permitted_html_jsonld_extraction_without_fabrication(tmp_path: Path) -> None:
    client, app = _make_client(tmp_path)
    db = app.state.db  # type: ignore[attr-defined]
    html_doc = """
    <!doctype html>
    <html>
      <head>
        <title>Backend Engineer (Python) - Verdant Labs</title>
        <script type="application/ld+json">
        {
          "@context": "https://schema.org/",
          "@type": "JobPosting",
          "title": "Backend Engineer (Python / FastAPI)",
          "hiringOrganization": { "@type": "Organization", "name": "Verdant Labs" },
          "employmentType": "FULL_TIME",
          "jobLocation": {
            "@type": "Place",
            "address": {
              "@type": "PostalAddress",
              "addressLocality": "Bengaluru",
              "addressCountry": "IN"
            }
          }
        }
        </script>
      </head>
      <body>
        <h1>Backend Engineer (Python / FastAPI)</h1>
        <p>Work Mode: Hybrid in Bengaluru. Open to 2027 B.Tech freshers with CGPA >= 7.0.</p>
        <h2>Requirements</h2>
        <ul>
          <li>Strong Python, FastAPI, SQL, PostgreSQL, and Docker skills.</li>
          <li>0-2 years of backend API engineering experience.</li>
        </ul>
        <h2>Preferred</h2>
        <ul><li>Experience with React and CI/CD pipelines.</li></ul>
      </body>
    </html>
    """

    def _permitted(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(200, headers={"content-type": "text/html"}, text=html_doc)

    with client:
        preview = preview_job_url(
            db,
            JobUrlPreviewRequest(
                url="https://jobs.verdantlabs.example.com/roles/backend-1?utm_source=linkedin"
            ),
            dns_resolver=lambda _: ["93.184.216.34"],
            transport=httpx.MockTransport(_permitted),
        )
        assert preview.fetch_status == "fetched"
        assert preview.draft.title == "Backend Engineer (Python / FastAPI)"
        assert preview.draft.company_name == "Verdant Labs"
        assert preview.draft.canonical_url == "https://jobs.verdantlabs.example.com/roles/backend-1"
        assert preview.draft.location == "Bengaluru, IN"
        assert preview.draft.work_mode == "hybrid"
        assert preview.draft.employment_type == "full_time"
        assert preview.draft.salary_disclosed is False
        assert preview.draft.salary_min is None
        assert preview.draft.min_cgpa == 7.0
        assert "Python" in preview.draft.extracted_skills
        assert "FastAPI" in preview.draft.extracted_skills
        assert "requirements" in preview.draft.sections
        assert "salary (not disclosed)" in preview.missing_fields


def test_manual_paste_crud_raw_preservation_and_dedup(tmp_path: Path) -> None:
    client, _ = _make_client(tmp_path)
    raw_jd = (
        "Role: Applied AI Engineer Intern\n"
        "Company: ForestCraft Systems\n"
        "Location: Remote\n"
        "Batch: 2027 graduating B.Tech students eligible.\n\n"
        "Responsibilities:\n"
        "- Build FastAPI services and Python LLM / RAG workflows with SQLite.\n"
    )
    with client:
        parsed = client.post(
            "/api/v1/jobs/import/parse",
            json={
                "jd_raw_text": raw_jd,
                "source_url": "https://forestcraft.example.com/intern?utm_medium=social",
            },
        )
        assert parsed.status_code == 200
        body = parsed.json()
        assert body["fetch_status"] == "manual_paste"
        assert body["draft"]["title"] == "Applied AI Engineer Intern"
        assert body["draft"]["company_name"] == "ForestCraft Systems"
        assert body["draft"]["work_mode"] == "remote"
        assert body["draft"]["employment_type"] == "internship"
        assert body["draft"]["eligible_grad_years"] == [2027]
        assert body["draft"]["salary_disclosed"] is False

        # Save user-reviewed job preserving exact raw text
        save_resp = client.post(
            "/api/v1/jobs",
            json={
                "title": body["draft"]["title"],
                "company_name": body["draft"]["company_name"],
                "canonical_url": body["draft"]["canonical_url"],
                "location": body["draft"]["location"],
                "work_mode": body["draft"]["work_mode"],
                "employment_type": body["draft"]["employment_type"],
                "salary_disclosed": False,
                "eligible_grad_years": body["draft"]["eligible_grad_years"],
                "allowed_degrees": body["draft"]["allowed_degrees"],
                "extracted_skills": body["draft"]["extracted_skills"],
                "jd_raw_text": raw_jd,
                "jd_parsed": {"sections": body["draft"]["sections"]},
                "import_method": "manual_paste",
            },
        )
        assert save_resp.status_code == 201
        saved = save_resp.json()
        job_id = saved["id"]
        assert saved["jd_raw_text"] == raw_jd.strip()
        assert saved["sources"][0]["source_name"] == "manual_jd"

        # Previewing same URL flags duplicate candidate
        re_parse = client.post(
            "/api/v1/jobs/import/parse",
            json={
                "jd_raw_text": raw_jd,
                "source_url": "https://forestcraft.example.com/intern?utm_source=twitter",
            },
        )
        assert len(re_parse.json()["duplicate_candidates"]) == 1

        # Saving again without allow_duplicate returns 409 Conflict
        dup_save = client.post(
            "/api/v1/jobs",
            json={
                "title": "Applied AI Engineer Intern",
                "company_name": "ForestCraft Systems",
                "canonical_url": "https://forestcraft.example.com/intern",
                "jd_raw_text": raw_jd,
                "import_method": "manual_paste",
            },
        )
        assert dup_save.status_code == 409

        # List, patch, detail, delete
        listed = client.get("/api/v1/jobs?q=ForestCraft")
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        patched = client.patch(
            f"/api/v1/jobs/{job_id}",
            json={"location": "Pune / Remote"},
        )
        assert patched.status_code == 200
        assert patched.json()["location"] == "Pune / Remote"
        assert patched.json()["jd_raw_text"] == raw_jd.strip()

        deleted = client.delete(f"/api/v1/jobs/{job_id}")
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/jobs/{job_id}").status_code == 404
