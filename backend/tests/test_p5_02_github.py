"""Comprehensive tests for P5.02: GitHub REST Discovery, Rate Limits & Shallow Clone Manager."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import ConflictError
from app.main import create_app
from app.schemas.github import GitHubBulkSelectRequest, GitHubDiscoverRequest, GitHubRepositoryUpdateRequest
from app.services.github.client import GitHubAPIError, validate_github_clone_url
from app.services.github_service import (
    bulk_select_repositories,
    clone_or_update_repository,
    discover_github_repositories,
    get_account_status,
    list_repositories,
    list_scan_runs,
    refresh_repository_metadata,
    remove_managed_clone,
    update_repository,
)


def _make_app(tmp_path: Path, **overrides: Any):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test", **overrides)
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app), settings


def _init_fixture_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    git_env = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "t@example.com"}
    for cmd in (
        ["git", "init", "-b", "main"],
        ["git", "config", "user.name", "Test"],
        ["git", "config", "user.email", "t@example.com"],
    ):
        subprocess.run(cmd, cwd=repo_dir, check=True, capture_output=True)
    (repo_dir / "README.md").write_text("# Fixture Repo\nFastAPI backend.", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Initial commit"], cwd=repo_dir, check=True, capture_output=True, env=None)
    (repo_dir / "main.py").write_text("from fastapi import FastAPI\napp = FastAPI()\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "Second commit for depth check"], cwd=repo_dir, check=True, capture_output=True)


def test_github_discovery_pagination_rate_limits_and_token_masking(tmp_path: Path) -> None:
    app, client, settings = _make_app(tmp_path, github_token="ghp_secret_pat_never_expose_12345")

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        headers = {"x-ratelimit-limit": "60", "x-ratelimit-remaining": "58", "x-ratelimit-reset": "1893456000"}
        if url.endswith("/users/vansh-kumar-007"):
            return httpx.Response(
                200,
                headers=headers,
                json={
                    "login": "vansh-kumar-007",
                    "html_url": "https://github.com/vansh-kumar-007",
                    "avatar_url": "https://avatars.githubusercontent.com/u/1?v=4",
                    "bio": "CS Student & Backend/AI Builder",
                    "public_repos": 2,
                    "followers": 10,
                    "following": 5,
                },
            )
        if "/users/vansh-kumar-007/repos" in url and "page=1" in url:
            return httpx.Response(
                200,
                headers={**headers, "link": '<https://api.github.com/users/vansh-kumar-007/repos?page=2>; rel="next"'},
                json=[
                    {
                        "id": 101,
                        "name": "rag-assistant",
                        "full_name": "vansh-kumar-007/rag-assistant",
                        "owner": {"login": "vansh-kumar-007"},
                        "description": "Local FastAPI LLM RAG backend",
                        "html_url": "https://github.com/vansh-kumar-007/rag-assistant",
                        "clone_url": "https://github.com/vansh-kumar-007/rag-assistant.git",
                        "default_branch": "main",
                        "language": "Python",
                        "topics": ["llm", "fastapi", "rag"],
                        "stargazers_count": 12,
                        "forks_count": 2,
                        "open_issues_count": 0,
                        "size": 450,
                        "fork": False,
                        "archived": False,
                        "private": False,
                        "license": {"spdx_id": "MIT", "name": "MIT License"},
                        "created_at": "2026-01-01T00:00:00Z",
                        "updated_at": "2026-12-01T00:00:00Z",
                        "pushed_at": "2026-12-01T12:00:00Z",
                    }
                ],
            )
        if "/users/vansh-kumar-007/repos" in url and "page=2" in url:
            return httpx.Response(
                200,
                headers=headers,
                json=[
                    {
                        "id": 102,
                        "name": "forked-demo",
                        "full_name": "vansh-kumar-007/forked-demo",
                        "owner": {"login": "vansh-kumar-007"},
                        "description": "Forked repo",
                        "html_url": "https://github.com/vansh-kumar-007/forked-demo",
                        "clone_url": "https://github.com/vansh-kumar-007/forked-demo.git",
                        "default_branch": "main",
                        "language": "TypeScript",
                        "topics": [],
                        "size": 120,
                        "fork": True,
                        "archived": False,
                        "private": False,
                    }
                ],
            )
        if url.endswith("/repos/vansh-kumar-007/rag-assistant/languages"):
            return httpx.Response(200, headers=headers, json={"Python": 48000, "SQL": 4000})
        if "/repos/vansh-kumar-007/rag-assistant/commits" in url:
            return httpx.Response(
                200,
                headers=headers,
                json=[
                    {
                        "sha": "abcdef1234567890",
                        "commit": {"message": "feat: add retrieval scorer", "author": {"name": "Vansh", "date": "2026-12-01T12:00:00Z"}},
                        "author": {"login": "vansh-kumar-007"},
                    }
                ],
            )
        if url.endswith("/users/rate-limited-user"):
            return httpx.Response(
                403,
                headers={"x-ratelimit-limit": "60", "x-ratelimit-remaining": "0", "x-ratelimit-reset": "1893456999"},
                json={"message": "API rate limit exceeded"},
            )
        if url.endswith("/users/empty-user"):
            return httpx.Response(200, headers=headers, json={"login": "empty-user", "public_repos": 0})
        if "/users/empty-user/repos" in url:
            return httpx.Response(200, headers=headers, json=[])
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    with client:
        db = app.state.db
        res = discover_github_repositories(
            db,
            GitHubDiscoverRequest(username="vansh-kumar-007", include_forks=False, use_token_if_configured=True),
            settings=settings,
            transport=transport,
        )
        assert res.account.username == "vansh-kumar-007"
        assert res.account.connection_status == "connected"
        assert res.account.auth_mode == "token_configured"
        assert res.account.last_rate_limit_remaining == 58
        # Fork excluded cleanly on discovery!
        assert len(res.repositories) == 1
        repo = res.repositories[0]
        assert repo.category == "llm_applied_ai"
        assert repo.license_spdx == "MIT"

        # Enrichment languages & commits + manual category preservation across re-sync
        enriched = refresh_repository_metadata(db, repo.id, settings=settings, transport=transport)
        assert enriched.languages["Python"] == 48000
        assert enriched.recent_commits[0]["sha"] == "abcdef123456"

        updated = update_repository(
            db,
            repo.id,
            GitHubRepositoryUpdateRequest(category="backend", selected_for_clone=True, important=True),
        )
        assert updated.category == "backend"
        assert updated.category_manual_override is True

        # Empty repo user handled cleanly
        empty_res = discover_github_repositories(
            db, GitHubDiscoverRequest(username="empty-user"), settings=settings, transport=transport
        )
        assert empty_res.run.discovered_count == 0

        # HTTP 403 Rate limit handled gracefully & logged cleanly without token exposure
        with pytest.raises(GitHubAPIError) as rate_exc:
            discover_github_repositories(
                db, GitHubDiscoverRequest(username="rate-limited-user"), settings=settings, transport=transport
            )
        assert rate_exc.value.code == "GITHUB_RATE_LIMITED"
        assert rate_exc.value.status_code == 429

        acc_api = client.get("/api/v1/github/account").text
        assert "ghp_secret_pat_never_expose_12345" not in acc_api
        assert "ghp_secret_pat_never_expose_12345" not in client.get("/api/v1/settings").text


def test_shallow_clone_depth_dirty_guard_size_cap_and_removal(tmp_path: Path) -> None:
    app, client, settings = _make_app(tmp_path)
    fixture_src = tmp_path / "upstream_fixture_repo"
    _init_fixture_git_repo(fixture_src)

    # Unsafe URL validation checks
    for bad_url in (
        "http://github.com/a/b.git",
        "https://token123@github.com/a/b.git",
        "https://evil.example.com/a/b.git",
    ):
        with pytest.raises(GitHubAPIError):
            validate_github_clone_url(bad_url)

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        if str(request.url).endswith("/users/vansh-kumar-007"):
            return httpx.Response(200, json={"login": "vansh-kumar-007", "public_repos": 2})
        return httpx.Response(
            200,
            json=[
                {
                    "id": 201,
                    "name": "fixture-proj",
                    "full_name": "vansh-kumar-007/fixture-proj",
                    "owner": {"login": "vansh-kumar-007"},
                    "description": "Controlled fixture repo",
                    "html_url": "https://github.com/vansh-kumar-007/fixture-proj",
                    "clone_url": str(fixture_src),
                    "default_branch": "main",
                    "language": "Python",
                    "topics": ["fastapi"],
                    "size": 50,
                },
                {
                    "id": 202,
                    "name": "huge-monorepo",
                    "full_name": "vansh-kumar-007/huge-monorepo",
                    "owner": {"login": "vansh-kumar-007"},
                    "description": "Too big",
                    "html_url": "https://github.com/vansh-kumar-007/huge-monorepo",
                    "clone_url": "https://github.com/vansh-kumar-007/huge-monorepo.git",
                    "default_branch": "main",
                    "size": 900_000,
                },
            ],
        )

    with client:
        db = app.state.db
        vault = app.state.vault
        disc = discover_github_repositories(
            db, GitHubDiscoverRequest(username="vansh-kumar-007"), transport=httpx.MockTransport(_mock_handler)
        )
        small_repo = next(r for r in disc.repositories if r.name == "fixture-proj")
        big_repo = next(r for r in disc.repositories if r.name == "huge-monorepo")

        # 1. Oversized repo rejected safely before cloning
        with pytest.raises(Exception, match="exceeds safety limit"):
            clone_or_update_repository(db, vault, big_repo.id, max_repo_size_kb=250_000)

        # 2. Shallow clone created inside Career_Vault/GitHub_Projects with depth=1
        bulk_select_repositories(
            db, GitHubBulkSelectRequest(repository_ids=[small_repo.id], selected_for_clone=True)
        )
        cloned = clone_or_update_repository(
            db, vault, small_repo.id, allow_local_fixture_source=True
        )
        assert cloned.clone is not None
        assert cloned.clone.clone_status == "cloned"
        assert cloned.clone.clone_depth == 1
        clone_dir = vault.resolve_safe_path(cloned.clone.clone_rel_path)
        assert clone_dir.is_dir()
        is_shallow = subprocess.run(
            ["git", "-C", str(clone_dir), "rev-parse", "--is-shallow-repository"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert is_shallow.stdout.strip() == "true"
        rev_cnt = subprocess.run(
            ["git", "-C", str(clone_dir), "rev-list", "--count", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        assert rev_cnt.stdout.strip() == "1"

        # 3. Clean update succeeds & picks up new upstream commit
        (fixture_src / "extra.py").write_text("x = 1\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=fixture_src, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "Upstream update"], cwd=fixture_src, check=True, capture_output=True)
        updated = clone_or_update_repository(
            db, vault, small_repo.id, allow_local_fixture_source=True
        )
        assert updated.clone is not None
        assert (clone_dir / "extra.py").is_file()

        # 4. Dirty working tree blocks overwriting cleanly!
        (clone_dir / "untracked_local.txt").write_text("do not delete me", encoding="utf-8")
        with pytest.raises(ConflictError):
            clone_or_update_repository(db, vault, small_repo.id, allow_local_fixture_source=True)
        repos_now = list_repositories(db, vault=vault)
        assert next(r for r in repos_now if r.id == small_repo.id).clone.clone_status == "dirty"

        # 5. Remove managed clone cleans disk directory & logs audit run
        removed = remove_managed_clone(db, vault, small_repo.id)
        assert removed.clone is not None
        assert removed.clone.clone_status == "not_cloned"
        assert not clone_dir.exists()
        assert len(list_scan_runs(db)) >= 3
