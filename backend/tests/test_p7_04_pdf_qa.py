"""Tests for P7.04 PDF QA Suite: Integrity, Links, Length Policy, Offline Spelling, Custom Dict & JD Coverage."""

from __future__ import annotations

import base64
import hashlib
import io
import sqlite3
import subprocess
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, TextStringObject

from app.core.config import Settings
from app.main import create_app
from app.schemas.resume_qa import PdfQaRunRequest
from app.schemas.resume_tailoring import CompileTailoredVersionRequest
from app.services import latex_tailoring_service, resume_qa_service
from tests.test_p7_02_evidence_mapping import _seed_rich_candidate_db
from tests.test_p7_03_tailoring_and_e2e import SAMPLE_TEMPLATE_TEX, _upload_baseline_pair


def _build_pdf_with_pages_and_links(
    pages: list[str],
    annotations_by_page: dict[int, list[dict[str, str]]] | None = None,
) -> bytes:
    """Create a real pypdf PDF with arbitrary page text, URI annotations & internal links cleanly."""
    # Build minimal per-page single PDFs via pypdf content streams cleanly
    writer = PdfWriter()
    for page_idx, body_text in enumerate(pages, start=1):
        escaped = body_text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 11 Tf 54 740 Td ({escaped}) Tj ET".encode("latin-1", errors="replace")
        objs = [
            b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
            b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
            b"4 0 obj << /Length " + str(len(stream)).encode() + b" >> stream\n" + stream + b"\nendstream endobj\n",
            b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        ]
        out = bytearray(b"%PDF-1.4\n")
        offsets = [0]
        for obj in objs:
            offsets.append(len(out))
            out.extend(obj)
        xref_pos = len(out)
        out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode())
        out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
        page_reader = PdfReader(io.BytesIO(bytes(out)))
        added = writer.add_page(page_reader.pages[0])

        annots_cfg = (annotations_by_page or {}).get(page_idx, [])
        if annots_cfg:
            annot_arr = ArrayObject()
            for item in annots_cfg:
                rect = ArrayObject([NumberObject(50), NumberObject(700), NumberObject(200), NumberObject(720)])
                if item.get("kind") == "internal":
                    annot_dict = DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Annot"),
                            NameObject("/Subtype"): NameObject("/Link"),
                            NameObject("/Rect"): rect,
                            NameObject("/A"): DictionaryObject(
                                {
                                    NameObject("/S"): NameObject("/GoTo"),
                                    NameObject("/D"): TextStringObject(item["uri"]),
                                }
                            ),
                        }
                    )
                else:
                    annot_dict = DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Annot"),
                            NameObject("/Subtype"): NameObject("/Link"),
                            NameObject("/Rect"): rect,
                            NameObject("/A"): DictionaryObject(
                                {
                                    NameObject("/S"): NameObject("/URI"),
                                    NameObject("/URI"): TextStringObject(item["uri"]),
                                }
                            ),
                        }
                    )
                annot_arr.append(writer._add_object(annot_dict))
            added[NameObject("/Annots")] = annot_arr

    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_isolated_app(tmp_path: Path):
    fake_bin = tmp_path / "tectonic_bin" / "tectonic.exe"
    fake_bin.parent.mkdir(parents=True, exist_ok=True)
    fake_bin.write_bytes(b"FAKE_TECTONIC_EXE")
    cache_dir = tmp_path / "e_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "bundle.index").write_text("cached", encoding="utf-8")

    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        tectonic_executable_path=str(fake_bin),
        tectonic_cache_dir=cache_dir,
        latex_temp_dir=tmp_path / "e_tmp",
        jobos_env="test",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings, fake_bin


