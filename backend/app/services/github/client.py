"""Read-only official GitHub REST API client with strict host pinning, rate-limit tracking & pagination."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.core.exceptions import JobOSError

logger = logging.getLogger("job_os.github")

GITHUB_API_ORIGIN = "https://api.github.com"
ALLOWED_GITHUB_API_HOSTS = frozenset({"api.github.com"})
ALLOWED_GITHUB_CLONE_HOSTS = frozenset({"github.com"})
_NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"', re.IGNORECASE)
_USERNAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")

SleepFn = Callable[[float], None]


@dataclass(frozen=True)
class RateLimitTelemetry:
    """Rate-limit metadata parsed from live GitHub REST API response headers."""

    limit: int | None = None
    remaining: int | None = None
    reset_at_iso: str | None = None


class GitHubAPIError(JobOSError):
    """Raised when official GitHub REST API fails, rate-limits, or rejects invalid input."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        code: str = "GITHUB_API_ERROR",
        telemetry: RateLimitTelemetry | None = None,
    ) -> None:
        details: dict[str, Any] = {}
        if telemetry:
            details = {
                "rate_limit_limit": telemetry.limit,
                "rate_limit_remaining": telemetry.remaining,
                "rate_limit_reset_at": telemetry.reset_at_iso,
            }
        super().__init__(message, code=code, status_code=status_code, details=details)
        self.telemetry = telemetry or RateLimitTelemetry()


def validate_github_username(username: str) -> str:
    cleaned = (username or "").strip()
    if not _USERNAME_RE.match(cleaned):
        raise GitHubAPIError(
            f"Invalid GitHub username format: {username!r}",
            status_code=400,
            code="INVALID_GITHUB_USERNAME",
        )
    return cleaned


def validate_github_clone_url(clone_url: str, *, allow_local_dir: bool = False) -> str:
    """Ensure clone target is strict public HTTPS github.com (or an explicit local test git repo)."""
    cleaned = (clone_url or "").strip()
    if not cleaned or "\x00" in cleaned:
        raise GitHubAPIError("Empty or unsafe clone URL.", status_code=400, code="UNSAFE_CLONE_URL")

    if allow_local_dir and ("file://" in cleaned.lower() or "://" not in cleaned):
        # Allowed strictly when unit/integration tests pass explicit local fixture git repo dir
        return cleaned if cleaned.lower().startswith("file://") else Path(cleaned).resolve().as_uri()

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() != "https" or parsed.username or parsed.password:
        raise GitHubAPIError(
            "Clone URL must use credential-free https://github.com/...",
            status_code=400,
            code="UNSAFE_CLONE_URL",
        )
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_GITHUB_CLONE_HOSTS:
        raise GitHubAPIError(
            f"Clone host '{host}' is not on the GitHub allowlist.",
            status_code=400,
            code="UNSAFE_CLONE_URL",
        )
    return cleaned


def parse_rate_limit_headers(headers: httpx.Headers) -> RateLimitTelemetry:
    def _int_hdr(name: str) -> int | None:
        raw = headers.get(name)
        if raw and raw.strip().isdigit():
            return int(raw.strip())
        return None

    limit = _int_hdr("x-ratelimit-limit")
    remaining = _int_hdr("x-ratelimit-remaining")
    reset_epoch = _int_hdr("x-ratelimit-reset")
    reset_iso = None
    if reset_epoch is not None and reset_epoch > 0:
        reset_iso = (
            datetime.fromtimestamp(reset_epoch, tz=timezone.utc)
            .isoformat()
            .replace("+00:00", "Z")
        )
    return RateLimitTelemetry(limit=limit, remaining=remaining, reset_at_iso=reset_iso)


def _extract_next_page_url(link_header: str | None) -> str | None:
    if not link_header:
        return None
    m = _NEXT_LINK_RE.search(link_header)
    if not m:
        return None
    nxt = m.group(1).strip()
    parsed = urlparse(nxt)
    if parsed.scheme.lower() == "https" and (parsed.hostname or "").lower() in ALLOWED_GITHUB_API_HOSTS:
        return nxt
    return None


def _build_headers(*, token: str | None = None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "JOB-OS-LocalVault/0.1 (ReadOnlyPortfolioSync)",
    }
    if token and token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


