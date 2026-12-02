"""Comprehensive tests for P5.01: Original Resume Vault (PDF + LaTeX), Facts & Certifications."""

from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path

from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.core.config import Settings
from app.main import create_app


def _make_app(tmp_path: Path):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def _build_pdf_bytes(lines: list[str] | None, *, uri: str | None = None, title: str = "Test Resume") -> bytes:
    """Create a real multi-line PDF with Type1 Helvetica font and optional hyperlink annotation."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)
    res_dict = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})})
    page[NameObject("/Resources")] = res_dict

    if lines:
        ops = ["BT", "/F1 11 Tf", "50 740 Td", "15 TL"]
        for line in lines:
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({safe}) Tj T*")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        stream_ref = writer._add_object(stream)
        page[NameObject("/Contents")] = stream_ref

    if uri:
        writer.add_annotation(page_number=0, annotation=Link(rect=(50, 700, 300, 725), url=uri))

    writer.add_metadata({"/Title": title, "/Author": "Test Candidate"})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def test_resume_vault_pdf_tex_immutable_versioning_scanned_and_fact_promotion(
    tmp_path: Path,
) -> None:
    app, client = _make_app(tmp_path)
    pdf_lines = [
        "Education",
        "B.Tech Computer Science Engineering, CGPA 8.7/10, 2026",
        "Skills",
        "Python, FastAPI, SQLite, TypeScript",
        "Projects",
        "Distributed Job Tracker using FastAPI and SQLite FTS5",
        "Experience",
        "Backend Engineering Intern at CloudMint Systems (May 2025 - Jul 2025)",
        "Certifications",
        "AWS Cloud Practitioner Essentials",
        "Achievements",
        "Finalist in National Hackathon 2025",
    ]
    pdf_bytes = _build_pdf_bytes(pdf_lines, uri="https://github.com/example-user")
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

    tex_source = r"""
