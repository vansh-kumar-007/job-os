"""Tests for P7.05B Evidence-Backed Cover Letter Generator & Full Phase 7 Integrated E2E."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess

from fastapi.testclient import TestClient
import httpx

from app.core.config import Settings
from app.main import create_app
from app.schemas.resume_tailoring import CompileTailoredVersionRequest
from app.services import latex_tailoring_service
from tests.test_p7_02_evidence_mapping import _seed_rich_candidate_db
from tests.test_p7_03_tailoring_and_e2e import (
    SAMPLE_TEMPLATE_TEX,
    _build_pdf_bytes,
    _make_app_with_fake_tectonic,
    _upload_baseline_pair,
)


def _seed_company_claims(db_path: Path, company_id: int) -> None:
    """Seed Verified, Likely, and Unverified company research claims for truthfulness verification."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO company_research_sources (
                company_id, url, canonical_url, domain, source_kind, source_tier,
                fetch_status, freshness_status, fetched_at, last_checked_at
            ) VALUES
                (?, 'https://meridianlabs.example/engineering', 'https://meridianlabs.example/engineering',
                 'meridianlabs.example', 'engineering_blog', 'tier1_official', 'fetched', 'fresh',
                 '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                (?, 'https://blog.example/meridian-note', 'https://blog.example/meridian-note',
                 'blog.example', 'other_public', 'tier2_secondary', 'fetched', 'fresh',
                 '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                (?, 'https://forum.example/unverified-rumor', 'https://forum.example/unverified-rumor',
                 'forum.example', 'other_public', 'tier3_unverified', 'fetched', 'fresh',
                 '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
            """,
            (company_id, company_id, company_id),
        )
        src_rows = conn.execute(
            "SELECT id, url FROM company_research_sources WHERE company_id = ? ORDER BY id ASC;",
            (company_id,),
        ).fetchall()
        s_ver, s_lik, s_unv = int(src_rows[0][0]), int(src_rows[1][0]), int(src_rows[2][0])

        conn.execute(
            """
            INSERT INTO company_research_claims (
                company_id, source_id, claim_category, claim_text, evidence_excerpt,
                source_url, confidence_level, verification_status, created_at, updated_at
            ) VALUES
                (?, ?, 'tech_stack', 'Meridian Labs builds Python FastAPI inference services.',
                 'Our serving API runs on FastAPI.', 'https://meridianlabs.example/engineering',
                 'Verified', 'user_verified', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                (?, ?, 'product_overview', 'Meridian Labs is testing latency telemetry pipelines.',
                 'Telemetry tests started.', 'https://blog.example/meridian-note',
                 'Likely', 'auto', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z'),
                (?, ?, 'hiring_signal', 'Speculated unverified acquisition rumor involving secret stealth drone project.',
                 'Unverified anonymous forum post.', 'https://forum.example/unverified-rumor',
                 'Unverified', 'auto', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
            """,
            (company_id, s_ver, company_id, s_lik, company_id, s_unv),
        )


def test_p7_05_cover_letter_truthfulness_claims_editing_ollama_and_empty_profile(
    tmp_path: Path,
) -> None:
    # Part A: Empty profile & zero company research -> honest placeholders, zero invented hype!
    settings_empty = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "empty_data",
        tectonic_cache_dir=tmp_path / "empty_tec",
        latex_temp_dir=tmp_path / "empty_tmp",
        jobos_env="test",
    )
    app_empty = create_app(settings_empty, enable_file_logging=False, init_db=True, init_vault=True)
    with TestClient(app_empty) as client_e:
        job_e = client_e.post(
            "/api/v1/jobs",
            json={
                "title": "Junior Backend Developer",
                "company_name": "Unknown Startup",
                "jd_raw_text": "Requirements:\n- Python\n- SQLite\n",
            },
        ).json()
        gen_e = client_e.post(
            f"/api/v1/jobs/{job_e['id']}/cover-letters/generate",
            json={"tone": "concise"},
        )
        assert gen_e.status_code == 201, gen_e.text
        data_e = gen_e.json()
        assert "[Candidate Name]" in data_e["generated_content_md"]
        assert "dream company" not in data_e["generated_content_md"].lower()
        assert any("company research" in w.lower() or "no verified/likely" in w.lower() for w in data_e["warnings"])
        assert any("motivation" in w.lower() for w in data_e["warnings"])
        assert data_e["approved_by_user"] is False

    # Part B: Full Ollama mock rejecting hallucinated claims while deterministic excludes Unverified
    ollama_calls = {"count": 0}

    def ollama_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if request.url.path == "/api/chat":
            ollama_calls["count"] += 1
            body = json.loads(request.content.decode("utf-8"))
            # Ensure privacy: <untrusted_data> markers used and zero real phone/secrets sent
            content_prompt = body["messages"][-1]["content"]
            assert "<untrusted_data" in content_prompt
            # Model attempts to hallucinate ungrounded 999% metric!
            return httpx.Response(
                200,
                json={
                    "message": {
                        "content": json.dumps(
                            {
                                "paragraphs": [
                                    "I built Python FastAPI services and boosted throughput by 999% at Google.",
                                    "I am eager to support Meridian Labs.",
                                ]
                            }
                        )
                    }
                },
            )
        return httpx.Response(404)

    settings_ol = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "ol_data",
        tectonic_cache_dir=tmp_path / "ol_tec",
        latex_temp_dir=tmp_path / "ol_tmp",
        ollama_default_model="qwen2.5:3b",
        jobos_env="test",
    )
    app_ol = create_app(
        settings_ol,
        enable_file_logging=False,
        init_db=True,
        init_vault=True,
    )
    with TestClient(app_ol) as c_ol:
        app_ol.state.orchestrator.router.ollama_transport = httpx.MockTransport(ollama_handler)
        _seed_rich_candidate_db(app_ol.state.db.db_path)
        job_resp = c_ol.post(
            "/api/v1/jobs",
            json={
                "title": "ML Infrastructure Engineer",
                "company_name": "Meridian Labs",
                "jd_raw_text": "Requirements:\n- Python and FastAPI\n- Scikit-learn\n- Go\n",
            },
        ).json()
        job_id = int(job_resp["id"])
        _seed_company_claims(app_ol.state.db.db_path, int(job_resp["company_id"]))
        c_ol.post(f"/api/v1/jobs/{job_id}/resume-intelligence/analyze", json={})

        # v1 Deterministic offline draft
        cl1 = c_ol.post(
            f"/api/v1/jobs/{job_id}/cover-letters/generate",
            json={
                "tone": "professional_direct",
                "user_motivation": "I want to build deterministic and well-tested inference APIs at Meridian Labs.",
                "include_likely_company_claims": True,
                "exclude_unverified_company_claims": True,
            },
        )
        assert cl1.status_code == 201, cl1.text
        l1 = cl1.json()
        assert l1["version_number"] == 1
        assert l1["provider"] == "deterministic"
        assert "Meridian Labs builds Python FastAPI inference services" in l1["generated_content_md"]
        assert "marked Likely" in l1["generated_content_md"]
        assert "anonymous forum" not in l1["generated_content_md"].lower()
        assert "drone" not in l1["generated_content_md"].lower()
        assert l1["ungrounded_sentences"] == []

        # Edit v1 with an ungrounded number -> flagged cleanly, original preserved untouched!
        ed = c_ol.patch(
            f"/api/v1/jobs/{job_id}/cover-letters/{l1['id']}",
            json={
                "user_edited_content_md": l1["generated_content_md"]
                + "\nI also scaled global cluster capacity by 450% across 19 regions.\n",
                "review_note": "Added rough thought for checking",
            },
        )
        assert ed.status_code == 200
        l1_ed = ed.json()
        assert l1_ed["generated_content_md"] == l1["generated_content_md"]
        assert "450%" in str(l1_ed["ungrounded_sentences"])

        # Cannot approve while ungrounded claims are unacknowledged!
        blk_app = c_ol.post(
            f"/api/v1/jobs/{job_id}/cover-letters/{l1['id']}/approve",
            json={"approve": True, "allow_ungrounded_ack": False},
        )
        assert blk_app.status_code == 400

        # generated_original.md on disk still equals untouched original!
        orig_file = settings_ol.jobos_data_dir / l1["artifact_folder_rel_path"] / "generated_original.md"
        assert orig_file.read_text(encoding="utf-8") == l1["generated_content_md"]

        # v2 Local Ollama draft -> hallucinates 999%, MUST be flagged in ungrounded_sentences!
        cl2 = c_ol.post(
            f"/api/v1/jobs/{job_id}/cover-letters/generate",
            json={"tone": "confident_natural", "use_local_ollama": True},
        )
        assert cl2.status_code == 201, cl2.text
        l2 = cl2.json()
        assert ollama_calls["count"] == 1
        assert l2["version_number"] == 2
        assert l2["provider"] == "ollama"
        assert any("999%" in u for u in l2["ungrounded_sentences"])

        # Verify append-only trigger on cover_letter_audit_logs
        with sqlite3.connect(app_ol.state.db.db_path) as conn:
            try:
                conn.execute("DELETE FROM cover_letter_audit_logs WHERE cover_letter_id = ?;", (l1["id"],))
                assert False, "Expected append-only DELETE trigger abort"
            except sqlite3.DatabaseError as exc:
                assert "append-only" in str(exc)


def test_full_phase7_pipeline_end_to_end(tmp_path: Path) -> None:
    """E2E: Master Resume Upload -> P7.02 Evidence -> P7.03 Tailor & Compile -> P7.04 PDF QA -> P7.05A Approve & Release -> P7.05B Cover Letter."""
    app, client, settings, fake_bin = _make_app_with_fake_tectonic(tmp_path)

    def fake_runner(cmd, **kwargs):
        outdir = None
        for idx, token in enumerate(cmd):
            if token == "--outdir" and idx + 1 < len(cmd):
                outdir = Path(cmd[idx + 1])
                break
        assert outdir is not None
        (outdir / "tailored_resume.pdf").write_bytes(
            _build_pdf_bytes(
                page_count=1,
                text="Vansh Kumar Python FastAPI SQLite Scikit-learn Automated Testing RESTful API",
            )
        )
        return subprocess.CompletedProcess(cmd, 0, stdout="E2E TeX ok", stderr="")

    with client:
        _seed_rich_candidate_db(app.state.db.db_path)
        baseline_pdf = _build_pdf_bytes(page_count=1, text="Vansh Kumar Original Resume")
        tex_doc_id, pdf_doc_id, baseline_tex_sha = _upload_baseline_pair(
            client, baseline_pdf, SAMPLE_TEMPLATE_TEX
        )

        # Record baseline disk paths & SHA256 before E2E
        with sqlite3.connect(app.state.db.db_path) as conn:
            orig_tex_rel = conn.execute(
                "SELECT stored_rel_path FROM resume_documents WHERE id = ?;", (tex_doc_id,)
            ).fetchone()[0]
            orig_pdf_rel = conn.execute(
                "SELECT stored_rel_path FROM resume_documents WHERE id = ?;", (pdf_doc_id,)
            ).fetchone()[0]

        job = client.post(
            "/api/v1/jobs",
            json={
                "title": "Senior Backend ML Engineer",
                "company_name": "Meridian Labs",
                "location": "Bengaluru",
                "jd_raw_text": (
                    "Requirements:\n"
                    "- Python and FastAPI backend services.\n"
                    "- Scikit-learn model serving & automated pytest testing.\n"
                ),
            },
        ).json()
        job_id = int(job["id"])
        company_id = int(job["company_id"])
        _seed_company_claims(app.state.db.db_path, company_id)

        # Create Application to verify resume + cover letter reference binding!
        app_row = client.post(
            "/api/v1/applications",
            json={"job_id": job_id, "initial_status": "preparing"},
        ).json()
        app_id = int(app_row["id"])

        # Step 1 (P7.02): Analyze JD & Map Evidence
        intl = client.post(f"/api/v1/jobs/{job_id}/resume-intelligence/analyze", json={})
        assert intl.status_code == 200
        assert intl.json()["coverage"]["is_ats_score"] is False

        # Step 2 (P7.03): Generate Format-Preserving Draft & Approve All Changes
        draft = client.post(f"/api/v1/jobs/{job_id}/resume-tailoring/draft", json={}).json()
        run_id = draft["id"]
        assert len(draft["changes"]) >= 1
        for ch in draft["changes"]:
            rev = client.post(
                f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{run_id}/changes/{ch['id']}/review",
                json={"decision": "approved"},
            )
            assert rev.status_code == 200

        # Compile Tailored v1 via E: Compiler
        ver = latex_tailoring_service.compile_approved_tailored_version(
            app.state.db,
            app.state.vault,
            settings,
            job_id,
            run_id,
            CompileTailoredVersionRequest(),
            command_runner=fake_runner,
            executable_finder=lambda n: str(fake_bin) if "tectonic" in n else None,
        )
        assert ver.compile_status == "succeeded"
        assert ver.approved_by_user is False

        # Step 3 (P7.04): Run Offline PDF QA Suite cleanly
        qa = client.post(
            "/api/v1/resumes/qa/run",
            json={
                "target_kind": "tailored_version",
                "tailored_version_id": ver.id,
                "job_id": job_id,
                "page_limit_policy": "exact_one_page",
                "strict_page_limit": True,
            },
        )
        assert qa.status_code == 200
        qa_data = qa.json()
        assert qa_data["overall_status"] in {"passed", "passed_with_warnings"}

        # Step 4 (P7.05A): Formally Approve & Release Resume Version
        app_v = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{ver.id}/transition",
            json={
                "action": "approve",
                "acknowledge_warnings": True,
                "acknowledged_warnings": qa_data["warnings"],
            },
        )
        assert app_v.status_code == 200
        assert app_v.json()["version"]["version_status"] == "approved"

        rel_v = client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/versions/{ver.id}/transition",
            json={"action": "release", "application_id": app_id},
        )
        assert rel_v.status_code == 200
        assert rel_v.json()["version"]["version_status"] == "released"

        # Step 5 (P7.05B): Generate Evidence-Backed Cover Letter Bound to Approved Version & Company Claims
        cl_res = client.post(
            f"/api/v1/jobs/{job_id}/cover-letters/generate",
            json={
                "tailored_version_id": ver.id,
                "tone": "professional_direct",
                "user_motivation": "Excited to contribute clean FastAPI model-serving APIs to Meridian Labs.",
            },
        )
        assert cl_res.status_code == 201
        cl = cl_res.json()
        assert cl["tailored_version_id"] == ver.id
        assert cl["ungrounded_sentences"] == []
        assert any(c["confidence_level"] == "Verified" and c["included_in_draft"] for c in cl["company_claims"])
        assert all(
            not (c["confidence_level"] == "Unverified" and c["included_in_draft"])
            for c in cl["company_claims"]
        )

        # Approve & bind to application + download exported .md and .txt artifacts
        cl_app = client.post(
            f"/api/v1/jobs/{job_id}/cover-letters/{cl['id']}/approve",
            json={"approve": True, "application_id": app_id},
        )
        assert cl_app.status_code == 200
        assert cl_app.json()["review_status"] == "approved"
        assert cl_app.json()["approved_by_user"] is True

        md_dl = client.get(f"/api/v1/jobs/cover-letters/{cl['id']}/files/md")
        txt_dl = client.get(f"/api/v1/jobs/cover-letters/{cl['id']}/files/txt")
        summary_dl = client.get(f"/api/v1/jobs/resume-tailoring/versions/{ver.id}/files/summary")
        assert md_dl.status_code == 200 and "Meridian Labs" in md_dl.text
        assert txt_dl.status_code == 200 and "Sincerely," in txt_dl.text
        assert summary_dl.status_code == 200 and "Human-Readable" in summary_dl.text

        # Confirm application stores BOTH references cleanly!
        app_after = client.get(f"/api/v1/applications/{app_id}").json()
        assert app_after["resume_version_ref"] and f"v{ver.version_number}" in app_after["resume_version_ref"]
        assert app_after["cover_letter_ref"] and f"id:{cl['id']}" in app_after["cover_letter_ref"]

        # Final Master Resume Immutability Check!
        assert hashlib.sha256((settings.jobos_data_dir / orig_tex_rel).read_bytes()).hexdigest() == baseline_tex_sha
        assert hashlib.sha256((settings.jobos_data_dir / orig_pdf_rel).read_bytes()).hexdigest() == hashlib.sha256(baseline_pdf).hexdigest()
