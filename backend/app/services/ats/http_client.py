"""Hardened HTTPS JSON client for official public ATS job board APIs."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

USER_AGENT = "JobOS-LocalAssistant/1.0 (+local-personal-use)"
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_CONNECT_TIMEOUT_SECONDS = 5.0
MAX_ATS_JSON_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap per API page
MAX_ALLOWED_REDIRECTS = 2
MAX_RETRIES = 2
MAX_RETRY_AFTER_SECONDS = 3.0

PROVIDER_ALLOWED_HOSTS: dict[str, frozenset[str]] = {
    "greenhouse": frozenset({"boards-api.greenhouse.io"}),
    "lever": frozenset({"api.lever.co", "api.eu.lever.co"}),
    "ashby": frozenset({"api.ashbyhq.com"}),
    "remotive": frozenset({"remotive.com"}),
    "himalayas": frozenset({"himalayas.app"}),
    "jobicy": frozenset({"jobicy.com"}),
    "the_muse": frozenset({"www.themuse.com"}),
    "adzuna_in": frozenset({"api.adzuna.com"}),
}

SleepFn = Callable[[float], None]


@dataclass
class ATSFetchError(Exception):
    """Structured error raised when a public ATS endpoint fails or violates guardrails."""

    message: str
    status_kind: str = "http_error"  # invalid_board | rate_limited | access_denied | http_error | network_error | invalid_payload | disallowed_url
    status_code: int | None = None
    provider: str | None = None

    def __str__(self) -> str:
        return self.message


def _validate_provider_https_url(url: str, provider: str) -> None:
    allowed_hosts = PROVIDER_ALLOWED_HOSTS.get(provider)
    if not allowed_hosts:
        raise ATSFetchError(
            f"Unsupported ATS provider: {provider!r}",
            status_kind="disallowed_url",
            provider=provider,
        )
    parsed = urlparse(url)
    if parsed.scheme.lower() != "https":
        raise ATSFetchError(
            "ATS API requests must strictly use HTTPS.",
            status_kind="disallowed_url",
            provider=provider,
        )
    if parsed.username is not None or parsed.password is not None:
        raise ATSFetchError(
            "Credentials inside ATS URLs are not allowed.",
            status_kind="disallowed_url",
            provider=provider,
        )
    host = (parsed.hostname or "").lower()
    if host not in allowed_hosts:
        raise ATSFetchError(
            f"Host {host!r} is not on the allowlist for {provider}.",
            status_kind="disallowed_url",
            provider=provider,
        )


def _read_bounded_json_response(
    client: httpx.Client, url: str, provider: str, max_bytes: int
) -> tuple[httpx.Response, bytes]:
    with client.stream("GET", url, follow_redirects=False) as resp:
        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_bytes():
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise ATSFetchError(
                    f"{provider.title()} response exceeded {max_bytes // (1024 * 1024)} MiB size limit.",
                    status_kind="invalid_payload",
                    status_code=resp.status_code,
                    provider=provider,
                )
            chunks.append(chunk)
        return resp, b"".join(chunks)


def _parse_retry_after(raw_header: str | None, attempt: int) -> float:
    fallback = min(MAX_RETRY_AFTER_SECONDS, 0.5 * (2**attempt))
    if not raw_header:
        return fallback
    try:
        parsed = float(raw_header.strip())
    except ValueError:
        return fallback
    return max(0.1, min(MAX_RETRY_AFTER_SECONDS, parsed))


def fetch_provider_json(
    url: str,
    *,
    provider: str,
    board_identifier: str,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    max_bytes: int = MAX_ATS_JSON_BYTES,
    extra_headers: dict[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
    sleep_fn: SleepFn | None = None,
) -> tuple[Any, str]:
    """Perform a guarded HTTPS GET returning decoded JSON and final validated URL."""
    _validate_provider_https_url(url, provider)
    sleeper = sleep_fn or time.sleep
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)
    client_kwargs: dict[str, Any] = {
        "timeout": httpx.Timeout(timeout, connect=DEFAULT_CONNECT_TIMEOUT_SECONDS),
        "headers": headers,
        "trust_env": False,
    }
    if transport is not None:
        client_kwargs["transport"] = transport

    last_error: ATSFetchError | None = None
    with httpx.Client(**client_kwargs) as client:
        for attempt in range(MAX_RETRIES + 1):
            current_url = url
            redirected_error: ATSFetchError | None = None
            resp: httpx.Response | None = None
            body = b""

            try:
                for _ in range(MAX_ALLOWED_REDIRECTS + 1):
                    _validate_provider_https_url(current_url, provider)
                    resp, body = _read_bounded_json_response(client, current_url, provider, max_bytes)
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        location = resp.headers.get("location")
                        if not location:
                            redirected_error = ATSFetchError(
                                f"{provider.title()} redirect response lacked a Location header.",
                                status_kind="http_error",
                                status_code=resp.status_code,
                                provider=provider,
                            )
                            break
                        next_url = str(httpx.URL(current_url).join(location.strip()))
                        _validate_provider_https_url(next_url, provider)
                        current_url = next_url
                        continue
                    break
                else:
                    redirected_error = ATSFetchError(
                        f"{provider.title()} exceeded redirect limit ({MAX_ALLOWED_REDIRECTS}).",
                        status_kind="http_error",
                        provider=provider,
                    )
            except ATSFetchError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = ATSFetchError(
                    f"Network error contacting {provider.title()} ({type(exc).__name__}).",
                    status_kind="network_error",
                    provider=provider,
                )
                if attempt < MAX_RETRIES:
                    sleeper(min(MAX_RETRY_AFTER_SECONDS, 0.4 * (2**attempt)))
                    continue
                raise last_error from exc

            if redirected_error is not None:
                raise redirected_error
            assert resp is not None

            if resp.status_code == 200:
                try:
                    decoded = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ATSFetchError(
                        f"{provider.title()} returned malformed JSON.",
                        status_kind="invalid_payload",
                        status_code=200,
                        provider=provider,
                    ) from exc
                return decoded, current_url

            if resp.status_code == 404:
                raise ATSFetchError(
                    f"Public board '{board_identifier}' was not found on {provider.title()} (HTTP 404).",
                    status_kind="invalid_board",
                    status_code=404,
                    provider=provider,
                )
            if resp.status_code in {401, 403}:
                raise ATSFetchError(
                    f"Access denied by {provider.title()} for board '{board_identifier}' (HTTP {resp.status_code}).",
                    status_kind="access_denied",
                    status_code=resp.status_code,
                    provider=provider,
                )
            if resp.status_code == 429:
                last_error = ATSFetchError(
                    f"{provider.title()} rate limit reached (HTTP 429). Please retry later.",
                    status_kind="rate_limited",
                    status_code=429,
                    provider=provider,
                )
                if attempt < MAX_RETRIES:
                    sleeper(_parse_retry_after(resp.headers.get("retry-after"), attempt))
                    continue
                raise last_error
            if resp.status_code in {502, 503, 504}:
                last_error = ATSFetchError(
                    f"{provider.title()} service temporarily unavailable (HTTP {resp.status_code}).",
                    status_kind="http_error",
                    status_code=resp.status_code,
                    provider=provider,
                )
                if attempt < MAX_RETRIES:
                    sleeper(min(MAX_RETRY_AFTER_SECONDS, 0.4 * (2**attempt)))
                    continue
                raise last_error

            raise ATSFetchError(
                f"{provider.title()} returned HTTP {resp.status_code} for board '{board_identifier}'.",
                status_kind="http_error",
                status_code=resp.status_code,
                provider=provider,
            )

    raise last_error or ATSFetchError(
        f"Failed fetching {provider.title()} board '{board_identifier}'.",
        status_kind="http_error",
        provider=provider,
    )
