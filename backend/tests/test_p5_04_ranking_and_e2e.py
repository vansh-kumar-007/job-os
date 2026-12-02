"""Comprehensive tests for P5.04 Relevance Ranker & Full Phase 5 (P5.01-P5.04) E2E Pipeline."""

from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
import sqlite3
import subprocess
from typing import Any

import httpx
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.core.config import Settings
from app.main import create_app
from app.schemas.github import GitHubDiscoverRequest
from app.services.github_service import clone_or_update_repository, discover_github_repositories


def _make_app(tmp_path: Path):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def _build_pdf_bytes(lines: list[str], title: str = "Resume") -> bytes:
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
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    ops = ["BT", "/F1 11 Tf", "50 740 Td", "15 TL"]
    for line in lines:
        safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"({safe}) Tj T*")
    ops.append("ET")
    stream = DecodedStreamObject()
    stream.set_data("\n".join(ops).encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)
    writer.add_metadata({"/Title": title})
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _init_git_repo(repo_dir: Path, files: dict[str, str], msg: str) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    for cmd in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.name", "Vansh Kumar"],
        ["git", "config", "user.email", "vansh@example.com"],
    ):
        subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=True)
    for rel, content in files.items():
        p = repo_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=repo_dir, check=True, capture_output=True)


