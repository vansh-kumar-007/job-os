"""GitHub repository inventory, selection, shallow clone manager & audit history service."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
from typing import Any

import httpx

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.github import (
    GitHubAccountResponse,
    GitHubBulkSelectRequest,
    GitHubCloneRecordResponse,
    GitHubDiscoverRequest,
    GitHubDiscoveryResultResponse,
    GitHubRepositoryResponse,
    GitHubRepositoryUpdateRequest,
    GitHubScanRunResponse,
    RepoCategory,
)
from app.services.github.client import (
    GitHubAPIError,
    SleepFn,
    fetch_github_profile_and_repos,
    fetch_repository_enrichment,
    validate_github_clone_url,
    validate_github_username,
)
from app.services.vault import WorkspaceVaultManager, sanitize_filename

MIN_REQUIRED_DISK_FREE_BYTES = 250 * 1024 * 1024  # 250 MiB safety floor before cloning


def suggest_repo_category(
    *,
    description: str | None,
    primary_language: str | None,
    topics: list[str],
    languages: dict[str, int] | None = None,
) -> RepoCategory:
    """Suggest initial mutable project category from topics, languages, and description."""
    blob = " ".join(
        [
            (description or "").lower(),
            " ".join(t.lower() for t in topics),
            (primary_language or "").lower(),
            " ".join(k.lower() for k in (languages or {}).keys()),
        ]
    )
    if any(k in blob for k in ("llm", "langchain", "rag", "ollama", "gemini", "openai", "agent")):
        return "llm_applied_ai"
    if any(k in blob for k in ("machine learning", "deep learning", "pytorch", "tensorflow", "scikit-learn", "ml")):
        return "ai_ml"
    if any(k in blob for k in ("data science", "pandas", "jupyter", "analytics", "visualization")):
        return "data_science"
    if any(k in blob for k in ("fastapi", "django", "flask", "express", "spring", "backend", "api", "sqlite", "postgres")):
        if any(f in blob for f in ("react", "vue", "svelte", "next.js", "nextjs", "frontend")):
            return "full_stack"
        return "backend"
    if any(k in blob for k in ("react", "vue", "angular", "frontend", "css", "tailwind")):
        return "frontend"
    if any(k in blob for k in ("automation", "selenium", "playwright", "scraper", "bot", "workflow")):
        return "automation"
    if any(k in blob for k in ("cli", "sdk", "linter", "compiler", "tool", "devtools")):
        return "developer_tools"
    return "other"


def _repo_folder_name(owner: str, name: str) -> str:
    raw = f"{owner.strip()}__{name.strip()}"
    cleaned = "".join(ch if (ch.isalnum() or ch in {"_", "-", "."}) else "_" for ch in raw).strip("._")
    if not cleaned:
        raise BadRequestError("Invalid repository folder slug.")
    # Reuse sanitize_filename extension allowance by checking dummy suffix
    sanitize_filename(f"{cleaned}.txt", allowed_extensions=frozenset({".txt"}))
    return cleaned[:100]


def _empty_hooks_dir(vault: WorkspaceVaultManager) -> Path:
    hooks_dir = vault.ensure_dir(Path("System") / "EmptyHooks")
    return hooks_dir


def _safe_git_env() -> dict[str, str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_LFS_SKIP_SMUDGE"] = "1"
    env["GIT_ASKPASS"] = "echo"
    return env


def _measure_dir_bytes(path: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += (Path(root) / fn).stat().st_size
            except OSError:
                pass
    return total


def _rmtree_safe(target: Path) -> None:
    """Remove a directory cleanly on Windows even when .git/objects are read-only."""

    def _on_exc(func: Any, p: str, _exc: BaseException) -> None:
        os.chmod(p, stat.S_IWRITE)
        func(p)

    shutil.rmtree(target, onexc=_on_exc)


def _row_to_account(row: sqlite3.Row) -> GitHubAccountResponse:
    return GitHubAccountResponse(
        id=row["id"],
        username=row["username"],
        profile_url=row["profile_url"],
        avatar_url=row["avatar_url"],
        bio=row["bio"],
        public_repos_count=row["public_repos_count"],
        followers_count=row["followers_count"],
        following_count=row["following_count"],
        connection_status=row["connection_status"],
        auth_mode=row["auth_mode"],
        last_error=row["last_error"],
        last_rate_limit_limit=row["last_rate_limit_limit"],
        last_rate_limit_remaining=row["last_rate_limit_remaining"],
        last_rate_limit_reset_at=row["last_rate_limit_reset_at"],
        last_scan_at=row["last_scan_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_to_clone(row: sqlite3.Row) -> GitHubCloneRecordResponse:
    return GitHubCloneRecordResponse(
        id=row["id"],
        repository_id=row["repository_id"],
        clone_rel_path=row["clone_rel_path"],
        clone_status=row["clone_status"],
        clone_depth=row["clone_depth"],
        shallow_branch=row["shallow_branch"],
        head_commit_sha=row["head_commit_sha"],
        head_commit_date=row["head_commit_date"],
        head_commit_message=row["head_commit_message"],
        is_dirty_tree=bool(row["is_dirty_tree"]),
        disk_size_bytes=int(row["disk_size_bytes"] or 0),
        last_error=row["last_error"],
        cloned_at=row["cloned_at"],
        last_updated_at=row["last_updated_at"],
    )


def _row_to_repo(
    row: sqlite3.Row, clone_row: sqlite3.Row | None = None
) -> GitHubRepositoryResponse:
    return GitHubRepositoryResponse(
        id=row["id"],
        account_id=row["account_id"],
        github_repo_id=row["github_repo_id"],
        owner=row["owner"],
        name=row["name"],
        full_name=row["full_name"],
        description=row["description"],
        html_url=row["html_url"],
        clone_url=row["clone_url"],
        default_branch=row["default_branch"],
        primary_language=row["primary_language"],
        languages=json.loads(row["languages_json"] or "{}"),
        topics=decode_json_list(row["topics_json"]),
        stars=row["stars"],
        forks=row["forks"],
        open_issues=row["open_issues"],
        size_kb=row["size_kb"],
        is_fork=bool(row["is_fork"]),
        is_archived=bool(row["is_archived"]),
        is_private=bool(row["is_private"]),
        license_spdx=row["license_spdx"],
        license_name=row["license_name"],
        repo_created_at=row["repo_created_at"],
        repo_updated_at=row["repo_updated_at"],
        pushed_at=row["pushed_at"],
        category=row["category"],
        category_manual_override=bool(row["category_manual_override"]),
        selected_for_clone=bool(row["selected_for_clone"]),
        excluded=bool(row["excluded"]),
        important=bool(row["important"]),
        recent_commits=json.loads(row["recent_commits_json"] or "[]"),
        last_discovered_at=row["last_discovered_at"],
        last_scanned_at=row["last_scanned_at"],
        last_analyzed_at=row["last_analyzed_at"],
        clone=_row_to_clone(clone_row) if clone_row is not None else None,
    )


def _row_to_run(row: sqlite3.Row) -> GitHubScanRunResponse:
    return GitHubScanRunResponse(
        id=row["id"],
        account_id=row["account_id"],
        repository_id=row["repository_id"],
        run_kind=row["run_kind"],
        status=row["status"],
        discovered_count=row["discovered_count"],
        cloned_count=row["cloned_count"],
        updated_count=row["updated_count"],
        failed_count=row["failed_count"],
        rate_limit_remaining=row["rate_limit_remaining"],
        rate_limit_reset_at=row["rate_limit_reset_at"],
        error_summary=row["error_summary"],
        details=json.loads(row["details_json"] or "{}"),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def get_account_status(
    db: DatabaseManager, *, settings: Settings | None = None
) -> GitHubAccountResponse:
    default_user = (settings.github_username if settings else "vansh-kumar-007").strip() or "vansh-kumar-007"
    token_ok = bool(settings and settings.github_token and settings.github_token.get_secret_value().strip())
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM github_accounts ORDER BY updated_at DESC, id DESC LIMIT 1;"
        ).fetchone()
    if row is None:
        return GitHubAccountResponse(
            username=default_user,
            profile_url=f"https://github.com/{default_user}",
            connection_status="disconnected",
            auth_mode="token_configured" if token_ok else "public",
        )
    acc = _row_to_account(row)
    acc.auth_mode = "token_configured" if token_ok else "public"
    return acc


def discover_github_repositories(
    db: DatabaseManager,
    payload: GitHubDiscoverRequest,
    *,
    settings: Settings | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> GitHubDiscoveryResultResponse:
    """Connect read-only to official GitHub REST API and update local repository inventory."""
    username = validate_github_username(
        payload.username or (settings.github_username if settings else "vansh-kumar-007")
    )
    use_token = bool(
        payload.use_token_if_configured
        and settings
        and settings.github_token
        and settings.github_token.get_secret_value().strip()
    )
    auth_mode = "token_configured" if use_token else "public"
    now = utc_now_iso()

    with db.transaction() as conn:
        existing_acc = conn.execute(
            "SELECT id FROM github_accounts WHERE lower(username) = lower(?);", (username,)
        ).fetchone()
        if existing_acc is not None:
            acc_id = int(existing_acc["id"])
        else:
            acur = conn.execute(
                """
                INSERT INTO github_accounts (
                    username, profile_url, connection_status, auth_mode, created_at, updated_at
                ) VALUES (?, ?, 'disconnected', ?, ?, ?);
                """,
                (username, f"https://github.com/{username}", auth_mode, now, now),
            )
            acc_id = int(acur.lastrowid)
        rcur = conn.execute(
            """
            INSERT INTO github_scan_runs (account_id, run_kind, status, started_at)
            VALUES (?, 'discover_account', 'running', ?);
            """,
            (acc_id, now),
        )
        run_id = int(rcur.lastrowid)

    try:
        profile_json, repos_raw, telemetry = fetch_github_profile_and_repos(
            username,
            settings=settings,
            use_token=use_token,
            max_pages=payload.max_pages,
            transport=transport,
            sleep_fn=sleep_fn,
        )
    except GitHubAPIError as exc:
        finished = utc_now_iso()
        conn_status = "rate_limited" if exc.code == "GITHUB_RATE_LIMITED" else "error"
        run_status = "rate_limited" if exc.code == "GITHUB_RATE_LIMITED" else "failed"
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE github_accounts
                SET connection_status = ?, auth_mode = ?, last_error = ?,
                    last_rate_limit_limit = COALESCE(?, last_rate_limit_limit),
                    last_rate_limit_remaining = COALESCE(?, last_rate_limit_remaining),
                    last_rate_limit_reset_at = COALESCE(?, last_rate_limit_reset_at),
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    conn_status,
                    auth_mode,
                    exc.message,
                    exc.telemetry.limit,
                    exc.telemetry.remaining,
                    exc.telemetry.reset_at_iso,
                    finished,
                    acc_id,
                ),
            )
            conn.execute(
                """
                UPDATE github_scan_runs
                SET status = ?, failed_count = 1, rate_limit_remaining = ?,
                    rate_limit_reset_at = ?, error_summary = ?, finished_at = ?
                WHERE id = ?;
                """,
                (
                    run_status,
                    exc.telemetry.remaining,
                    exc.telemetry.reset_at_iso,
                    exc.message,
                    finished,
                    run_id,
                ),
            )
        raise

    finished = utc_now_iso()
    discovered_count = 0
    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE github_accounts
            SET username = ?, profile_url = ?, avatar_url = ?, bio = ?,
                public_repos_count = ?, followers_count = ?, following_count = ?,
                connection_status = 'connected', auth_mode = ?, last_error = NULL,
                last_rate_limit_limit = ?, last_rate_limit_remaining = ?,
                last_rate_limit_reset_at = ?, last_scan_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                str(profile_json.get("login") or username),
                str(profile_json.get("html_url") or f"https://github.com/{username}"),
                profile_json.get("avatar_url"),
                profile_json.get("bio"),
                int(profile_json.get("public_repos") or len(repos_raw)),
                int(profile_json.get("followers") or 0),
                int(profile_json.get("following") or 0),
                auth_mode,
                telemetry.limit,
                telemetry.remaining,
                telemetry.reset_at_iso,
                finished,
                finished,
                acc_id,
            ),
        )

        for r in repos_raw:
            is_fork = bool(r.get("fork"))
            is_archived = bool(r.get("archived"))
            if is_fork and not payload.include_forks:
                continue
            if is_archived and not payload.include_archived:
                continue

            full_name = str(r.get("full_name") or "").strip()
            name = str(r.get("name") or "").strip()
            owner_obj = r.get("owner") if isinstance(r.get("owner"), dict) else {}
            owner = str(owner_obj.get("login") or username).strip()
            if not full_name or not name:
                continue

            html_url = str(r.get("html_url") or f"https://github.com/{full_name}").strip()
            clone_url = str(r.get("clone_url") or f"https://github.com/{full_name}.git").strip()
            topics = [str(t) for t in (r.get("topics") or []) if isinstance(t, str)]
            lic = r.get("license") if isinstance(r.get("license"), dict) else {}
            primary_lang = r.get("language")
            desc = r.get("description")
            suggested_cat = suggest_repo_category(
                description=desc, primary_language=primary_lang, topics=topics
            )

            existing_repo = conn.execute(
                "SELECT id, category, category_manual_override FROM github_repositories WHERE full_name = ?;",
                (full_name,),
            ).fetchone()
            discovered_count += 1

            if existing_repo is not None:
                chosen_cat = (
                    existing_repo["category"]
                    if bool(existing_repo["category_manual_override"])
                    else suggested_cat
                )
                conn.execute(
                    """
                    UPDATE github_repositories
                    SET github_repo_id = ?, owner = ?, name = ?, description = ?,
                        html_url = ?, clone_url = ?, default_branch = ?,
                        primary_language = ?, topics_json = ?,
                        stars = ?, forks = ?, open_issues = ?, size_kb = ?,
                        is_fork = ?, is_archived = ?, is_private = ?,
                        license_spdx = ?, license_name = ?,
                        repo_created_at = ?, repo_updated_at = ?, pushed_at = ?,
                        category = ?, last_discovered_at = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (
                        int(r.get("id") or 0),
                        owner,
                        name,
                        desc,
                        html_url,
                        clone_url,
                        str(r.get("default_branch") or "main"),
                        primary_lang,
                        json.dumps(topics),
                        int(r.get("stargazers_count") or 0),
                        int(r.get("forks_count") or 0),
                        int(r.get("open_issues_count") or 0),
                        int(r.get("size") or 0),
                        int(is_fork),
                        int(is_archived),
                        int(bool(r.get("private"))),
                        lic.get("spdx_id"),
                        lic.get("name"),
                        r.get("created_at"),
                        r.get("updated_at"),
                        r.get("pushed_at"),
                        chosen_cat,
                        finished,
                        finished,
                        existing_repo["id"],
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO github_repositories (
                        account_id, github_repo_id, owner, name, full_name, description,
                        html_url, clone_url, default_branch, primary_language,
                        languages_json, topics_json, stars, forks, open_issues, size_kb,
                        is_fork, is_archived, is_private, license_spdx, license_name,
                        repo_created_at, repo_updated_at, pushed_at, category,
                        category_manual_override, selected_for_clone, excluded, important,
                        last_discovered_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?, ?);
                    """,
                    (
                        acc_id,
                        int(r.get("id") or 0),
                        owner,
                        name,
                        full_name,
                        desc,
                        html_url,
                        clone_url,
                        str(r.get("default_branch") or "main"),
                        primary_lang,
                        json.dumps({primary_lang: int(r.get("size") or 1)}) if primary_lang else "{}",
                        json.dumps(topics),
                        int(r.get("stargazers_count") or 0),
                        int(r.get("forks_count") or 0),
                        int(r.get("open_issues_count") or 0),
                        int(r.get("size") or 0),
                        int(is_fork),
                        int(is_archived),
                        int(bool(r.get("private"))),
                        lic.get("spdx_id"),
                        lic.get("name"),
                        r.get("created_at"),
                        r.get("updated_at"),
                        r.get("pushed_at"),
                        suggested_cat,
                        finished,
                        finished,
                        finished,
                    ),
                )

        conn.execute(
            """
            UPDATE github_scan_runs
            SET status = 'completed', discovered_count = ?,
                rate_limit_remaining = ?, rate_limit_reset_at = ?,
                finished_at = ?
            WHERE id = ?;
            """,
            (
                discovered_count,
                telemetry.remaining,
                telemetry.reset_at_iso,
                finished,
                run_id,
            ),
        )
        acc_row = conn.execute("SELECT * FROM github_accounts WHERE id = ?;", (acc_id,)).fetchone()
        run_row = conn.execute("SELECT * FROM github_scan_runs WHERE id = ?;", (run_id,)).fetchone()
        assert acc_row is not None and run_row is not None

    repos = list_repositories(db)
    return GitHubDiscoveryResultResponse(
        account=_row_to_account(acc_row),
        run=_row_to_run(run_row),
        repositories=repos,
    )


def list_repositories(
    db: DatabaseManager,
    *,
    vault: WorkspaceVaultManager | None = None,
    include_forks: bool = True,
    include_archived: bool = True,
    include_excluded: bool = True,
    category: str | None = None,
    cloned_only: bool = False,
) -> list[GitHubRepositoryResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM github_repositories ORDER BY important DESC, pushed_at DESC, id DESC;"
        ).fetchall()
        clones = {
            int(c["repository_id"]): c
            for c in conn.execute("SELECT * FROM github_clone_records;").fetchall()
        }

    items: list[GitHubRepositoryResponse] = []
    for r in rows:
        if not include_forks and bool(r["is_fork"]):
            continue
        if not include_archived and bool(r["is_archived"]):
            continue
        if not include_excluded and bool(r["excluded"]):
            continue
        if category and r["category"] != category:
            continue
        cl = clones.get(int(r["id"]))
        if cloned_only and (cl is None or cl["clone_status"] not in {"cloned", "dirty"}):
            continue
        model = _row_to_repo(r, cl)
        if vault is not None and model.clone is not None and model.clone.clone_status in {"cloned", "dirty"}:
            target = vault.resolve_safe_path(model.clone.clone_rel_path)
            if not target.is_dir():
                model.clone.clone_status = "missing_on_disk"
        items.append(model)
    return items


def update_repository(
    db: DatabaseManager, repo_id: int, payload: GitHubRepositoryUpdateRequest
) -> GitHubRepositoryResponse:
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        new_cat = updates.get("category", row["category"])
        manual_flag = 1 if "category" in updates else int(row["category_manual_override"])
        conn.execute(
            """
            UPDATE github_repositories
            SET category = ?, category_manual_override = ?,
                selected_for_clone = ?, excluded = ?, important = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                new_cat,
                manual_flag,
                int(updates["selected_for_clone"])
                if "selected_for_clone" in updates
                else row["selected_for_clone"],
                int(updates["excluded"]) if "excluded" in updates else row["excluded"],
                int(updates["important"]) if "important" in updates else row["important"],
                now,
                repo_id,
            ),
        )
        updated = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        cl = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        assert updated is not None
        return _row_to_repo(updated, cl)


