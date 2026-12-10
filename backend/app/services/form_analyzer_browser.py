"""Playwright Browser Availability Probe & Hardened Strictly Read-Only Inspector for P11.01.

Enforces:
- Zero auto-install of Playwright browser binaries. Reuses local Chrome/Edge or cached Chromium in E:\\JobOS_Cache\\playwright.
- Strictly HTTPS + public DNS/IP SSRF blocking for requested targets, redirects, subframes, and browser requests
  (with isolated loopback fixture allowance ONLY when explicitly passed in test harness).
- Ephemeral incognito browser contexts (zero persistent profile, zero cookies persisted, downloads disabled).
- Zero typing, zero option selection, zero uploads, zero Next/Submit clicks.
- Never stores raw HTML, network logs, CSRF tokens, or field values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import time
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

from app.core.config import Settings
from app.services.form_dom_extractor import (
    ATSPlatformChoice,
    ConfidenceChoice,
    READONLY_FRAME_INSPECT_JS,
    detect_ats_platform,
    normalize_extracted_controls,
    redact_url_tokens,
)
from app.services.job_parser import DnsResolver, validate_public_url

KNOWN_CHROME_PATHS: tuple[str, ...] = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
)
KNOWN_EDGE_PATHS: tuple[str, ...] = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)


@dataclass
class BrowserAvailabilityInfo:
    playwright_installed: bool
    playwright_version: str | None
    playwright_browsers_path: str | None
    cached_chromium_available: bool
    chrome_path: str | None
    edge_path: str | None
    preferred_engine: str | None
    executable_path: str | None
    is_ready: bool
    missing_prerequisite: str | None
    manual_setup_hint: str | None


@dataclass
class BrowserInspectionResult:
    status: str  # succeeded | partial | unsupported | login_required | blocked_ssrf | blocked_captcha | browser_unavailable | failed
    requested_origin: str
    requested_url_redacted: str
    resolved_origin: str | None = None
    resolved_url_redacted: str | None = None
    detected_platform: ATSPlatformChoice = "unknown"
    platform_confidence: ConfidenceChoice = "none"
    is_supported: bool = False
    requires_manual_inspection: bool = True
    detection_evidence: list[str] = field(default_factory=list)
    browser_engine: str | None = None
    playwright_version: str | None = None
    blocked_reason: str | None = None
    warnings: list[str] = field(default_factory=list)
    fields: list[dict[str, Any]] = field(default_factory=list)
    summary_meta: dict[str, Any] = field(default_factory=dict)
    duration_ms: int = 0


def probe_browser_availability(settings: Settings) -> BrowserAvailabilityInfo:
    """Detect Playwright Python library, E:\\ cache Chromium, Chrome, and Edge WITHOUT downloading anything."""
    pw_installed = False
    pw_ver: str | None = None
    try:
        import playwright  # noqa: F401
        from importlib.metadata import version

        pw_installed = True
        try:
            pw_ver = version("playwright")
        except Exception:
            pw_ver = getattr(playwright, "__version__", "installed")
    except Exception:
        pw_installed = False

    browsers_dir = settings.playwright_browsers_path or Path(r"E:\JobOS_Cache\playwright")
    cached_chromium = False
    if browsers_dir.is_dir():
        for entry in browsers_dir.iterdir():
            if entry.is_dir() and "chromium" in entry.name.lower():
                if (entry / "chrome-win" / "chrome.exe").is_file() or (
                    entry / "chrome-win64" / "chrome.exe"
                ).is_file():
                    cached_chromium = True
                    break

    chrome_path = next((p for p in KNOWN_CHROME_PATHS if os.path.isfile(p)), None)
    edge_path = next((p for p in KNOWN_EDGE_PATHS if os.path.isfile(p)), None)

    pref_engine: str | None = None
    exe_path: str | None = None
    if pw_installed:
        if cached_chromium:
            pref_engine = "chromium_cached"
            exe_path = None
        elif chrome_path:
            pref_engine = "chrome"
            exe_path = chrome_path
        elif edge_path:
            pref_engine = "msedge"
            exe_path = edge_path

    is_ready = bool(pw_installed and (cached_chromium or chrome_path or edge_path))
    missing: str | None = None
    hint: str | None = None
    if not pw_installed:
        missing = "Python package 'playwright' is not installed in backend environment."
        hint = "cd D:\\JobOS\\backend && uv add --active playwright"
    elif not (cached_chromium or chrome_path or edge_path):
        missing = "No compatible Chromium, Chrome, or Edge browser binary found."
        hint = (
            f'Set $env:PLAYWRIGHT_BROWSERS_PATH="{browsers_dir}" and run: '
            "uv run playwright install chromium"
        )

    return BrowserAvailabilityInfo(
        playwright_installed=pw_installed,
        playwright_version=pw_ver,
        playwright_browsers_path=str(browsers_dir),
        cached_chromium_available=cached_chromium,
        chrome_path=chrome_path,
        edge_path=edge_path,
        preferred_engine=pref_engine,
        executable_path=exe_path,
        is_ready=is_ready,
        missing_prerequisite=missing,
        manual_setup_hint=hint,
    )


def validate_form_target_url(
    url: str,
    *,
    dns_resolver: DnsResolver | None = None,
    allowed_loopback_origin: str | None = None,
) -> tuple[bool, str | None]:
    """Validate strictly HTTPS + public IP/host before browser launch or redirect traversal."""
    raw = (url or "").strip()
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if allowed_loopback_origin and raw.startswith(allowed_loopback_origin + "/"):
        # Explicit internal pytest HTML fixture server harness ONLY
        return True, None
    if allowed_loopback_origin and raw == allowed_loopback_origin:
        return True, None
    if scheme != "https":
        if scheme in ("file", "data", "javascript", "ftp"):
            return False, f"Disallowed unsafe URL scheme '{scheme}://'."
        return False, "Live ATS form analysis strictly requires https:// URLs."
    return validate_public_url(raw, dns_resolver=dns_resolver)


BrowserDriverFn = Callable[..., BrowserInspectionResult]


def run_readonly_playwright_inspection(
    target_url: str,
    *,
    settings: Settings,
    dns_resolver: DnsResolver | None = None,
    allowed_loopback_origin: str | None = None,
    timeout_ms: int = 20000,
) -> BrowserInspectionResult:
    """Launch an ephemeral read-only Playwright browser context to extract ATS form DOM structure."""
    t0 = time.perf_counter()
    req_origin, req_redacted = redact_url_tokens(target_url)

    # 1. Pre-launch strict SSRF & HTTPS guard
    ok, reason = validate_form_target_url(
        target_url,
        dns_resolver=dns_resolver,
        allowed_loopback_origin=allowed_loopback_origin,
    )
    if not ok:
        return BrowserInspectionResult(
            status="blocked_ssrf",
            requested_origin=req_origin,
            requested_url_redacted=req_redacted,
            blocked_reason=reason or "Target URL failed HTTPS/SSRF safety validation.",
            warnings=[reason or "Blocked unsafe or private network target URL."],
            duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
        )

    # 2. Check Playwright & local browser availability without installing binaries
    avail = probe_browser_availability(settings)
    if not avail.is_ready:
        return BrowserInspectionResult(
            status="browser_unavailable",
            requested_origin=req_origin,
            requested_url_redacted=req_redacted,
            playwright_version=avail.playwright_version,
            blocked_reason=avail.missing_prerequisite,
            warnings=[
                avail.missing_prerequisite or "Playwright browser support is not available.",
                *(
                    [f"Manual setup command: {avail.manual_setup_hint}"]
                    if avail.manual_setup_hint
                    else []
                ),
            ],
            duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
        )

    from playwright.sync_api import sync_playwright

    blocked_redirect_reason: list[str] = []
    verified_final_urls: list[str] = []
    frame_snapshots: list[dict[str, Any]] = []
    final_url = target_url

    old_pbp = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    try:
        if avail.playwright_browsers_path:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = avail.playwright_browsers_path

        with sync_playwright() as pw:
            launch_kwargs: dict[str, Any] = {
                "headless": True,
                "args": [
                    "--disable-extensions",
                    "--disable-sync",
                    "--no-first-run",
                    "--disable-background-networking",
                ],
            }
            if avail.executable_path:
                launch_kwargs["executable_path"] = avail.executable_path

            browser = pw.chromium.launch(**launch_kwargs)
            try:
                # Strictly isolated incognito context (no cookies, no profile reuse, no downloads)
                context = browser.new_context(
                    viewport={"width": 1280, "height": 900},
                    accept_downloads=False,
                    ignore_https_errors=False,
                )

                def _route_guard(route: Any, request: Any) -> None:
                    r_url = str(request.url)
                    method = str(request.method).upper()
                    res_type = str(request.resource_type)
                    # Strictly block any non-GET mutation methods from page scripts
                    if method not in ("GET", "HEAD", "OPTIONS"):
                        route.abort("blockedbyclient")
                        return
                    # Enforce HTTPS + public IP SSRF check on every navigation/redirect/frame
                    if res_type in ("document", "iframe", "frame", "xhr", "fetch"):
                        r_ok, r_reason = validate_form_target_url(
                            r_url,
                            dns_resolver=dns_resolver,
                            allowed_loopback_origin=allowed_loopback_origin,
                        )
                        if not r_ok:
                            if res_type == "document":
                                blocked_redirect_reason.append(
                                    r_reason or "Blocked unsafe redirect or target origin."
                                )
                            route.abort("blockedbyclient")
                            return
                        if res_type in ("document", "iframe", "frame"):
                            try:
                                cur_url = r_url
                                resp = route.fetch(max_redirects=0)
                                hops = 0
                                while 300 <= resp.status < 400:
                                    if hops >= 5:
                                        if res_type == "document":
                                            blocked_redirect_reason.append(
                                                "Blocked excessive redirect chain (>5 hops)."
                                            )
                                        route.abort("blockedbyclient")
                                        return
                                    loc = resp.headers.get("location")
                                    if not loc:
                                        break
                                    next_url = urljoin(cur_url, loc)
                                    n_ok, n_reason = validate_form_target_url(
                                        next_url,
                                        dns_resolver=dns_resolver,
                                        allowed_loopback_origin=allowed_loopback_origin,
                                    )
                                    if not n_ok:
                                        if res_type == "document":
                                            blocked_redirect_reason.append(
                                                n_reason or "Blocked unsafe redirect target."
                                            )
                                        route.abort("blockedbyclient")
                                        return
                                    cur_url = next_url
                                    hops += 1
                                    resp = context.request.get(cur_url, max_redirects=0)
                                if res_type == "document":
                                    verified_final_urls.append(cur_url)
                                route.fulfill(response=resp)
                                return
                            except Exception:
                                if blocked_redirect_reason:
                                    route.abort("blockedbyclient")
                                    return
                    route.continue_()

                context.route("**/*", _route_guard)
                page = context.new_page()
                page.set_default_timeout(timeout_ms)

                try:
                    page.goto(target_url, wait_until="domcontentloaded", timeout=timeout_ms)
                    # Allow light client-side hydration settle without interacting
                    try:
                        page.wait_for_load_state("networkidle", timeout=3500)
                    except Exception:
                        pass
                except Exception as nav_exc:
                    if blocked_redirect_reason:
                        return BrowserInspectionResult(
                            status="blocked_ssrf",
                            requested_origin=req_origin,
                            requested_url_redacted=req_redacted,
                            browser_engine=avail.preferred_engine,
                            playwright_version=avail.playwright_version,
                            blocked_reason=blocked_redirect_reason[0],
                            warnings=blocked_redirect_reason,
                            duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                        )
                    return BrowserInspectionResult(
                        status="failed",
                        requested_origin=req_origin,
                        requested_url_redacted=req_redacted,
                        browser_engine=avail.preferred_engine,
                        playwright_version=avail.playwright_version,
                        blocked_reason=f"Navigation failed cleanly: {type(nav_exc).__name__}",
                        warnings=[f"Could not load target page safely: {str(nav_exc)[:240]}"],
                        duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                    )

                final_url = verified_final_urls[-1] if verified_final_urls else str(page.url or target_url)
                res_ok, res_reason = validate_form_target_url(
                    final_url,
                    dns_resolver=dns_resolver,
                    allowed_loopback_origin=allowed_loopback_origin,
                )
                if not res_ok or blocked_redirect_reason:
                    reason_msg = blocked_redirect_reason[0] if blocked_redirect_reason else (res_reason or "Unsafe redirect blocked.")
                    return BrowserInspectionResult(
                        status="blocked_ssrf",
                        requested_origin=req_origin,
                        requested_url_redacted=req_redacted,
                        browser_engine=avail.preferred_engine,
                        playwright_version=avail.playwright_version,
                        blocked_reason=reason_msg,
                        warnings=[reason_msg],
                        duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                    )

                # Safe scroll only to help lazy sections render visibly without clicking/typing
                try:
                    page.evaluate("() => window.scrollTo(0, document.body.scrollHeight / 2)")
                except Exception:
                    pass

                # Inspect main frame + embedded frames (strictly read-only DOM attribute reads)
                for idx, frame in enumerate(page.frames):
                    f_url = str(frame.url or "")
                    if not f_url or f_url == "about:blank":
                        continue
                    f_origin, _ = redact_url_tokens(f_url)
                    f_host = urlparse(f_url).hostname or ""
                    # Skip unrelated third-party CAPTCHA/tracker frames from field extraction
                    if any(b in f_host.lower() for b in ("recaptcha", "hcaptcha", "doubleclick", "googletagmanager")):
                        continue
                    try:
                        snap = frame.evaluate(READONLY_FRAME_INSPECT_JS)
                        if isinstance(snap, dict):
                            snap["is_iframe"] = idx > 0
                            snap["frame_host"] = f_host
                            snap["frame_origin"] = f_origin
                            frame_snapshots.append(snap)
                    except Exception:
                        # Cross-origin restricted frame that blocked script access: note cleanly
                        if idx > 0:
                            frame_snapshots.append(
                                {
                                    "is_iframe": True,
                                    "frame_host": f_host,
                                    "signatures": {},
                                    "controls": [],
                                    "warnings": [f"Embedded iframe from {f_host} restricted cross-origin DOM inspection."],
                                }
                            )

                context.clear_cookies()
                context.close()
            finally:
                browser.close()
    finally:
        if old_pbp is None:
            os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
        else:
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = old_pbp

    res_origin, res_redacted = redact_url_tokens(final_url)
    platform, confidence, is_supported, req_manual, det_evidence = detect_ats_platform(
        final_url, frame_snapshots
    )
    fields, meta = normalize_extracted_controls(frame_snapshots)

    all_warnings = list(meta.get("warnings") or [])
    for fs in frame_snapshots:
        for fw in fs.get("warnings") or []:
            all_warnings.append(str(fw))

    # Determine final analysis status strictly & honestly!
    if meta.get("has_login_wall") and (not is_supported or len(fields) <= 2):
        status = "login_required"
        blocked_reason = "Target page requires authentication/sign-in; read-only analyzer never handles credentials."
        fields = []
    elif meta.get("has_captcha") and len(fields) == 0:
        status = "blocked_captcha"
        blocked_reason = "CAPTCHA or bot verification gate blocked form visibility; never bypassed."
    elif not is_supported and len(fields) == 0:
        status = "unsupported"
        blocked_reason = "No supported Greenhouse, Lever, or Ashby form controls found on page."
    elif meta.get("has_uninspected_steps") or req_manual or not is_supported:
        status = "partial"
        blocked_reason = None
    else:
        status = "succeeded"
        blocked_reason = None

    return BrowserInspectionResult(
        status=status,
        requested_origin=req_origin,
        requested_url_redacted=req_redacted,
        resolved_origin=res_origin,
        resolved_url_redacted=res_redacted,
        detected_platform=platform,
        platform_confidence=confidence,
        is_supported=is_supported,
        requires_manual_inspection=req_manual,
        detection_evidence=det_evidence,
        browser_engine=avail.preferred_engine,
        playwright_version=avail.playwright_version,
        blocked_reason=blocked_reason,
        warnings=list(dict.fromkeys(all_warnings)),
        fields=fields,
        summary_meta=meta,
        duration_ms=max(1, int((time.perf_counter() - t0) * 1000)),
    )