\documentclass[11pt,a4paper]{article}
\usepackage[margin=0.7in]{geometry}
\usepackage{hyperref}
\newcommand{\resumeItem}[1]{\item #1}
\begin{document}
\section{Education}
B.Tech Computer Science Engineering, CGPA 8.7/10, 2026
\section{Skills}
Python, FastAPI, SQLite, TypeScript, Docker
\section{Projects}
Distributed Job Tracker using FastAPI and SQLite FTS5
\href{https://github.com/example-user}{GitHub}
\section{Achievements}
Finalist in National Hackathon 2025
% Dangerous command inside comment or test check:
\write18{echo should_never_execute}
\end{document}
""".strip().encode("utf-8")
    tex_sha = hashlib.sha256(tex_source).hexdigest()

    with client:
        # 1. Seed existing profile so we verify approval respects existing fields & non-verified rule
        client.put(
            "/api/v1/profile",
            json={
                "full_name": "Candidate Name",
                "linkedin_url": "https://linkedin.com/in/existing-kept",
            },
        )

        # 2. Reject invalid fake PDF, traversal filename, and oversized file
        bad_pdf = client.post(
            "/api/v1/resumes/upload",
            json={"filename": "fake.pdf", "content_base64": _b64(b"NOT A REAL PDF")},
        )
        assert bad_pdf.status_code == 400
        bad_name = client.post(
            "/api/v1/resumes/upload",
            json={"filename": "../../evil.pdf", "content_base64": _b64(pdf_bytes)},
        )
        assert bad_name.status_code == 403
        bad_ext = client.post(
            "/api/v1/resumes/upload",
            json={"filename": "script.exe", "content_base64": _b64(b"MZ")},
        )
        assert bad_ext.status_code == 400

        # 3. Upload valid original PDF -> extracts text, links, metadata, previews & creates v1
        up_pdf = client.post(
            "/api/v1/resumes/upload",
            json={
                "filename": "My_Master_Resume.pdf",
                "content_base64": _b64(pdf_bytes),
                "title": "Primary 2026 Resume",
            },
        )
        assert up_pdf.status_code == 201, up_pdf.text
        v1 = up_pdf.json()
        assert v1["version_number"] == 1
        assert v1["pdf_document"]["sha256_checksum"] == pdf_sha
        assert v1["pdf_document"]["page_count"] == 1
        assert v1["pdf_document"]["extraction_status"] == "completed"
        assert "https://github.com/example-user" in v1["pdf_document"]["parsed_metadata"]["hyperlinks"]
        # Poppler preview image check if pdftoppm is installed on E:
        if v1["pdf_document"]["preview_urls"]:
            img_resp = client.get(v1["pdf_document"]["preview_urls"][0])
            assert img_resp.status_code == 200
            assert img_resp.content.startswith(b"\x89PNG")

        # Original bytes on download MUST match byte-for-byte
        dl_pdf = client.get(v1["pdf_document"]["download_url"])
        assert dl_pdf.status_code == 200
        assert dl_pdf.content == pdf_bytes

        # 4. Upload corresponding .tex attached to v1 pair -> compares PDF vs TEX without executing TeX!
        up_tex = client.post(
            "/api/v1/resumes/upload",
            json={
                "filename": "Original_Resume.tex",
                "content_base64": _b64(tex_source),
                "pair_id": v1["id"],
            },
        )
        assert up_tex.status_code == 201, up_tex.text
        paired = up_tex.json()
        assert paired["tex_document"]["sha256_checksum"] == tex_sha
        tex_meta = paired["tex_document"]["parsed_metadata"]
        assert tex_meta["document_class"] == "article"
        assert any(p["name"] == "hyperref" for p in tex_meta["packages"])
        assert "\\resumeItem" in tex_meta["custom_commands"]
        # Security warning captured statically without executing anything
        assert any("\\write18" in w for w in paired["tex_document"]["security_warnings"])
        # Consistency report compares PDF vs TEX honestly
        assert paired["consistency_status"] in {"consistent", "minor_differences", "discrepancies_found"}
        assert "visual_comparison_note" in paired["consistency_report"]

        # Pending facts MUST NOT auto-create skills before explicit review approval!
        assert client.get("/api/v1/skills").json()["skills"] == []

        # 5. Approve one skill fact + one portfolio link fact; reject one fact
        facts = paired["extracted_facts"]
        py_fact = next(f for f in facts if f["fact_type"] == "skill" and f["label"] == "Python")
        gh_fact = next(
            f for f in facts if f["fact_type"] == "portfolio_link" and "github.com" in f["label"]
        )
        other_fact = next(f for f in facts if f["id"] not in {py_fact["id"], gh_fact["id"]})

        app_py = client.post(
            f"/api/v1/resumes/facts/{py_fact['id']}/review",
            json={"decision": "approve", "reviewer_notes": "Confirmed resume skill"},
        )
        assert app_py.status_code == 200
        assert app_py.json()["review_status"] == "approved"
        skills_after = client.get("/api/v1/skills").json()["skills"]
        assert len(skills_after) == 1
        # Must remain user_declared (never auto-promoted to verified!) and L1
        assert skills_after[0]["verification_state"] == "user_declared"
        assert skills_after[0]["proficiency_level"] == "L1"

        client.post(f"/api/v1/resumes/facts/{gh_fact['id']}/review", json={"decision": "approve"})
        prof_after = client.get("/api/v1/profile").json()["profile"]
        assert prof_after["github_url"] == "https://github.com/example-user"
        assert prof_after["linkedin_url"] == "https://linkedin.com/in/existing-kept"

        rej = client.post(
            f"/api/v1/resumes/facts/{other_fact['id']}/review",
            json={"decision": "reject"},
        )
        assert rej.status_code == 200
        assert rej.json()["review_status"] == "rejected"

        # 6. Upload a NEW version v2 (blank scanned PDF) -> preserves v1 intact & flags scanned review!
        scanned_pdf = _build_pdf_bytes(lines=None, title="Scanned Page")
        up_v2 = client.post(
            "/api/v1/resumes/upload",
            json={
                "filename": "Scanned_Copy.pdf",
                "content_base64": _b64(scanned_pdf),
                "title": "Scanned v2",
            },
        )
        assert up_v2.status_code == 201
        v2 = up_v2.json()
        assert v2["version_number"] == 2
        assert v2["pdf_document"]["is_scanned_suspect"] is True
        assert v2["pdf_document"]["extraction_status"] == "scanned_manual_review"
        assert v2["extracted_facts"] == []
        # Verify v1 download is STILL byte-identical and untouched on disk!
        assert client.get(v1["pdf_document"]["download_url"]).content == pdf_bytes

        # 7. Independent association check: link v1's PDF + v1's TEX via explicit associate endpoint
        assoc = client.post(
            "/api/v1/resumes/pairs/associate",
            json={
                "pdf_doc_id": v1["pdf_document"]["id"],
                "tex_doc_id": paired["tex_document"]["id"],
                "title": "Re-associated Pair v3",
            },
        )
        assert assoc.status_code == 201
        assert assoc.json()["version_number"] == 3


def test_certifications_crud_document_proof_verification_and_skill_linking(
    tmp_path: Path,
) -> None:
    app, client = _make_app(tmp_path)
    cert_pdf = _build_pdf_bytes(["Certificate of Completion", "NPTEL Python for Data Science"])

    with client:
        # 1. Create pre-existing L2 skill "Python"
        sk = client.post(
            "/api/v1/skills",
            json={"display_name": "Python", "category": "language", "proficiency_level": "L2"},
        ).json()

        # 2. Reject creating verified cert WITHOUT proof
        bad_verif = client.post(
            "/api/v1/certifications",
            json={
                "name": "Fake Verified Cert",
                "issuing_organization": "Org",
                "status": "verified",
                "confirm_verified": True,
            },
        )
        assert bad_verif.status_code == 422

        # 3. Create free course completion linked to Python
        created = client.post(
            "/api/v1/certifications",
            json={
                "name": "Python for Data Science",
                "issuing_organization": "NPTEL",
                "category": "course_completion",
                "cost_type": "free_course_paid_exam",
                "cost_inr": 1000,
                "status": "completed",
                "issue_date": "2025-11-01",
                "skill_ids": [sk["id"]],
            },
        )
        assert created.status_code == 201, created.text
        c_data = created.json()
        cert_id = c_data["id"]
        assert c_data["verification_status"] == "user_declared"
        assert c_data["status"] == "completed"
        assert c_data["is_free"] is False
        assert len(c_data["linked_skills"]) == 1

        # Planned cert without proof starts strictly unverified
        planned_cert = client.post(
            "/api/v1/certifications",
            json={
                "name": "System Design Workshop",
                "issuing_organization": "TechGuild",
                "category": "participation",
                "cost_type": "free",
                "cost_inr": 0,
                "status": "planned",
            },
        )
        assert planned_cert.status_code == 201
        assert planned_cert.json()["verification_status"] == "unverified"
        assert planned_cert.json()["is_free"] is True
        # Must NOT inflate Python L2 -> L4/L5
        sk_now = client.get(f"/api/v1/skills/{sk['id']}").json()
        assert sk_now["proficiency_level"] == "L2"

        # 4. Upload certificate PDF -> promotes only to user_declared (NOT verified automatically!)
        up_doc = client.post(
            f"/api/v1/certifications/{cert_id}/document",
            json={"filename": "nptel_python.pdf", "content_base64": _b64(cert_pdf)},
        )
        assert up_doc.status_code == 200
        assert up_doc.json()["verification_status"] == "user_declared"
        assert up_doc.json()["certificate_sha256"] == hashlib.sha256(cert_pdf).hexdigest()
        dl_cert = client.get(up_doc.json()["certificate_download_url"])
        assert dl_cert.status_code == 200
        assert dl_cert.content == cert_pdf

        # 5. User explicitly confirms verification WITH proof -> updates cert & linked skill_evidence cleanly!
        verif_upd = client.patch(
            f"/api/v1/certifications/{cert_id}",
            json={"confirm_verified": True},
        )
        assert verif_upd.status_code == 200
        assert verif_upd.json()["status"] == "verified"
        assert verif_upd.json()["verification_status"] == "verified"
        sk_verified = client.get(f"/api/v1/skills/{sk['id']}").json()
        assert sk_verified["verification_state"] == "verified"
        assert sk_verified["proficiency_level"] == "L2"  # Still never auto-inflated!

        # 6. Delete certification removes certificate evidence and disk artifact cleanly
        vault_rel = verif_upd.json()["certificate_rel_path"]
        assert (tmp_path / "vault_data" / vault_rel).is_file()
        assert client.delete(f"/api/v1/certifications/{cert_id}").status_code == 204
        assert not (tmp_path / "vault_data" / vault_rel).exists()
        assert client.get(f"/api/v1/skills/{sk['id']}").json()["evidence"] == []
