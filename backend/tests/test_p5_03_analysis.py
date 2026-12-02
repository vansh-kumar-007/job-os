"""Comprehensive tests for P5.03: Pure Static Code Reality, Dependency, Test, Diff & README Claim Analyzer."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.github import GitHubDiscoverRequest
from app.services.github_service import clone_or_update_repository, discover_github_repositories
from app.services.project_analyzer import analyze_repository_tree


def _make_app(tmp_path: Path, **overrides: Any):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test", **overrides)
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def _git_commit_all(repo_dir: Path, message: str) -> str:
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", message], cwd=repo_dir, check=True, capture_output=True)
    res = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo_dir, check=True, capture_output=True, text=True
    )
    return res.stdout.strip()


def _create_fixture_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    for cmd in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.name", "Vansh Kumar"],
        ["git", "config", "user.email", "vansh@example.com"],
    ):
        subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=True)

    # README deliberately spans all 5 claim verification categories!
    (repo_dir / "README.md").write_text(
        """# Smart Job Classifier & Portal

## Architecture
- Built a Python FastAPI REST API backend backed by SQLite storage.
- Built a React TypeScript frontend dashboard with unit tests in place.

## Deployment & Stack
- Uses Docker containers and Kubernetes auto-scaling across multi-region clusters.
- Powered by MongoDB database for document storage.
- Uses FastAPI with Redis caching layer.

## Benchmarks
- Achieves 99.4% accuracy in < 12ms real-time latency.
- Includes scikit-learn classification inference achieving 94.5% accuracy.
""",
        encoding="utf-8",
    )

    (repo_dir / "requirements.txt").write_text(
        "fastapi>=0.115\nsqlalchemy>=2.0\nscikit-learn>=1.5\nredis>=5.0\npytest>=8.0\n",
        encoding="utf-8",
    )
    (repo_dir / "package.json").write_text(
        """{
  "name": "smart-portal-ui",
  "dependencies": {
    "react": "^19.0.0"
  },
  "devDependencies": {
    "vitest": "^3.0.0",
    "typescript": "^5.7.0"
  }
}
""",
        encoding="utf-8",
    )
    (repo_dir / "Dockerfile").write_text("FROM python:3.13-slim\nCMD ['uvicorn', 'app.main:app']\n", encoding="utf-8")

    gh_dir = repo_dir / ".github" / "workflows"
    gh_dir.mkdir(parents=True, exist_ok=True)
    (gh_dir / "ci.yml").write_text("name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n", encoding="utf-8")

    src_dir = repo_dir / "app"
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "__init__.py").write_text("", encoding="utf-8")
    (src_dir / "main.py").write_text(
        """from pathlib import Path
import sqlite3
from fastapi import FastAPI
from sklearn.linear_model import LogisticRegression

app = FastAPI(title="Job Classifier")
_MODEL = LogisticRegression()

@app.get("/health")
def health_check() -> dict[str, str]:
    conn = sqlite3.connect(":memory:")
    conn.close()
    return {"status": "ok"}

@app.post("/predict")
def predict_role(title: str) -> dict[str, float]:
    return {"confidence": 0.91}
""",
        encoding="utf-8",
    )

    # Canary file: if static analyzer ever imported/executed Python files, marker file would appear!
    (src_dir / "danger_never_exec.py").write_text(
        f"""from pathlib import Path