def github_get_json(
    url: str,
    *,
    settings: Settings | None = None,
    use_token: bool = False,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> tuple[Any, httpx.Headers, RateLimitTelemetry]:
    """Perform bounded, read-only GET against https://api.github.com never exposing tokens."""
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https" or (parsed.hostname or "").lower() not in ALLOWED_GITHUB_API_HOSTS:
        raise GitHubAPIError(
            f"Blocked non-GitHub API URL: {url}",
            status_code=400,
            code="UNSAFE_GITHUB_URL",
        )

    token: str | None = None
    if use_token and settings and settings.github_token:
        token = settings.github_token.get_secret_value().strip() or None

    headers = _build_headers(token=token)
    sleeper = sleep_fn or (lambda _s: None)
    last_telemetry = RateLimitTelemetry()

    for attempt in range(2):
        try:
            with httpx.Client(
                timeout=httpx.Timeout(12.0, connect=6.0),
                follow_redirects=False,
                transport=transport,
            ) as client:
                resp = client.get(url, headers=headers)
        except httpx.RequestError as exc:
            logger.warning(
                "GitHub REST request failed",
                extra={"url": url.split("?")[0], "error": exc.__class__.__name__},
            )
            if attempt == 0:
                sleeper(0.5)
                continue
            raise GitHubAPIError(
                f"Network error contacting GitHub API: {exc.__class__.__name__}",
                status_code=503,
                code="GITHUB_NETWORK_ERROR",
            ) from exc

        last_telemetry = parse_rate_limit_headers(resp.headers)
        if resp.status_code == 200:
            try:
                return resp.json(), resp.headers, last_telemetry
            except ValueError as exc:
                raise GitHubAPIError("GitHub API returned invalid JSON.", status_code=502) from exc

        if resp.status_code in {403, 429}:
            reset_msg = (
                f" Resets at {last_telemetry.reset_at_iso}."
                if last_telemetry.reset_at_iso
                else ""
            )
            is_rate = (
                resp.status_code == 429
                or last_telemetry.remaining == 0
                or "rate limit" in resp.text.lower()
            )
            if resp.status_code == 429 and attempt == 0 and (resp.headers.get("Retry-After") or "0") in {"0", "1"}:
                sleeper(1.0)
                continue
            raise GitHubAPIError(
                (
                    f"GitHub API rate limit reached (remaining: {last_telemetry.remaining}).{reset_msg}"
                    if is_rate
                    else f"GitHub API access forbidden (HTTP 403).{reset_msg}"
                ),
                status_code=429 if is_rate else 403,
                code="GITHUB_RATE_LIMITED" if is_rate else "GITHUB_FORBIDDEN",
                telemetry=last_telemetry,
            )

        if resp.status_code == 404:
            raise GitHubAPIError(
                "GitHub user or repository was not found (HTTP 404).",
                status_code=404,
                code="GITHUB_NOT_FOUND",
                telemetry=last_telemetry,
            )

        if resp.status_code >= 500 and attempt == 0:
            sleeper(0.5)
            continue

        raise GitHubAPIError(
            f"GitHub API responded with HTTP {resp.status_code}.",
            status_code=502,
            telemetry=last_telemetry,
        )

    raise GitHubAPIError("GitHub API request exhausted retries.", telemetry=last_telemetry)


def fetch_github_profile_and_repos(
    username: str,
    *,
    settings: Settings | None = None,
    use_token: bool = False,
    max_pages: int = 5,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], RateLimitTelemetry]:
    """Fetch public user profile + paginated repositories via official GitHub REST Link headers."""
    safe_user = validate_github_username(username)
    profile_data, _, latest_tel = github_get_json(
        f"{GITHUB_API_ORIGIN}/users/{safe_user}",
        settings=settings,
        use_token=use_token,
        transport=transport,
        sleep_fn=sleep_fn,
    )
    if not isinstance(profile_data, dict):
        raise GitHubAPIError("Unexpected GitHub user profile payload format.")

    repos: list[dict[str, Any]] = []
    next_url: str | None = (
        f"{GITHUB_API_ORIGIN}/users/{safe_user}/repos?type=owner&sort=pushed&direction=desc&per_page=100&page=1"
    )
    pages_fetched = 0
    while next_url and pages_fetched < max_pages:
        page_data, hdrs, latest_tel = github_get_json(
            next_url,
            settings=settings,
            use_token=use_token,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        pages_fetched += 1
        if not isinstance(page_data, list):
            raise GitHubAPIError("Unexpected GitHub repository list payload format.")
        for item in page_data:
            if isinstance(item, dict):
                repos.append(item)
        next_url = _extract_next_page_url(hdrs.get("link"))

    return profile_data, repos, latest_tel


def fetch_repository_enrichment(
    owner: str,
    repo_name: str,
    *,
    settings: Settings | None = None,
    use_token: bool = False,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> tuple[dict[str, int], list[dict[str, Any]], RateLimitTelemetry]:
    """Fetch repository languages map and up to 10 recent commits cleanly (read-only)."""
    safe_owner = validate_github_username(owner)
    safe_repo = repo_name.strip()
    langs_raw, _, tel = github_get_json(
        f"{GITHUB_API_ORIGIN}/repos/{safe_owner}/{safe_repo}/languages",
        settings=settings,
        use_token=use_token,
        transport=transport,
        sleep_fn=sleep_fn,
    )
    langs: dict[str, int] = (
        {str(k): int(v) for k, v in langs_raw.items() if isinstance(v, int)}
        if isinstance(langs_raw, dict)
        else {}
    )

    commits: list[dict[str, Any]] = []
    try:
        commits_raw, _, tel = github_get_json(
            f"{GITHUB_API_ORIGIN}/repos/{safe_owner}/{safe_repo}/commits?per_page=10",
            settings=settings,
            use_token=use_token,
            transport=transport,
            sleep_fn=sleep_fn,
        )
        if isinstance(commits_raw, list):
            for c in commits_raw[:10]:
                if not isinstance(c, dict):
                    continue
                commit_obj = c.get("commit") if isinstance(c.get("commit"), dict) else {}
                author_obj = commit_obj.get("author") if isinstance(commit_obj.get("author"), dict) else {}
                gh_author = c.get("author") if isinstance(c.get("author"), dict) else {}
                commits.append(
                    {
                        "sha": str(c.get("sha") or "")[:12],
                        "message": str(commit_obj.get("message") or "").splitlines()[0][:200],
                        "date": author_obj.get("date"),
                        "author_name": author_obj.get("name"),
                        "author_login": gh_author.get("login"),
                    }
                )
    except GitHubAPIError as exc:
        # Empty repo returns 409/404 from /commits cleanly; propagate only rate limit
        if exc.code == "GITHUB_RATE_LIMITED":
            raise

    return langs, commits, tel