def _upload_pdf_doc(client: TestClient, pdf_bytes: bytes, name: str = "sample.pdf") -> int:
    resp = client.post(
        "/api/v1/resumes/upload",
        json={
            "file_kind": "pdf",
            "filename": name,
            "content_base64": base64.b64encode(pdf_bytes).decode("ascii"),
            "title": name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["pdf_document"]["id"]


def test_p7_04_text_integrity_corrupt_scanned_encrypted_and_stale_hash(tmp_path: Path) -> None:
    app, client, settings, _ = _make_isolated_app(tmp_path)
    with client:
        # 1. Valid clean 1-page PDF preserving technical vocab + catching spelling errors
        good_pdf = _build_pdf_with_pages_and_links(
            [
                "Vansh Kumar Python FastAPI PyTorch SQLite PostgreSQL Kubernetes OAuth microservices. "
                "Responsible for building recieve handlers with zero responsibilty gaps and automated unit testing."
            ],
            annotations_by_page={
                1: [
                    {"uri": "https://github.com/vansh-kumar-007/ml-serving-api"},
                    {"uri": "page1_anchor", "kind": "internal"},
                ]
            },
        )
        good_doc_id = _upload_pdf_doc(client, good_pdf, "clean_resume.pdf")
        orig_sha = hashlib.sha256(good_pdf).hexdigest()

        res = client.post(
            "/api/v1/resumes/qa/run",
            json={
                "target_kind": "resume_document",
                "resume_document_id": good_doc_id,
                "page_limit_policy": "exact_one_page",
            },
        )
        assert res.status_code == 200, res.text
        qa = res.json()
        assert qa["overall_status"] == "passed_with_warnings"
        assert qa["pdf_sha256"] == orig_sha
        assert qa["is_stale_hash"] is False
        assert qa["page_count"] == 1
        assert qa["json_report_rel_path"]
        assert qa["markdown_report_rel_path"]

        # Technical vocabulary MUST NOT appear in spelling findings, while real typos MUST be flagged!
        flagged_words = {s["word"].lower() for s in qa["spelling_findings"]}
        assert "fastapi" not in flagged_words
        assert "pytorch" not in flagged_words
        assert "postgresql" not in flagged_words
        assert "oauth" not in flagged_words
        assert "microservices" not in flagged_words
        assert "recieve" in flagged_words
        assert "responsibilty" in flagged_words

        # Download both JSON & Markdown reports cleanly
        jr = client.get(f"/api/v1/resumes/qa/runs/{qa['id']}/report/json")
        mr = client.get(f"/api/v1/resumes/qa/runs/{qa['id']}/report/markdown")
        assert jr.status_code == 200
        assert mr.status_code == 200
        assert "recieve" in mr.text

        # Custom dictionary workflow suppresses flagged word on subsequent QA run!
        add_dict = client.post(
            "/api/v1/resumes/qa/dictionary",
            json={"term": "recieve", "category": "user_custom", "notes": "Accepted intentionally for test"},
        )
        assert add_dict.status_code == 201
        res2 = client.post(
            "/api/v1/resumes/qa/run",
            json={"target_kind": "resume_document", "resume_document_id": good_doc_id},
        ).json()
        assert "recieve" not in {s["word"].lower() for s in res2["spelling_findings"]}

        # Orchestrator ledger logged QA execution!
        runs = client.get("/api/v1/agents/runs?task_id=resume_qa.run_pdf_quality_checks").json()
        assert len(runs) >= 1 and runs[0]["status"] == "succeeded"

        # Hash invalidation + failed QA NOT overwriting prior passed QA run!
        with sqlite3.connect(app.state.db.db_path) as conn:
            rel_path = conn.execute(
                "SELECT stored_rel_path FROM resume_documents WHERE id = ?;", (good_doc_id,)
            ).fetchone()[0]
        disk_p = app.state.vault.resolve_safe_path(rel_path)
        disk_p.write_bytes(b"CORRUPTED_BYTES_NOT_A_PDF")

        hist_before = client.get(
            f"/api/v1/resumes/qa/history?target_kind=resume_document&target_id={good_doc_id}"
        ).json()
        assert hist_before["latest_run"]["is_stale_hash"] is True
        assert hist_before["latest_passed_run"] is None

        fail_run = client.post(
            "/api/v1/resumes/qa/run",
            json={"target_kind": "resume_document", "resume_document_id": good_doc_id},
        ).json()
        assert fail_run["overall_status"] == "failed"
        assert fail_run["blocking_errors"]

        # Restore original good PDF -> history still retains BOTH prior passed run AND failed run (non-overwriting!)
        disk_p.write_bytes(good_pdf)
        hist_after = client.get(
            f"/api/v1/resumes/qa/history?target_kind=resume_document&target_id={good_doc_id}"
        ).json()
        assert hist_after["latest_run"]["overall_status"] == "failed"
        assert hist_after["latest_passed_run"] is not None
        assert hist_after["latest_passed_run"]["overall_status"] == "passed_with_warnings"

        # 2. Image-only / empty PDF -> blocked (never silently passes as text extraction!)
        scanned_pdf = _build_pdf_with_pages_and_links(["   "])
        scanned_id = _upload_pdf_doc(client, scanned_pdf, "scanned.pdf")
        scanned_qa = client.post(
            "/api/v1/resumes/qa/run",
            json={"target_kind": "resume_document", "resume_document_id": scanned_id},
        ).json()
        assert scanned_qa["overall_status"] == "blocked"
        assert any("OCR" in err for err in scanned_qa["blocking_errors"])

        # 3. Encrypted PDF -> blocked cleanly
        enc_writer = PdfWriter()
        enc_writer.append(PdfReader(io.BytesIO(good_pdf)))
        enc_writer.encrypt("secret_pw")
        enc_buf = io.BytesIO()
        enc_writer.write(enc_buf)
        enc_id = _upload_pdf_doc(client, enc_buf.getvalue(), "encrypted.pdf")
        enc_qa = client.post(
            "/api/v1/resumes/qa/run",
            json={"target_kind": "resume_document", "resume_document_id": enc_id},
        ).json()
        assert enc_qa["overall_status"] == "blocked"


def test_p7_04_links_ssrf_page_policy_and_jd_keyword_coverage_honesty(tmp_path: Path) -> None:
    app, client, settings, fake_bin = _make_isolated_app(tmp_path)
    with client:
        _seed_rich_candidate_db(app.state.db.db_path)

        # JD requires Python, FastAPI, Scikit-learn, PostgreSQL (supported via SQLite sibling), GraphQL (unsupported!) & Docker
        jd_text = (
            "Requirements:\n"
            "- Strong Python and FastAPI skills.\n"
            "- Machine learning model deployment with Scikit-learn.\n"
            "- PostgreSQL and Docker proficiency.\n"
            "- GraphQL API experience.\n"
        )
        job_id = client.post(
            "/api/v1/jobs",
            json={
                "title": "ML Backend Engineer",
                "company_name": "Meridian Labs",
                "jd_raw_text": jd_text,
            },
        ).json()["id"]
        client.post(f"/api/v1/jobs/{job_id}/resume-intelligence/analyze", json={})

        # Craft PDF with:
        # - 2 pages (sparse 2nd page -> awkward page split warning + strict_page_limit violation test)
        # - mentions GraphQL (even though candidate GraphQL fact was rejected / unsupported -> in_pdf_without_verified_evidence!)
        # - omits Docker & Scikit-learn (even though Scikit-learn HAS direct evidence -> evidenced_but_missing_from_pdf!)
        # - external URLs: github valid public, 404 broken public, insecure http://, malformed linkedin.com/in/, loopback SSRF!
        two_page_pdf = _build_pdf_with_pages_and_links(
            [
                "Vansh Kumar Software Engineer Python FastAPI Postgres GraphQL "
                "https://github.com/vansh-kumar-007/ml-serving-api https://github.com/vansh-kumar-007/ml-serving-api "
                "http://insecure-example.org/demo https://127.0.0.1/admin https://example.com/missing-page",
                "Trailing line.",
            ],
            annotations_by_page={
                1: [
                    {"uri": "https://linkedin.com/in/"},
                ]
            },
        )
        doc_id = _upload_pdf_doc(client, two_page_pdf, "twopage_links.pdf")

        def _mock_ext(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if "robots.txt" in u:
                return httpx.Response(200, text="User-agent: *\nAllow: /\n")
            if "missing-page" in u:
                return httpx.Response(404, text="Not found")
            if "github.com" in u:
                return httpx.Response(200, text="ok")
            raise httpx.ConnectTimeout("timeout")

        qa = resume_qa_service.run_pdf_qa(
            app.state.db,
            app.state.vault,
            settings,
            PdfQaRunRequest(
                target_kind="resume_document",
                resume_document_id=doc_id,
                job_id=job_id,
                page_limit_policy="max_one_page",
                strict_page_limit=True,
                check_external_links=True,
            ),
            dns_resolver=lambda host: ["93.184.216.34"] if host not in {"127.0.0.1"} else ["127.0.0.1"],
            http_transport=httpx.MockTransport(_mock_ext),
        )

        # Page length policy failed strictly AND awkward page split flagged!
        assert qa.overall_status == "failed"
        page_chk = next(c for c in qa.checks if c.check_key == "page_count")
        assert page_chk.status == "failed" and page_chk.blocking is True
        assert any("Awkward page split" in w for w in qa.warnings)

        # Verify no-strict 2-page policy does NOT fail page_count check!
        qa_two_ok = resume_qa_service.run_pdf_qa(
            app.state.db,
            app.state.vault,
            settings,
            PdfQaRunRequest(
                target_kind="resume_document",
                resume_document_id=doc_id,
                job_id=job_id,
                page_limit_policy="max_two_pages",
                strict_page_limit=True,
                check_external_links=False,
            ),
        )
        page_chk_two = next(c for c in qa_two_ok.checks if c.check_key == "page_count")
        assert page_chk_two.blocking is False

        # Verify Hyperlinks breakdown: SSRF blocked on 127.0.0.1, broken 404, duplicate GitHub, malformed LinkedIn, http unverified!
        by_url = [l for l in qa.hyperlinks]
        statuses = {l.destination_url: l.validation_status for l in by_url}
        assert statuses["https://github.com/vansh-kumar-007/ml-serving-api"] in {"reachable", "duplicate"}
        assert any(l.validation_status == "duplicate" for l in by_url)
        assert statuses["https://127.0.0.1/admin"] == "ssrf_blocked"
        assert statuses["https://example.com/missing-page"] == "broken_not_found"
        assert statuses["https://linkedin.com/in/"] == "malformed"
        assert statuses["http://insecure-example.org/demo"] == "unverified"

        # Verify JD Keyword Coverage: Non-ATS disclaimer + synonym Postgres->PostgreSQL + GraphQL unverified + Scikit-learn evidenced-missing!
        cov = qa.coverage_report
        assert cov is not None
        assert cov.is_ats_score is False
        assert "NOT an employer ATS score" in cov.disclaimer
        by_lbl = {item.display_label: item for item in cov.items}
        assert by_lbl["PostgreSQL"].match_status == "normalized_or_synonym_match"
        assert by_lbl["GraphQL"].in_pdf_without_verified_evidence is True
        assert "GraphQL" in cov.in_pdf_without_verified_evidence
        assert by_lbl["Scikit-learn"].evidenced_but_missing_from_pdf is True
        assert "Scikit-learn" in cov.evidenced_but_missing_from_pdf


def test_p7_04_tailored_version_qa_robots_and_reading_order_fragmentation(tmp_path: Path) -> None:
    app, client, settings, fake_bin = _make_isolated_app(tmp_path)
    with client:
        _seed_rich_candidate_db(app.state.db.db_path)
        baseline_pdf = _build_pdf_with_pages_and_links(
            ["Vansh Kumar Python FastAPI Scikit-learn SQLite"]
        )
        _upload_baseline_pair(client, baseline_pdf, SAMPLE_TEMPLATE_TEX)
        job_id = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend ML Engineer",
                "company_name": "Meridian Labs",
                "jd_raw_text": "Requirements:\n- Python\n- FastAPI\n- Scikit-learn\n",
            },
        ).json()["id"]
        draft = client.post(f"/api/v1/jobs/{job_id}/resume-tailoring/draft", json={}).json()
        client.post(
            f"/api/v1/jobs/{job_id}/resume-tailoring/runs/{draft['id']}/changes/{draft['changes'][0]['id']}/review",
            json={"decision": "approved"},
        )

        fragmented_text = " ".join(["a"] * 22 + ["Python", "FastAPI", "Engineering", "Resume", "https://restricted.example.org/profile"])
        compiled_pdf = _build_pdf_with_pages_and_links([fragmented_text])

        def _fake_tectonic(cmd, **kwargs):
            if "--version" in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout="Tectonic 0.17.0\n", stderr="")
            out_dir = Path(cmd[cmd.index("--outdir") + 1])
            (out_dir / f"{Path(cmd[-1]).stem}.pdf").write_bytes(compiled_pdf)
            (out_dir / f"{Path(cmd[-1]).stem}.log").write_text("Output cleanly generated.", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        ver = latex_tailoring_service.compile_approved_tailored_version(
            app.state.db,
            app.state.vault,
            settings,
            job_id,
            draft["id"],
            CompileTailoredVersionRequest(),
            command_runner=_fake_tectonic,
            executable_finder=lambda _: str(fake_bin),
        )

        def _robots_disallow(req: httpx.Request) -> httpx.Response:
            if "robots.txt" in str(req.url):
                return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
            return httpx.Response(200, text="Should not fetch")

        qa = resume_qa_service.run_pdf_qa(
            app.state.db,
            app.state.vault,
            settings,
            PdfQaRunRequest(
                target_kind="tailored_version",
                tailored_version_id=ver.id,
                check_external_links=True,
                page_limit_policy="max_one_page",
            ),
            dns_resolver=lambda _: ["93.184.216.34"],
            http_transport=httpx.MockTransport(_robots_disallow),
        )
        assert qa.tailored_version_id == ver.id
        assert qa.job_id == job_id
        assert qa.overall_status == "passed_with_warnings"
        assert any("fragmentation" in w.lower() for w in qa.warnings)
        assert any(
            l.destination_url == "https://restricted.example.org/profile" and l.validation_status == "unverified"
            for l in qa.hyperlinks
        )
        # Verify QA report files live cleanly inside Companies/.../02_Resume/.../qa/
        assert qa.json_report_rel_path and "/qa/" in qa.json_report_rel_path