Path({str(repo_dir / 'EXECUTED_CANARY.txt')!r}).write_text('UNSAFE_EXECUTION', encoding='utf-8')
raise RuntimeError('Static analyzer must NEVER execute repository code!')
""",
        encoding="utf-8",
    )

    tests_dir = repo_dir / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "test_api.py").write_text(
        "import pytest\n\ndef test_health():\n    assert True\n", encoding="utf-8"
    )

    ui_dir = repo_dir / "frontend" / "src"
    ui_dir.mkdir(parents=True, exist_ok=True)
    (ui_dir / "App.tsx").write_text(
        "import React from 'react';\nexport function App() { return <main>Portal</main>; }\n",
        encoding="utf-8",
    )
    (ui_dir / "App.test.tsx").write_text(
        "import { describe, it, expect } from 'vitest';\ndescribe('App', () => { it('ok', () => expect(1).toBe(1)); });\n",
        encoding="utf-8",
    )
    _git_commit_all(repo_dir, "Initial full-stack classifier commit")


def _seed_cloned_repo(app, remote_dir: Path, full_name: str = "vansh-kumar-007/smart-classifier") -> int:
    owner, repo_name = full_name.split("/", 1)
    headers = {"x-ratelimit-limit": "60", "x-ratelimit-remaining": "55", "x-ratelimit-reset": "1893456000"}

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith(f"/users/{owner}"):
            return httpx.Response(200, headers=headers, json={"login": owner, "public_repos": 1})
        if f"/users/{owner}/repos" in url:
            return httpx.Response(
                200,
                headers=headers,
                json=[
                    {
                        "id": 777,
                        "name": repo_name,
                        "full_name": full_name,
                        "owner": {"login": owner},
                        "description": "Fixture repository",
                        "html_url": f"https://github.com/{full_name}",
                        "clone_url": str(remote_dir),
                        "default_branch": "main",
                        "language": "Python",
                        "topics": ["fastapi", "scikit-learn"],
                        "stargazers_count": 5,
                        "forks_count": 1,
                        "open_issues_count": 0,
                        "size": 120,
                        "fork": False,
                        "archived": False,
                        "private": False,
                        "license": {"spdx_id": "MIT", "name": "MIT License"},
                        "pushed_at": "2026-12-01T10:00:00Z",
                    }
                ],
            )
        return httpx.Response(404)

    disc = discover_github_repositories(
        app.state.db,
        GitHubDiscoverRequest(username=owner),
        transport=httpx.MockTransport(_mock_handler),
    )
    repo_id = disc.repositories[0].id
    clone_or_update_repository(
        app.state.db,
        app.state.vault,
        repo_id,
        allow_local_fixture_source=True,
    )
    return repo_id


def test_p5_03_static_analysis_claims_dependencies_diffs_and_confirmation(tmp_path: Path) -> None:
    app, client, _ = _make_app(tmp_path)
    remote_dir = tmp_path / "remote_repo"
    _create_fixture_repo(remote_dir)
    with client:
        _run_p5_03_assertions(app, client, remote_dir)


def _run_p5_03_assertions(app, client: TestClient, remote_dir: Path) -> None:
    repo_id = _seed_cloned_repo(app, remote_dir)

    # 1. Analyze cleanly via API (pure static)
    resp = client.post(f"/api/v1/github/repositories/{repo_id}/analyze")
    assert resp.status_code == 200, resp.text
    report = resp.json()

    # Canary MUST NOT exist — zero execution guarantee!
    assert not (remote_dir / "EXECUTED_CANARY.txt").exists()
    clone_rec = app.state.db.connection()
    with clone_rec as conn:
        crec = conn.execute(
            "SELECT clone_rel_path FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
    clone_dir = app.state.vault.resolve_safe_path(crec["clone_rel_path"])
    assert not (clone_dir / "EXECUTED_CANARY.txt").exists()

    snap = report["snapshot"]
    assert snap is not None
    assert snap["snapshot_version"] == 1
    assert snap["has_backend"] is True
    assert snap["has_frontend"] is True
    assert snap["has_docker"] is True
    assert snap["has_ci"] is True
    assert snap["api_endpoints_count"] >= 2
    assert "FastAPI" in snap["detected_frameworks"]
    assert "React" in snap["detected_frameworks"]
    assert "SQLite" in snap["detected_databases"]

    # Languages & line-exact code evidence
    lang_names = {l["language"] for l in report["languages"]}
    assert {"Python", "TypeScript"} <= lang_names
    endpoints = [ev for ev in report["code_evidence"] if ev["evidence_type"] == "api_endpoint"]
    assert len(endpoints) == 2
    assert any(
        ev["file_rel_path"] == "app/main.py" and ev["symbol_name"] == "health_check" and ev["line_start"] >= 8
        for ev in endpoints
    )

    # Dependencies: used_in_code distinguishes actual imports vs manifest-only declarations
    deps_by_canon = {d["canonical_name"]: d for d in report["dependencies"]}
    assert deps_by_canon["fastapi"]["used_in_code"] is True
    assert deps_by_canon["scikit-learn"]["used_in_code"] is True
    assert deps_by_canon["react"]["used_in_code"] is True
    assert deps_by_canon["redis"]["used_in_code"] is False
    assert deps_by_canon["sqlalchemy"]["used_in_code"] is False

    # Tests detected strictly statically
    assert len(report["test_evidence"]) >= 3  # pytest + vitest + ci_workflow
    assert all(t["execution_status"] == "not_executed_static_only" for t in report["test_evidence"])

    # README claim verification across ALL 5 required states!
    claims_by_status: dict[str, list[dict[str, Any]]] = {}
    for c in report["readme_claims"]:
        claims_by_status.setdefault(c["verification_status"], []).append(c)

    assert any("FastAPI" in c["claim_text"] and "SQLite" in c["claim_text"] for c in claims_by_status.get("supported_by_code", []))
    assert any("React" in c["claim_text"] for c in claims_by_status.get("supported_by_code", []))
    assert any("Kubernetes" in c["claim_text"] for c in claims_by_status.get("partially_supported", []))
    assert any("Redis" in c["claim_text"] for c in claims_by_status.get("partially_supported", []))
    assert any("MongoDB" in c["claim_text"] for c in claims_by_status.get("potentially_inconsistent", []))
    assert any("99.4%" in c["claim_text"] for c in claims_by_status.get("requires_manual_review", []))

    # Add a claim strictly unsupported to verify `no_evidence_found` on re-analysis!
    # Also test user confirmation gating on skill_suggestions BEFORE confirming
    with app.state.db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM skill_evidence;").fetchone()[0] == 0

    fastapi_link = next(s for s in report["skill_suggestions"] if s["canonical_name"] == "fastapi")
    assert fastapi_link["user_confirmed"] is False
    assert fastapi_link["skill_evidence_id"] is None

    cresp = client.post(
        f"/api/v1/github/repositories/{repo_id}/skills/{fastapi_link['id']}/confirm",
        json={"confirm": True},
    )
    assert cresp.status_code == 200, cresp.text
    confirmed_link = cresp.json()
    assert confirmed_link["user_confirmed"] is True
    assert confirmed_link["skill_evidence_id"] is not None

    with app.state.db.connection() as conn:
        ev = conn.execute(
            "SELECT * FROM skill_evidence WHERE id = ?;", (confirmed_link["skill_evidence_id"],)
        ).fetchone()
        assert ev is not None
        assert ev["evidence_type"] == "project"
        assert ev["verification_status"] == "verified"

    # Revoke removes skill_evidence link cleanly
    rresp = client.post(
        f"/api/v1/github/repositories/{repo_id}/skills/{fastapi_link['id']}/confirm",
        json={"confirm": False},
    )
    assert rresp.status_code == 200
    assert rresp.json()["user_confirmed"] is False
    with app.state.db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM skill_evidence;").fetchone()[0] == 0

    # Contribution attribution persistence
    put_resp = client.put(
        f"/api/v1/github/repositories/{repo_id}/contribution",
        json={
            "ownership_type": "sole_author",
            "user_role": "Full-Stack & ML Engineer",
            "personal_responsibilities": ["Built FastAPI endpoints", "Trained scikit-learn baseline"],
            "implemented_features": ["/predict endpoint", "React dashboard"],
            "completion_status": "completed",
            "verified_metrics_notes": "Measured locally on held-out split; not benchmarked in CI.",
        },
    )
    assert put_resp.status_code == 200, put_resp.text
    assert put_resp.json()["user_role"] == "Full-Stack & ML Engineer"

    # Commit changes to remote, pull shallow update, and verify snapshot v2 + diff_from_previous!
    (remote_dir / "README.md").write_text(
        (remote_dir / "README.md").read_text(encoding="utf-8")
        + "\n- Deployed using Kubernetes Helm charts in production.\n",
        encoding="utf-8",
    )
    (remote_dir / "app" / "workers.py").write_text("import httpx\n\ndef ping():\n    return httpx.__name__\n", encoding="utf-8")
    (remote_dir / "requirements.txt").write_text(
        (remote_dir / "requirements.txt").read_text(encoding="utf-8") + "httpx>=0.27\n",
        encoding="utf-8",
    )
    _git_commit_all(remote_dir, "Add httpx worker and Kubernetes claim")

    clone_or_update_repository(
        app.state.db,
        app.state.vault,
        repo_id,
        allow_local_fixture_source=True,
    )
    resp2 = client.post(f"/api/v1/github/repositories/{repo_id}/analyze")
    assert resp2.status_code == 200, resp2.text
    rep2 = resp2.json()
    snap2 = rep2["snapshot"]
    assert snap2["snapshot_version"] == 2
    assert len(rep2["history"]) == 2
    diff = snap2["diff_from_previous"]
    assert "app/workers.py" in diff["added_files"]
    assert "README.md" in diff["modified_files"]
    assert "httpx" in diff["added_dependencies"]
    assert diff["readme_changed"] is True

    # Kubernetes standalone claim triggers `no_evidence_found`
    k8s_claims = [c for c in rep2["readme_claims"] if c["verification_status"] == "no_evidence_found"]
    assert any("Kubernetes" in c["claim_text"] for c in k8s_claims)

    # Historical snapshot query works cleanly
    old_resp = client.get(
        f"/api/v1/github/repositories/{repo_id}/analysis", params={"snapshot_id": snap["id"]}
    )
    assert old_resp.status_code == 200
    assert old_resp.json()["snapshot"]["snapshot_version"] == 1


def test_p5_03_analyzer_ignores_escaping_symlinks_and_syntax_errors(tmp_path: Path) -> None:
    outside = tmp_path / "outside_secret.py"
    outside.write_text("SECRET_KEY = 'do_not_read'\n", encoding="utf-8")

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "broken.py").write_text("def incomplete(:\n    pass\n", encoding="utf-8")
    (repo / "ok.py").write_text("import json\n", encoding="utf-8")
    escape_link = repo / "escape.py"
    try:
        escape_link.symlink_to(outside)
    except OSError:
        # Windows without Developer Mode may forbid symlinks for non-admins; skip symlink assertion cleanly in that host config.
        pass

    res = analyze_repository_tree(repo)
    assert res.total_files >= 2
    assert "escape.py" not in res.file_hashes