def bulk_select_repositories(
    db: DatabaseManager, payload: GitHubBulkSelectRequest
) -> list[GitHubRepositoryResponse]:
    now = utc_now_iso()
    with db.transaction() as conn:
        for rid in payload.repository_ids:
            row = conn.execute(
                "SELECT * FROM github_repositories WHERE id = ?;", (rid,)
            ).fetchone()
            if row is None:
                continue
            conn.execute(
                """
                UPDATE github_repositories
                SET selected_for_clone = ?, excluded = ?, important = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    int(payload.selected_for_clone)
                    if payload.selected_for_clone is not None
                    else row["selected_for_clone"],
                    int(payload.excluded) if payload.excluded is not None else row["excluded"],
                    int(payload.important) if payload.important is not None else row["important"],
                    now,
                    rid,
                ),
            )
    return list_repositories(db)


def refresh_repository_metadata(
    db: DatabaseManager,
    repo_id: int,
    *,
    settings: Settings | None = None,
    use_token: bool = False,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> GitHubRepositoryResponse:
    """Enrich languages, category, and recent commits from official GitHub REST API."""
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        owner, name = row["owner"], row["name"]

    langs, commits, _ = fetch_repository_enrichment(
        owner,
        name,
        settings=settings,
        use_token=use_token,
        transport=transport,
        sleep_fn=sleep_fn,
    )
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        assert row is not None
        cat = (
            row["category"]
            if bool(row["category_manual_override"])
            else suggest_repo_category(
                description=row["description"],
                primary_language=row["primary_language"],
                topics=decode_json_list(row["topics_json"]),
                languages=langs,
            )
        )
        conn.execute(
            """
            UPDATE github_repositories
            SET languages_json = ?, recent_commits_json = ?, category = ?,
                last_scanned_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                json.dumps(langs),
                json.dumps(commits),
                cat,
                now,
                now,
                repo_id,
            ),
        )
        updated = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        cl = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        assert updated is not None
        return _row_to_repo(updated, cl)