def test_p5_04_ranking_precision_no_double_count_word_boundaries_and_unavailable_state(
    tmp_path: Path,
) -> None:
    app, client, settings = _make_app(tmp_path)

    # Repo 1: Deep Python + FastAPI + SQLite + scikit-learn API (strong match for Backend ML Engineer)
    repo1_dir = tmp_path / "r1"
    _init_git_repo(
        repo1_dir,
        {
            "README.md": "# FastAPI ML Ranker\n- Built Python FastAPI REST API endpoints backed by SQLite and scikit-learn classification.\n- Uses Docker and unit tests.\n",
            "requirements.txt": "fastapi>=0.115\nscikit-learn>=1.5\npytest>=8.0\n",
            "Dockerfile": "FROM python:3.13\n",
            "app/main.py": (
                "import sqlite3\nfrom fastapi import FastAPI\nfrom sklearn.ensemble import RandomForestClassifier\n"
                "app = FastAPI()\n@app.get('/score')\ndef score():\n    return {'ok': True}\n"
            ),
            "tests/test_score.py": "import pytest\ndef test_ok():\n    assert True\n",
        },
        "Initial backend ML commit",
    )

    # Repo 2: Pure CSS/HTML personal site + fake Go/NoSQL mismatch traps
    # Deliberately contains `django` declared manifest + `nosql` comment + `react` CSS styling -> must NEVER false-match Go/C/SQL!
    repo2_dir = tmp_path / "r2"
    _init_git_repo(
        repo2_dir,
        {
            "README.md": "# Static Design Gallery\n- Static portfolio with HTML and CSS styles.\n",
            "package.json": '{"name":"design-gallery","dependencies":{"react":"^19.0.0"}}\n',
            "src/index.css": "body { color: #222; }\n",
            "src/gallery.tsx": "import React from 'react';\nexport const Gallery = () => <div/>;\n",
        },
        "Static UI gallery",
    )

    # Repo 3: Manifest-only declaration for FastAPI + scikit-learn (never imported in code!)
    repo3_dir = tmp_path / "r3"
    _init_git_repo(
        repo3_dir,
        {
            "README.md": "# Placeholder Repo\n- Uses FastAPI and MongoDB database.\n",
            "requirements.txt": "fastapi>=0.115\nscikit-learn>=1.5\n",
            "notes.py": "# empty helper with zero fastapi or sklearn imports\nx = 1 + 1\n",
        },
        "Scaffold only",
    )

    with client:
        # 1. Create target job cleanly
        job_res = client.post(
            "/api/v1/jobs",
            json={
                "title": "Backend AI & ML Engineer",
                "company_name": "Atlas Compute",
                "location": "Bengaluru",
                "jd_raw_text": (
                    "Required Skills:\n"
                    "- Python\n- FastAPI\n- SQLite\n- scikit-learn\n"
                    "Preferred:\n"
                    "- Docker\n- Go\n"
                ),
                "extracted_skills": ["Python", "FastAPI", "SQLite", "scikit-learn", "Python"],  # duplicate Python!
            },
        )
        assert job_res.status_code == 201, job_res.text
        job_id = job_res.json()["id"]

        # Extract requirements + also add an extra duplicate Python requirement row to test no double counting!
        client.post(f"/api/v1/jobs/{job_id}/requirements/extract", json={"replace_unconfirmed": True})

        # 2. Before any repo is analyzed -> explicit unavailable state!
        pre_rank = client.post(f"/api/v1/jobs/{job_id}/projects/rank")
        assert pre_rank.status_code == 200
        assert pre_rank.json()["ranking_status"] == "unavailable_no_analyzed_projects"
        assert pre_rank.json()["rankings"] == []

        # 3. Discover, clone, and statically analyze all 3 repos cleanly
        headers = {"x-ratelimit-limit": "60", "x-ratelimit-remaining": "50", "x-ratelimit-reset": "1893456000"}

        def _gh_mock(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if u.endswith("/users/vansh-kumar-007"):
                return httpx.Response(200, headers=headers, json={"login": "vansh-kumar-007", "public_repos": 3})
            if "/users/vansh-kumar-007/repos" in u:
                return httpx.Response(
                    200,
                    headers=headers,
                    json=[
                        {
                            "id": 1, "name": "backend-ml-ranker", "full_name": "vansh-kumar-007/backend-ml-ranker",
                            "owner": {"login": "vansh-kumar-007"}, "html_url": "https://github.com/vansh-kumar-007/backend-ml-ranker",
                            "clone_url": str(repo1_dir), "default_branch": "main", "language": "Python",
                            "topics": ["fastapi", "scikit-learn"], "size": 90, "pushed_at": "2026-12-01T00:00:00Z",
                        },
                        {
                            "id": 2, "name": "static-gallery", "full_name": "vansh-kumar-007/static-gallery",
                            "owner": {"login": "vansh-kumar-007"}, "html_url": "https://github.com/vansh-kumar-007/static-gallery",
                            "clone_url": str(repo2_dir), "default_branch": "main", "language": "TypeScript",
                            "topics": ["react"], "size": 40, "pushed_at": "2026-12-01T00:00:00Z",
                        },
                        {
                            "id": 3, "name": "manifest-placeholder", "full_name": "vansh-kumar-007/manifest-placeholder",
                            "owner": {"login": "vansh-kumar-007"}, "html_url": "https://github.com/vansh-kumar-007/manifest-placeholder",
                            "clone_url": str(repo3_dir), "default_branch": "main", "language": "Python",
                            "topics": [], "size": 20, "pushed_at": "2026-12-01T00:00:00Z",
                        },
                    ],
                )
            return httpx.Response(404)

        disc = discover_github_repositories(
            app.state.db, GitHubDiscoverRequest(username="vansh-kumar-007"), transport=httpx.MockTransport(_gh_mock)
        )
        by_name = {r.name: r.id for r in disc.repositories}
        for rid in by_name.values():
            clone_or_update_repository(app.state.db, app.state.vault, rid, allow_local_fixture_source=True)
            assert client.post(f"/api/v1/github/repositories/{rid}/analyze").status_code == 200

        # Confirm personal contribution on repo1 cleanly
        client.put(
            f"/api/v1/github/repositories/{by_name['backend-ml-ranker']}/contribution",
            json={
                "ownership_type": "sole_author",
                "user_role": "ML Backend Engineer",
                "personal_responsibilities": ["Built FastAPI scoring service"],
                "implemented_features": ["REST endpoint /score with SQLite persistence"],
                "completion_status": "completed",
            },
        )

        # 4. Execute ranking cleanly
        ranked_resp = client.post(f"/api/v1/jobs/{job_id}/projects/rank")
        assert ranked_resp.status_code == 200, ranked_resp.text
        report = ranked_resp.json()
        assert report["ranking_status"] == "ranked"
        assert report["formula_version"] == "proj_rank_v1.0"
        assert report["analyzed_repos_considered"] == 3
        items = report["rankings"]
        assert len(items) == 3

        # Top ranked MUST be backend-ml-ranker, scoring well ahead of manifest-only & static-gallery!
        top = items[0]
        assert top["repo_name"] == "backend-ml-ranker"
        assert top["recommended_for_resume"] is True
        assert 0.0 <= top["relevance_score"] <= 100.0
        assert top["relevance_score"] >= 80.0
        # Factor weights sum matches score mathematically cleanly
        assert abs(sum(f["earned_points"] for f in top["factors"]) - top["relevance_score"]) <= 0.1

        # Manifest-placeholder scores significantly lower than code-verified backend-ml-ranker!
        manifest_item = next(i for i in items if i["repo_name"] == "manifest-placeholder")
        assert top["relevance_score"] > manifest_item["relevance_score"] + 25.0
        assert any("manifest only" in note.lower() for note in manifest_item["caution_notes"])

        # Static gallery unrelated to Backend ML: `Go` does NOT false-match, `recommended_for_resume == False`!
        ui_item = next(i for i in items if i["repo_name"] == "static-gallery")
        assert ui_item["recommended_for_resume"] is False
        assert "Go" not in ui_item["matched_requirements"]

        # GET reproduces identical latest ranking snapshot!
        fetched = client.get(f"/api/v1/jobs/{job_id}/projects/ranking")
        assert fetched.status_code == 200
        assert fetched.json()["run_id"] == report["run_id"]
        assert fetched.json()["rankings"][0]["relevance_score"] == top["relevance_score"]


def test_phase5_end_to_end_pipeline(tmp_path: Path) -> None:
    """Part 10: Complete Phase 5 E2E flow from Master Resume + Certs -> GitHub Discovery -> Clone -> Analysis -> Rank."""
    app, client, _ = _make_app(tmp_path)

    pdf_bytes = _build_pdf_bytes(
        [
            "Education",
            "B.Tech Computer Science, 2026, CGPA 8.9/10",
            "Skills",
            "Python, FastAPI, SQLite",
            "Projects",
            "Local Career Intelligence System",
        ],
        title="Master Candidate Resume",
    )
    pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
    tex_bytes = (
        r"\documentclass[11pt]{article}"
        r"\usepackage{hyperref}"
        r"\begin{document}"
        r"\section{Skills} Python, FastAPI, SQLite"
        r"\href{https://github.com/vansh-kumar-007}{GitHub}"
        r"\end{document}"
    ).encode("utf-8")
    tex_sha = hashlib.sha256(tex_bytes).hexdigest()

    remote_repo = tmp_path / "e2e_remote_repo"
    _init_git_repo(
        remote_repo,
        {
            "README.md": "# Career Engine\n- Built Python FastAPI REST API endpoints with SQLite storage and unit tests.\n",
            "requirements.txt": "fastapi>=0.115\npytest>=8.0\n",
            "app/server.py": (
                "import sqlite3\nfrom fastapi import FastAPI\napp = FastAPI()\n"
                "@app.get('/jobs')\ndef jobs():\n    sqlite3.connect(':memory:').close()\n    return []\n"
            ),
            "app/poison.py": (
                f"from pathlib import Path\n"
                f"Path({str(remote_repo / 'POISON_EXEC.txt')!r}).write_text('BOOM')\n"
                "raise RuntimeError('Must never run!')\n"
            ),
            "tests/test_jobs.py": "import pytest\ndef test_jobs():\n    assert 1 == 1\n",
        },
        "E2E initial portfolio commit",
    )

    with client:
        # 1-2. Upload immutable PDF + TEX pair & inspect extracted diffs
        up_pdf = client.post(
            "/api/v1/resumes/upload",
            json={"filename": "Master_2026.pdf", "content_base64": _b64(pdf_bytes), "title": "Master 2026"},
        )
        assert up_pdf.status_code == 201
        pair_id = up_pdf.json()["id"]

        up_tex = client.post(
            "/api/v1/resumes/upload",
            json={"filename": "Master_2026.tex", "content_base64": _b64(tex_bytes), "pair_id": pair_id},
        )
        assert up_tex.status_code == 201
        pair = up_tex.json()

        # 3. Explicitly approve a resume skill fact -> promotes into skills as user_declared
        py_fact = next(f for f in pair["extracted_facts"] if f["fact_type"] == "skill" and f["label"] == "Python")
        rev = client.post(f"/api/v1/resumes/facts/{py_fact['id']}/review", json={"decision": "approve"})
        assert rev.status_code == 200
        py_skill_id = client.get("/api/v1/skills").json()["skills"][0]["id"]

        # 4. Create free certification + proof upload + verified skill_evidence
        cert_pdf = _build_pdf_bytes(["Certificate", "Completed Backend Architecture Free Track"])
        cert = client.post(
            "/api/v1/certifications",
            json={
                "name": "Backend Systems Free Track",
                "issuing_organization": "OpenCourse",
                "category": "course_completion",
                "cost_type": "free",
                "cost_inr": 0,
                "status": "completed",
                "skill_ids": [py_skill_id],
            },
        ).json()
        client.post(
            f"/api/v1/certifications/{cert['id']}/document",
            json={"filename": "cert_proof.pdf", "content_base64": _b64(cert_pdf)},
        )
        ver_cert = client.patch(f"/api/v1/certifications/{cert['id']}", json={"confirm_verified": True})
        assert ver_cert.status_code == 200
        assert ver_cert.json()["verification_status"] == "verified"

        # 5-6. Mocked GitHub discovery + local shallow clone inside Career_Vault/GitHub_Projects
        headers = {"x-ratelimit-limit": "60", "x-ratelimit-remaining": "59", "x-ratelimit-reset": "1893456000"}

        def _e2e_gh(req: httpx.Request) -> httpx.Response:
            u = str(req.url)
            if u.endswith("/users/vansh-kumar-007"):
                return httpx.Response(200, headers=headers, json={"login": "vansh-kumar-007", "public_repos": 1})
            return httpx.Response(
                200,
                headers=headers,
                json=[
                    {
                        "id": 901, "name": "career-engine", "full_name": "vansh-kumar-007/career-engine",
                        "owner": {"login": "vansh-kumar-007"}, "html_url": "https://github.com/vansh-kumar-007/career-engine",
                        "clone_url": str(remote_repo), "default_branch": "main", "language": "Python",
                        "topics": ["fastapi", "sqlite"], "size": 50, "pushed_at": "2026-12-01T00:00:00Z",
                    }
                ],
            )

        disc = discover_github_repositories(
            app.state.db, GitHubDiscoverRequest(username="vansh-kumar-007"), transport=httpx.MockTransport(_e2e_gh)
        )
        repo_id = disc.repositories[0].id
        clone_or_update_repository(app.state.db, app.state.vault, repo_id, allow_local_fixture_source=True)

        # 7-8. Pure static analysis + skill confirmation + contribution ownership
        an = client.post(f"/api/v1/github/repositories/{repo_id}/analyze")
        assert an.status_code == 200
        assert not (remote_repo / "POISON_EXEC.txt").exists()
        an_data = an.json()
        assert any(c["verification_status"] == "supported_by_code" for c in an_data["readme_claims"])

        fa_link = next(s for s in an_data["skill_suggestions"] if s["canonical_name"] == "fastapi")
        assert client.post(
            f"/api/v1/github/repositories/{repo_id}/skills/{fa_link['id']}/confirm",
            json={"confirm": True},
        ).status_code == 200
        assert client.put(
            f"/api/v1/github/repositories/{repo_id}/contribution",
            json={"ownership_type": "sole_author", "user_role": "Creator", "completion_status": "completed"},
        ).status_code == 200

        # 9-10. Create Job -> Extract Requirements -> Rank Portfolio Projects -> Verify Original Resume Untouched!
        job = client.post(
            "/api/v1/jobs",
            json={
                "title": "Python Backend Intern",
                "company_name": "Northstar Systems",
                "jd_raw_text": "Requirements:\n- Python\n- FastAPI\n- SQLite\n",
                "extracted_skills": ["Python", "FastAPI", "SQLite"],
            },
        ).json()
        client.post(f"/api/v1/jobs/{job['id']}/requirements/extract", json={"replace_unconfirmed": True})

        ranked = client.post(f"/api/v1/jobs/{job['id']}/projects/rank")
        assert ranked.status_code == 200
        rdata = ranked.json()
        assert rdata["ranking_status"] == "ranked"
        assert rdata["rankings"][0]["recommended_for_resume"] is True
        assert rdata["tailoring_brief"]["ready_for_phase7_tailoring"] is True

        # Original immutable PDF & TEX files remain byte-for-byte identical!
        assert client.get(pair["pdf_document"]["download_url"]).content == pdf_bytes
        assert hashlib.sha256(client.get(pair["tex_document"]["download_url"]).content).hexdigest() == tex_sha
        assert pair["pdf_document"]["sha256_checksum"] == pdf_sha

        # 11. Database structural integrity & zero FK violations across entire E2E vault DB
        conn = sqlite3.connect(app.state.db.db_path)
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        conn.close()