def _read_head_commit(target_dir: Path, hooks_dir: Path) -> tuple[str | None, str | None, str | None]:
    proc = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={hooks_dir}",
            "-C",
            str(target_dir),
            "log",
            "-1",
            "--format=%H|%cI|%s",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        shell=False,
        env=_safe_git_env(),
    )
    if proc.returncode == 0 and "|" in proc.stdout:
        parts = proc.stdout.strip().split("|", 2)
        return parts[0], parts[1], (parts[2][:200] if len(parts) > 2 else "")
    return None, None, None


def clone_or_update_repository(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    repo_id: int,
    *,
    max_repo_size_kb: int = 250_000,
    allow_local_fixture_source: bool = False,
) -> GitHubRepositoryResponse:
    """Safely create or update a depth=1 shallow clone inside Career_Vault/GitHub_Projects/."""
    with db.connection() as conn:
        repo = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        clone_row = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()

    if bool(repo["excluded"]):
        raise BadRequestError("Repository is marked excluded; un-exclude before cloning.")
    if int(repo["size_kb"]) > max_repo_size_kb:
        raise BadRequestError(
            f"Repository {repo['full_name']} ({repo['size_kb']} KB) exceeds safety limit ({max_repo_size_kb} KB)."
        )

    free_bytes = shutil.disk_usage(vault.root_dir).free
    needed_bytes = max(MIN_REQUIRED_DISK_FREE_BYTES, int(repo["size_kb"]) * 1024 * 3)
    if free_bytes < needed_bytes:
        raise BadRequestError(
            f"Insufficient free disk space to safely clone repository (free {free_bytes // (1024*1024)} MiB)."
        )

    clone_source = validate_github_clone_url(
        repo["clone_url"], allow_local_dir=allow_local_fixture_source
    )
    folder_slug = _repo_folder_name(repo["owner"], repo["name"])
    rel_path = (Path("Career_Vault") / "GitHub_Projects" / folder_slug).as_posix()
    target_dir = vault.resolve_safe_path(rel_path)
    vault.ensure_dir(Path("Career_Vault") / "GitHub_Projects")
    hooks_dir = _empty_hooks_dir(vault)
    env = _safe_git_env()
    branch = str(repo["default_branch"] or "main")
    now = utc_now_iso()

    # Ensure existing directory is checked BEFORE modifying
    if target_dir.is_dir() and (target_dir / ".git").exists():
        st_proc = subprocess.run(
            ["git", "-c", f"core.hooksPath={hooks_dir}", "-C", str(target_dir), "status", "--porcelain"],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            env=env,
        )
        if st_proc.stdout.strip():
            with db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO github_clone_records (
                        repository_id, clone_rel_path, clone_status, is_dirty_tree, last_error, created_at, updated_at
                    ) VALUES (?, ?, 'dirty', 1, 'Working tree has uncommitted changes; update aborted safely.', ?, ?)
                    ON CONFLICT(repository_id) DO UPDATE SET
                        clone_status = 'dirty', is_dirty_tree = 1,
                        last_error = excluded.last_error, updated_at = excluded.updated_at;
                    """,
                    (repo_id, rel_path, now, now),
                )
            raise ConflictError(
                f"Managed clone for {repo['full_name']} has local modifications; refusing to overwrite."
            )

        up_proc = subprocess.run(
            [
                "git",
                "-c",
                f"core.hooksPath={hooks_dir}",
                "-c",
                "core.symlinks=false",
                "-c",
                "submodule.recurse=false",
                "-C",
                str(target_dir),
                "fetch",
                "--depth",
                "1",
                "--no-tags",
                "origin",
                branch,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            shell=False,
            env=env,
        )
        if up_proc.returncode == 0:
            # Working tree was verified clean via git status --porcelain above;
            # depth=1 shallow fetches lack full ancestor graphs for --ff-only merges,
            # so resetting strictly to FETCH_HEAD keeps the mirror shallow cleanly.
            rst = subprocess.run(
                [
                    "git",
                    "-c",
                    f"core.hooksPath={hooks_dir}",
                    "-c",
                    "core.symlinks=false",
                    "-C",
                    str(target_dir),
                    "reset",
                    "--hard",
                    "FETCH_HEAD",
                ],
                capture_output=True,
                text=True,
                timeout=15,
                shell=False,
                env=env,
            )
            if rst.returncode != 0:
                raise BadRequestError(
                    f"Failed to advance clean shallow clone: {(rst.stderr or rst.stdout).strip()[:200]}"
                )
            head_sha, head_date, head_msg = _read_head_commit(target_dir, hooks_dir)
            size_bytes = _measure_dir_bytes(target_dir)
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE github_clone_records
                    SET clone_status = 'cloned', is_dirty_tree = 0, shallow_branch = ?,
                        head_commit_sha = ?, head_commit_date = ?, head_commit_message = ?,
                        disk_size_bytes = ?, last_error = NULL, last_updated_at = ?, updated_at = ?
                    WHERE repository_id = ?;
                    """,
                    (branch, head_sha, head_date, head_msg, size_bytes, now, now, repo_id),
                )
                conn.execute(
                    "UPDATE github_repositories SET last_scanned_at = ?, updated_at = ? WHERE id = ?;",
                    (now, now, repo_id),
                )
                conn.execute(
                    """
                    INSERT INTO github_scan_runs (account_id, repository_id, run_kind, status, updated_count, started_at, finished_at)
                    VALUES (?, ?, 'update_clone', 'completed', 1, ?, ?);
                    """,
                    (repo["account_id"], repo_id, now, now),
                )
        else:
            err = (up_proc.stderr or up_proc.stdout or "git fetch failed").strip()[:400]
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE github_clone_records
                    SET clone_status = 'error', last_error = ?, updated_at = ?
                    WHERE repository_id = ?;
                    """,
                    (err, now, repo_id),
                )
            raise BadRequestError(f"Failed to update shallow clone: {err}")
    else:
        if target_dir.exists():
            _rmtree_safe(target_dir)
        cl_proc = subprocess.run(
            [
                "git",
                "-c",
                f"core.hooksPath={hooks_dir}",
                "-c",
                "core.symlinks=false",
                "-c",
                "submodule.recurse=false",
                "-c",
                "filter.lfs.smudge=",
                "-c",
                "filter.lfs.required=false",
                "clone",
                "--depth",
                "1",
                "--single-branch",
                "--no-tags",
                "--branch",
                branch,
                clone_source,
                str(target_dir),
            ],
            capture_output=True,
            text=True,
            timeout=90,
            shell=False,
            env=env,
        )
        if cl_proc.returncode != 0:
            if target_dir.exists():
                shutil.rmtree(target_dir, ignore_errors=True)
            err = (cl_proc.stderr or cl_proc.stdout or "git clone failed").strip()[:400]
            with db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO github_clone_records (
                        repository_id, clone_rel_path, clone_status, last_error, created_at, updated_at
                    ) VALUES (?, ?, 'error', ?, ?, ?)
                    ON CONFLICT(repository_id) DO UPDATE SET
                        clone_status = 'error', last_error = excluded.last_error, updated_at = excluded.updated_at;
                    """,
                    (repo_id, rel_path, err, now, now),
                )
                conn.execute(
                    """
                    INSERT INTO github_scan_runs (account_id, repository_id, run_kind, status, failed_count, error_summary, started_at, finished_at)
                    VALUES (?, ?, 'clone_repo', 'failed', 1, ?, ?, ?);
                    """,
                    (repo["account_id"], repo_id, err, now, now),
                )
            raise BadRequestError(f"Shallow git clone failed for {repo['full_name']}: {err}")

        head_sha, head_date, head_msg = _read_head_commit(target_dir, hooks_dir)
        size_bytes = _measure_dir_bytes(target_dir)
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO github_clone_records (
                    repository_id, clone_rel_path, clone_status, clone_depth, shallow_branch,
                    head_commit_sha, head_commit_date, head_commit_message, is_dirty_tree,
                    disk_size_bytes, last_error, cloned_at, last_updated_at, created_at, updated_at
                ) VALUES (?, ?, 'cloned', 1, ?, ?, ?, ?, 0, ?, NULL, ?, ?, ?, ?)
                ON CONFLICT(repository_id) DO UPDATE SET
                    clone_status = 'cloned', clone_depth = 1, shallow_branch = excluded.shallow_branch,
                    head_commit_sha = excluded.head_commit_sha, head_commit_date = excluded.head_commit_date,
                    head_commit_message = excluded.head_commit_message, is_dirty_tree = 0,
                    disk_size_bytes = excluded.disk_size_bytes, last_error = NULL,
                    last_updated_at = excluded.last_updated_at, updated_at = excluded.updated_at;
                """,
                (
                    repo_id,
                    rel_path,
                    branch,
                    head_sha,
                    head_date,
                    head_msg,
                    size_bytes,
                    now,
                    now,
                    now,
                    now,
                ),
            )
            conn.execute(
                "UPDATE github_repositories SET last_scanned_at = ?, updated_at = ? WHERE id = ?;",
                (now, now, repo_id),
            )
            conn.execute(
                """
                INSERT INTO github_scan_runs (account_id, repository_id, run_kind, status, cloned_count, started_at, finished_at)
                VALUES (?, ?, 'clone_repo', 'completed', 1, ?, ?);
                """,
                (repo["account_id"], repo_id, now, now),
            )

    with db.connection() as conn:
        updated_r = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        updated_c = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        assert updated_r is not None
        return _row_to_repo(updated_r, updated_c)


def remove_managed_clone(
    db: DatabaseManager, vault: WorkspaceVaultManager, repo_id: int
) -> GitHubRepositoryResponse:
    """Safely delete a managed repository clone directory inside Career_Vault/GitHub_Projects/."""
    with db.connection() as conn:
        repo = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        if repo is None:
            raise NotFoundError(f"GitHub repository {repo_id} was not found.")
        cl = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()

    if cl is not None:
        target = vault.resolve_safe_path(cl["clone_rel_path"])
        projects_root = vault.resolve_safe_path(Path("Career_Vault") / "GitHub_Projects")
        target.relative_to(projects_root)
        if target.exists():
            _rmtree_safe(target)

    now = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE github_clone_records
            SET clone_status = 'not_cloned', is_dirty_tree = 0, disk_size_bytes = 0,
                last_error = NULL, updated_at = ?
            WHERE repository_id = ?;
            """,
            (now, repo_id),
        )
        conn.execute(
            """
            INSERT INTO github_scan_runs (account_id, repository_id, run_kind, status, started_at, finished_at)
            VALUES (?, ?, 'remove_clone', 'completed', ?, ?);
            """,
            (repo["account_id"], repo_id, now, now),
        )
        r_after = conn.execute("SELECT * FROM github_repositories WHERE id = ?;", (repo_id,)).fetchone()
        c_after = conn.execute(
            "SELECT * FROM github_clone_records WHERE repository_id = ?;", (repo_id,)
        ).fetchone()
        assert r_after is not None
        return _row_to_repo(r_after, c_after)


def sync_selected_clones(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    *,
    max_repo_size_kb: int = 250_000,
    allow_local_fixture_source: bool = False,
) -> list[GitHubRepositoryResponse]:
    """Clone or update all selected, non-excluded repositories sequentially."""
    with db.connection() as conn:
        ids = [
            int(r["id"])
            for r in conn.execute(
                """
                SELECT id FROM github_repositories
                WHERE selected_for_clone = 1 AND excluded = 0
                ORDER BY important DESC, id ASC;
                """
            ).fetchall()
        ]
    results: list[GitHubRepositoryResponse] = []
    for rid in ids:
        try:
            results.append(
                clone_or_update_repository(
                    db,
                    vault,
                    rid,
                    max_repo_size_kb=max_repo_size_kb,
                    allow_local_fixture_source=allow_local_fixture_source,
                )
            )
        except Exception:  # noqa: BLE001
            # Individual clone errors are already recorded on github_clone_records
            continue
    return results


def list_scan_runs(db: DatabaseManager, *, limit: int = 50) -> list[GitHubScanRunResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM github_scan_runs ORDER BY started_at DESC, id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
        return [_row_to_run(r) for r in rows]
