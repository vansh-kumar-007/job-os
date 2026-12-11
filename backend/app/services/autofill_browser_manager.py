"""Managed Isolated Playwright Autofill Browser Session Actor for P11.02 (& P11.03 Handoff).

Design & Safety Invariants:
- Runs each active Playwright session on its OWN dedicated worker thread (thread-safe sync_playwright).
- Uses strictly ephemeral incognito contexts (`accept_downloads=False`, zero saved profiles/cookies).
- Supports visible browser (`headless=False`) for live human inspection & manual takeover, OR
  headless mode when explicitly configured in isolated test environments.
- Strictly blocks ALL unintended `POST`/`PUT`/`PATCH`/`DELETE` network writes during autofill.
- Strictly validates targets, redirects (`max_redirects=0` hop checks), and frames via SSRF rules.
- Never guesses locators visually/by index, never fills hidden/password/OTP/CAPTCHA/legal/checkboxes,
  and NEVER clicks Next, Continue, Apply, or Submit.
"""

from __future__ import annotations

from concurrent.futures import Future
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import queue
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

from app.core.config import Settings
from app.services.form_analyzer_browser import probe_browser_availability, validate_form_target_url
from app.services.form_dom_extractor import (
    READONLY_FRAME_INSPECT_JS,
    detect_ats_platform,
    normalize_extracted_controls,
    redact_url_tokens,
)
from app.services.job_parser import DnsResolver

_PLATFORM_REJECTION_HINTS = (
    "automated request blocked",
    "bot detected",
    "access denied",
    "unusual traffic",
    "too many requests",
    "rate limit exceeded",
)

CONFIRMATION_INSPECT_JS = r"""
() => {
  const cleanText = (v) => (v || '').replace(/\s+/g, ' ').trim();
  const redactLine = (txt) =>
    cleanText(txt)
      .replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, '[EMAIL]')
      .replace(/(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}|\+\d{1,3}[\s.-]?\d{3,4}[\s.-]?\d{4,8}/g, '[PHONE]')
      .slice(0, 1000);

  const confSelectors = [
    '#application_confirmation',
    '[data-qa="confirmation"]',
    '.application-confirmation',
    '.confirmation-message',
    '[data-testid*="confirmation"]',
    '#ashby-app [class*="confirmation"]',
    '[role="status"].confirmation',
    '#confirmation',
  ];

  let confSelector = null;
  let confText = '';
  for (const sel of confSelectors) {
    const el = document.querySelector(sel);
    if (el && cleanText(el.textContent)) {
      confSelector = sel;
      confText = redactLine(el.innerText || el.textContent);
      break;
    }
  }

  const errSelectors = [
    '[role="alert"]',
    '.form-errors',
    '.error-message',
    '.validation-errors',
    '.application-error',
  ];
  let hasError = false;
  let errorText = '';
  for (const esel of errSelectors) {
    const el = document.querySelector(esel);
    if (el && cleanText(el.innerText || el.textContent)) {
      hasError = true;
      errorText = redactLine(el.innerText || el.textContent).slice(0, 300);
      break;
    }
  }

  const formActive = Boolean(
    document.querySelector('form#application_form button[type="submit"], form.application-form button[type="submit"], #ashby-app form button[type="submit"], form input[type="file"], form button[type="submit"]')
  );

  const bodyRedacted = redactLine(document.body?.innerText || '').slice(0, 2000);
  if (!hasError && /\b(error submitting|submission failed|could not submit|unable to submit)\b/i.test(bodyRedacted)) {
    hasError = true;
    errorText = bodyRedacted.slice(0, 300);
  }

  return {
    href: String(window.location.href || ''),
    form_still_active: formActive,
    confirmation_selector: confSelector,
    confirmation_text: confText || bodyRedacted,
    has_error_banner: hasError,
    error_text: errorText || null,
  };
}
"""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _css_escape_ident(raw: str) -> str:
    return re.sub(r"([^A-Za-z0-9_-])", r"\\\1", raw)


def _attr_escape(raw: str) -> str:
    return raw.replace("\\", "\\\\").replace('"', '\\"')


@dataclass
class AutofillFieldInstruction:
    session_field_id: int
    stable_field_key: str
    label: str
    canonical_field_type: str
    control_type: str
    platform_metadata: dict[str, Any] = field(default_factory=dict)
    is_embedded_frame: bool = False
    approved_value: str | None = None
    is_upload_field: bool = False
    upload_file_path: Path | None = None
    upload_expected_sha256: str | None = None


@dataclass
class FieldExecutionOutcome:
    session_field_id: int
    execution_status: str  # filled | uploaded | skipped | manual_required | blocked | failed
    message: str


@dataclass
class AutofillExecutionResult:
    status: str  # filled_pending_review | paused_for_human | blocked
    pause_reason_code: str | None = None
    pause_reason_detail: str | None = None
    resolved_origin: str | None = None
    resolved_url_redacted: str | None = None
    browser_engine: str | None = None
    playwright_version: str | None = None
    browser_live: bool = False
    last_step_label: str | None = None
    warnings: list[str] = field(default_factory=list)
    field_outcomes: list[FieldExecutionOutcome] = field(default_factory=list)


@dataclass
class PostSubmitInspectionResult:
    browser_live: bool
    browser_lost: bool = False
    final_origin: str | None = None
    final_url_redacted: str | None = None
    observed_post_count: int = 0
    observed_post_same_origin: bool = False
    observed_post_status: int | None = None
    form_still_active: bool = True
    confirmation_selector: str | None = None
    confirmation_text: str = ""
    has_error_banner: bool = False
    error_text: str | None = None
    capture_mode: str | None = None  # targeted_region | viewport_fallback
    redaction_status: str | None = None
    screenshot_sha256: str | None = None
    screenshot_size_bytes: int | None = None
    capture_warning: str | None = None


class _PlaywrightSessionActor:
    """Dedicated single-thread Playwright actor keeping one isolated browser context alive cleanly."""

    def __init__(
        self,
        *,
        session_id: int,
        settings: Settings,
        visible_browser: bool,
        target_url: str,
        expected_schema_sha256: str,
        dns_resolver: DnsResolver | None = None,
        allowed_loopback_origin: str | None = None,
    ) -> None:
        self.session_id = session_id
        self.settings = settings
        self.visible_browser = visible_browser
        self.target_url = target_url
        self.expected_schema_sha256 = expected_schema_sha256
        self.dns_resolver = dns_resolver
        self.allowed_loopback_origin = allowed_loopback_origin

        self._q: queue.Queue[tuple[Callable[[], Any], Future[Any]] | None] = queue.Queue()
        self._closed = False
        self._engine_name: str | None = None
        self._pw_version: str | None = None

        self.route_flags: dict[str, Any] = {
            "blocked_write": False,
            "blocked_ssrf": False,
            "reason": None,
            "allowed_submit_armed": False,
            "allowed_submit_origin": None,
            "allowed_submit_path": None,
            "observed_post_count": 0,
            "observed_post_status": None,
            "observed_post_same_origin": False,
            "observed_post_url_redacted": None,
        }

        self._thread = threading.Thread(
            target=self._worker_loop,
            name=f"jobos-pw-session-{session_id}",
            daemon=True,
        )
        self._thread.start()

    @property
    def is_alive(self) -> bool:
        return not self._closed and self._thread.is_alive()

    def call(self, fn: Callable[[Any], Any], timeout: float = 45.0) -> Any:
        if self._closed or not self._thread.is_alive():
            raise RuntimeError("Browser session worker is closed or unresponsive.")
        fut: Future[Any] = Future()
        self._q.put((fn, fut))
        return fut.result(timeout=timeout)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._q.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=5.0)

    def _worker_loop(self) -> None:
        avail = probe_browser_availability(self.settings)
        if not avail.is_ready:
            # Drain any pending tasks cleanly
            while True:
                item = self._q.get()
                if item is None:
                    break
                _, fut = item
                fut.set_exception(RuntimeError(avail.missing_prerequisite or "Browser unavailable."))
            return

        self._engine_name = avail.preferred_engine
        self._pw_version = avail.playwright_version
        from playwright.sync_api import sync_playwright

        old_pbp = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        try:
            if avail.playwright_browsers_path:
                os.environ["PLAYWRIGHT_BROWSERS_PATH"] = avail.playwright_browsers_path

            with sync_playwright() as pw:
                launch_kwargs: dict[str, Any] = {
                    "headless": not self.visible_browser,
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
                context = browser.new_context(
                    viewport={"width": 1280, "height": 900},
                    accept_downloads=False,
                    ignore_https_errors=False,
                )

                def _autofill_route_guard(route: Any, request: Any) -> None:
                    r_url = str(request.url)
                    method = str(request.method).upper()
                    res_type = str(request.resource_type)
                    parsed_r = urlparse(r_url)
                    r_origin = (
                        f"{parsed_r.scheme.lower()}://{(parsed_r.hostname or '').lower()}"
                        f"{f':{parsed_r.port}' if parsed_r.port else ''}"
                    )

                    # Strict HTTPS & SSRF check on every navigation / iframe / API call
                    if res_type in ("document", "iframe", "frame", "xhr", "fetch", "other"):
                        r_ok, r_reason = validate_form_target_url(
                            r_url,
                            dns_resolver=self.dns_resolver,
                            allowed_loopback_origin=self.allowed_loopback_origin,
                        )
                        if not r_ok:
                            if res_type in ("document", "xhr", "fetch"):
                                self.route_flags["blocked_ssrf"] = True
                                self.route_flags["reason"] = r_reason or "Blocked unsafe redirect or origin."
                            route.abort("blockedbyclient")
                            return

                    # Non-GET writes strictly blocked unless user armed ONE P11.03 human-submit observation
                    if method not in ("GET", "HEAD", "OPTIONS"):
                        if (
                            self.route_flags.get("allowed_submit_armed")
                            and method == "POST"
                            and self.route_flags.get("observed_post_count", 0) == 0
                            and r_origin == self.route_flags.get("allowed_submit_origin")
                            and (
                                not self.route_flags.get("allowed_submit_path")
                                or parsed_r.path == self.route_flags.get("allowed_submit_path")
                            )
                        ):
                            # Explicitly authorized single submission observation on exact ATS form origin/action:
                            # Record HTTP status code ONLY; NEVER capture or store POST body/headers/cookies!
                            self.route_flags["observed_post_count"] = 1
                            self.route_flags["observed_post_same_origin"] = True
                            _, r_red = redact_url_tokens(r_url)
                            self.route_flags["observed_post_url_redacted"] = r_red
                            try:
                                resp = route.fetch(max_redirects=0)
                                self.route_flags["observed_post_status"] = int(resp.status)
                                route.fulfill(response=resp)
                                return
                            except Exception:
                                self.route_flags["observed_post_status"] = None
                                route.abort("failed")
                                return

                        self.route_flags["blocked_write"] = True
                        self.route_flags["reason"] = (
                            f"Blocked unintended {method} write request during autofill ({redact_url_tokens(r_url)[1]})."
                        )
                        route.abort("blockedbyclient")
                        return

                    # Enforce redirect chain SSRF validation up to 5 hops on navigations
                    if res_type in ("document", "iframe", "frame"):
                        try:
                            cur_url = r_url
                            resp = route.fetch(max_redirects=0)
                            hops = 0
                            while 300 <= resp.status < 400:
                                if hops >= 5:
                                    self.route_flags["blocked_ssrf"] = True
                                    self.route_flags["reason"] = "Blocked excessive redirect chain (>5 hops)."
                                    route.abort("blockedbyclient")
                                    return
                                loc = resp.headers.get("location")
                                if not loc:
                                    break
                                next_url = urljoin(cur_url, loc)
                                n_ok, n_reason = validate_form_target_url(
                                    next_url,
                                    dns_resolver=self.dns_resolver,
                                    allowed_loopback_origin=self.allowed_loopback_origin,
                                )
                                if not n_ok:
                                    self.route_flags["blocked_ssrf"] = True
                                    self.route_flags["reason"] = n_reason or "Blocked unsafe redirect target."
                                    route.abort("blockedbyclient")
                                    return
                                cur_url = next_url
                                hops += 1
                                resp = context.request.get(cur_url, max_redirects=0)
                            route.fulfill(response=resp)
                            return
                        except Exception:
                            if self.route_flags.get("blocked_ssrf"):
                                route.abort("blockedbyclient")
                                return
                    route.continue_()

                context.route("**/*", _autofill_route_guard)
                page = context.new_page()
                page.set_default_timeout(20000)

                try:
                    while True:
                        item = self._q.get()
                        if item is None:
                            break
                        fn, fut = item
                        try:
                            if page.is_closed():
                                raise RuntimeError("Playwright page was closed externally.")
                            res = fn({"page": page, "context": context, "actor": self})
                            fut.set_result(res)
                        except Exception as exc:
                            fut.set_exception(exc)
                finally:
                    try:
                        context.clear_cookies()
                    except Exception:
                        pass
                    try:
                        context.close()
                    except Exception:
                        pass
                    try:
                        browser.close()
                    except Exception:
                        pass
        finally:
            self._closed = True
            if old_pbp is None:
                os.environ.pop("PLAYWRIGHT_BROWSERS_PATH", None)
            else:
                os.environ["PLAYWRIGHT_BROWSERS_PATH"] = old_pbp


def _inspect_live_frames(page: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    frame_snapshots: list[dict[str, Any]] = []
    for idx, frame in enumerate(page.frames):
        f_url = str(frame.url or "")
        if not f_url or f_url == "about:blank":
            continue
        f_host = urlparse(f_url).hostname or ""
        if any(b in f_host.lower() for b in ("recaptcha", "hcaptcha", "doubleclick", "googletagmanager")):
            continue
        try:
            snap = frame.evaluate(READONLY_FRAME_INSPECT_JS)
            if isinstance(snap, dict):
                snap["is_iframe"] = idx > 0
                snap["frame_host"] = f_host
                frame_snapshots.append(snap)
        except Exception:
            if idx > 0:
                frame_snapshots.append(
                    {
                        "is_iframe": True,
                        "frame_host": f_host,
                        "signatures": {},
                        "controls": [],
                        "warnings": [f"Embedded iframe from {f_host} restricted DOM inspection."],
                    }
                )
    fields, meta = normalize_extracted_controls(frame_snapshots)
    return frame_snapshots, fields, meta


def _check_blocking_gates(
    frame_snapshots: list[dict[str, Any]],
    fields: list[dict[str, Any]],
    meta: dict[str, Any],
    expected_schema_sha256: str,
) -> tuple[str | None, str | None]:
    """Detect mandatory pause conditions cleanly before or during autofill."""
    if meta.get("has_login_wall"):
        return (
            "login_required",
            "Login or password authentication gate detected on page; paused for manual sign-in (credentials never saved).",
        )
    if meta.get("has_captcha"):
        return (
            "captcha_detected",
            "CAPTCHA or anti-bot verification challenge detected; paused cleanly for manual user resolution.",
        )
    if any(f.get("canonical_field_type") == "otp_verification" for f in fields):
        return (
            "otp_detected",
            "One-time passcode (OTP) / verification code field detected; paused cleanly so user handles verification manually.",
        )
    for fs in frame_snapshots:
        body_low = str(fs.get("body_text_sample") or "").lower()
        for hint in _PLATFORM_REJECTION_HINTS:
            if hint in body_low and len(fields) == 0:
                return (
                    "platform_rejected",
                    f"ATS page displayed access/rate-limit notice ('{hint}'); automated interaction paused.",
                )
    live_sha = str(meta.get("schema_sha256") or "")
    if live_sha and expected_schema_sha256 and live_sha != expected_schema_sha256:
        return (
            "schema_drift",
            "Live application form structure changed since the approved P11.01 snapshot; approval invalidated — re-analyze before autofill.",
        )
    return None, None


def _resolve_field_locator(page: Any, instr: AutofillFieldInstruction) -> tuple[Any | None, str | None]:
    """Resolve an exact, deterministic DOM locator (never guessing by position or visual similarity)."""
    meta = instr.platform_metadata or {}
    target_frames: list[Any] = []
    if instr.is_embedded_frame and meta.get("frame_host"):
        target_host = str(meta["frame_host"]).lower()
        target_frames.extend(
            f for f in page.frames if (urlparse(str(f.url or "")).hostname or "").lower() == target_host
        )
    if not target_frames:
        target_frames = [page.main_frame, *[f for f in page.frames if f != page.main_frame]]

    dom_id = str(meta.get("dom_id") or "").strip()
    dom_name = str(meta.get("dom_name") or "").strip()
    data_qa = str(meta.get("data_qa") or "").strip()

    for fr in target_frames:
        # 1. Exact DOM id
        if dom_id:
            loc = fr.locator(f"#{_css_escape_ident(dom_id)}")
            if loc.count() == 1:
                return loc, None
        # 2. Exact name (for radio groups match group inputs cleanly!)
        if dom_name:
            if instr.control_type == "radio_group":
                loc = fr.locator(f'input[type="radio"][name="{_attr_escape(dom_name)}"]')
                if loc.count() >= 1:
                    return loc, None
            else:
                loc = fr.locator(f'[name="{_attr_escape(dom_name)}"]')
                if loc.count() == 1:
                    return loc, None
        # 3. Exact data-qa
        if data_qa:
            loc = fr.locator(f'[data-qa="{_attr_escape(data_qa)}"]')
            if loc.count() == 1:
                return loc, None
        # 4. Exact accessible label (excluding radio_group whose question label wraps multiple options)
        if instr.control_type != "radio_group" and instr.label:
            loc = fr.get_by_label(instr.label, exact=True)
            if loc.count() == 1:
                return loc, None

    return None, (
        f"Could not uniquely locate control '{instr.label}' ({instr.stable_field_key}) by id, name, data-qa, or exact label."
    )


def _populate_single_control(page: Any, instr: AutofillFieldInstruction) -> FieldExecutionOutcome:
    """Safely populate one explicitly approved standard field or upload verified file."""
    # Defense in depth: never populate unsupported controls or buttons
    if instr.control_type in ("checkbox", "unsupported", "custom_accessible"):
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="manual_required",
            message=f"Control type '{instr.control_type}' is strictly manual-only and never auto-filled.",
        )

    loc, err = _resolve_field_locator(page, instr)
    if loc is None:
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="failed",
            message=err or "Deterministic DOM locator not found.",
        )

    if instr.control_type == "radio_group":
        target_val = str(instr.approved_value or "").strip()
        if not target_val:
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="skipped",
                message="Empty approved value skipped.",
            )
        count = loc.count()
        matched_radio = None
        for idx in range(count):
            cand = loc.nth(idx)
            try:
                info = cand.evaluate(
                    """(el) => {
                        const lbl = el.closest('label') || (el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null);
                        return {
                            tag: el.tagName.toLowerCase(),
                            type: (el.type || '').toLowerCase(),
                            val: (el.value || '').trim(),
                            text: (lbl ? lbl.textContent : (el.getAttribute('aria-label') || '')).replace(/\\s+/g, ' ').trim(),
                            disabled: Boolean(el.disabled),
                        };
                    }"""
                )
                if info["tag"] == "input" and info["type"] == "radio" and not info["disabled"]:
                    if info["text"].lower() == target_val.lower() or info["val"].lower() == target_val.lower():
                        matched_radio = cand
                        break
            except Exception:
                continue
        if matched_radio is None or not matched_radio.is_visible():
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="failed",
                message=f"Radio option '{target_val}' was not found visibly inside group '{instr.label}'.",
            )
        matched_radio.check()
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="filled",
            message=f"Selected matching radio option '{target_val}'.",
        )

    # Non-radio single element safety check
    try:
        elem_info = loc.evaluate(
            """(el) => ({
                tag: el.tagName.toLowerCase(),
                type: (el.getAttribute('type') || '').toLowerCase(),
                disabled: Boolean(el.disabled),
                readOnly: Boolean(el.readOnly),
            })"""
        )
    except Exception as exc:
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="failed",
            message=f"Could not inspect element safety attributes: {exc}",
        )

    tag = elem_info["tag"]
    itype = elem_info["type"]
    # NEVER touch buttons, links, hidden inputs, password inputs, or checkboxes!
    if tag in ("button", "a") or (tag == "input" and itype in ("submit", "button", "reset", "hidden", "password", "checkbox")):
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="blocked",
            message=f"Refused unsafe target control <{tag} type='{itype}'> cleanly.",
        )
    if elem_info["disabled"] or elem_info["readOnly"]:
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="manual_required",
            message="Element is disabled or read-only on live form.",
        )

    if instr.is_upload_field or instr.control_type == "file":
        fpath = instr.upload_file_path
        if not fpath or not fpath.is_file():
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="blocked",
                message="Approved upload file missing on disk at execution time.",
            )
        live_hash = _sha256_file(fpath)
        if not instr.upload_expected_sha256 or live_hash != instr.upload_expected_sha256:
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="blocked",
                message="Approved upload file SHA-256 changed on disk; upload blocked cleanly.",
            )
        loc.set_input_files(str(fpath))
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="uploaded",
            message=f"Attached verified file '{fpath.name}' cleanly.",
        )

    if not loc.is_visible():
        return FieldExecutionOutcome(
            session_field_id=instr.session_field_id,
            execution_status="manual_required",
            message="Field is not visible on live page (possible conditional section).",
        )

    val = str(instr.approved_value or "")
    if tag == "select":
        options = loc.evaluate(
            """(el) => Array.from(el.options || []).map((o) => ({
                label: (o.textContent || '').replace(/\\s+/g, ' ').trim(),
                value: (o.value || '').trim(),
            }))"""
        )
        matched_label = next(
            (o["label"] for o in options if o["label"].lower() == val.lower() or o["value"].lower() == val.lower()),
            None,
        )
        if not matched_label:
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="failed",
                message=f"Approved select option '{val}' is not among current dropdown options.",
            )
        loc.select_option(label=matched_label)
    else:
        loc.fill(val)

    # Check browser native constraint validation immediately
    try:
        invalid_msg = loc.evaluate(
            """(el) => {
                if (typeof el.checkValidity === 'function' && !el.checkValidity()) {
                    return el.validationMessage || 'HTML constraint validation failed.';
                }
                if (el.getAttribute('aria-invalid') === 'true') {
                    return 'Element marked aria-invalid=true after input.';
                }
                return null;
            }"""
        )
        if invalid_msg:
            return FieldExecutionOutcome(
                session_field_id=instr.session_field_id,
                execution_status="failed",
                message=f"Live validation rejected input: {invalid_msg}",
            )
    except Exception:
        pass

    return FieldExecutionOutcome(
        session_field_id=instr.session_field_id,
        execution_status="filled",
        message="Populated explicitly approved value cleanly.",
    )


AutofillDriverFn = Callable[..., AutofillExecutionResult]


class AutofillBrowserRegistry:
    """Thread-safe registry owning active visible/isolated Playwright autofill sessions."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._actors: dict[int, _PlaywrightSessionActor] = {}

    def is_live(self, session_id: int) -> bool:
        with self._lock:
            actor = self._actors.get(session_id)
            return bool(actor and actor.is_alive)

    def get_actor(self, session_id: int) -> _PlaywrightSessionActor | None:
        with self._lock:
            actor = self._actors.get(session_id)
            if actor and actor.is_alive:
                return actor
            return None

    def close_session(self, session_id: int) -> None:
        with self._lock:
            actor = self._actors.pop(session_id, None)
        if actor is not None:
            actor.close()

    def close_all(self) -> None:
        with self._lock:
            actors = list(self._actors.values())
            self._actors.clear()
        for actor in actors:
            actor.close()

    def start_and_execute(
        self,
        *,
        session_id: int,
        target_url: str,
        expected_schema_sha256: str,
        instructions: list[AutofillFieldInstruction],
        settings: Settings,
        visible_browser: bool,
        dns_resolver: DnsResolver | None = None,
        allowed_loopback_origin: str | None = None,
    ) -> AutofillExecutionResult:
        req_origin, req_red = redact_url_tokens(target_url)
        ok, reason = validate_form_target_url(
            target_url,
            dns_resolver=dns_resolver,
            allowed_loopback_origin=allowed_loopback_origin,
        )
        if not ok:
            return AutofillExecutionResult(
                status="blocked",
                pause_reason_code="unsafe_redirect",
                pause_reason_detail=reason or "Target URL rejected by HTTPS/SSRF validator.",
                resolved_origin=req_origin,
                resolved_url_redacted=req_red,
                warnings=[reason or "Blocked unsafe URL."],
            )

        avail = probe_browser_availability(settings)
        if not avail.is_ready:
            return AutofillExecutionResult(
                status="blocked",
                pause_reason_code="browser_unavailable",
                pause_reason_detail=avail.missing_prerequisite,
                resolved_origin=req_origin,
                resolved_url_redacted=req_red,
                playwright_version=avail.playwright_version,
                warnings=[avail.missing_prerequisite or "Playwright browser binary unavailable."],
            )

        # Ensure any stale previous actor for same session is closed cleanly
        self.close_session(session_id)

        actor = _PlaywrightSessionActor(
            session_id=session_id,
            settings=settings,
            visible_browser=visible_browser,
            target_url=target_url,
            expected_schema_sha256=expected_schema_sha256,
            dns_resolver=dns_resolver,
            allowed_loopback_origin=allowed_loopback_origin,
        )
        with self._lock:
            self._actors[session_id] = actor

        def _run(ctx: dict[str, Any]) -> AutofillExecutionResult:
            page = ctx["page"]
            try:
                page.goto(target_url, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_load_state("networkidle", timeout=2500)
                except Exception:
                    pass
            except Exception as nav_exc:
                if actor.route_flags.get("blocked_ssrf"):
                    return AutofillExecutionResult(
                        status="blocked",
                        pause_reason_code="unsafe_redirect",
                        pause_reason_detail=str(actor.route_flags.get("reason") or "Unsafe redirect blocked."),
                        resolved_origin=req_origin,
                        resolved_url_redacted=req_red,
                        browser_engine=avail.preferred_engine,
                        playwright_version=avail.playwright_version,
                    )
                return AutofillExecutionResult(
                    status="blocked",
                    pause_reason_code="browser_crashed",
                    pause_reason_detail=f"Navigation failed cleanly: {str(nav_exc)[:200]}",
                    resolved_origin=req_origin,
                    resolved_url_redacted=req_red,
                    browser_engine=avail.preferred_engine,
                    playwright_version=avail.playwright_version,
                )

            final_url = str(page.url or target_url)
            res_ok, res_reason = validate_form_target_url(
                final_url,
                dns_resolver=dns_resolver,
                allowed_loopback_origin=allowed_loopback_origin,
            )
            res_origin, res_red = redact_url_tokens(final_url)
            if not res_ok or actor.route_flags.get("blocked_ssrf"):
                return AutofillExecutionResult(
                    status="blocked",
                    pause_reason_code="unsafe_redirect",
                    pause_reason_detail=str(actor.route_flags.get("reason") or res_reason or "Unsafe final origin."),
                    resolved_origin=res_origin,
                    resolved_url_redacted=res_red,
                    browser_engine=avail.preferred_engine,
                    playwright_version=avail.playwright_version,
                )

            return self._execute_on_page(
                page=page,
                actor=actor,
                instructions=instructions,
                expected_schema_sha256=expected_schema_sha256,
                res_origin=res_origin,
                res_red=res_red,
                engine=avail.preferred_engine,
                pw_version=avail.playwright_version,
            )

        try:
            result: AutofillExecutionResult = actor.call(_run)
            if result.status == "blocked":
                self.close_session(session_id)
            return result
        except Exception as exc:
            self.close_session(session_id)
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code="browser_crashed",
                pause_reason_detail=f"Browser session exited or timed out cleanly: {str(exc)[:200]}",
                resolved_origin=req_origin,
                resolved_url_redacted=req_red,
                browser_engine=avail.preferred_engine,
                playwright_version=avail.playwright_version,
                browser_live=False,
            )

    def resume_and_continue(
        self,
        *,
        session_id: int,
        expected_schema_sha256: str,
        instructions: list[AutofillFieldInstruction],
    ) -> AutofillExecutionResult:
        actor = self.get_actor(session_id)
        if actor is None:
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code="browser_crashed",
                pause_reason_detail="Live browser window was closed or server restarted; start a fresh approved session after re-inspection.",
                browser_live=False,
            )

        def _run_resume(ctx: dict[str, Any]) -> AutofillExecutionResult:
            page = ctx["page"]
            # Clear transient network write block flag when user explicitly resumes after manual intervention
            actor.route_flags["blocked_write"] = False
            final_url = str(page.url or actor.target_url)
            res_origin, res_red = redact_url_tokens(final_url)
            return self._execute_on_page(
                page=page,
                actor=actor,
                instructions=instructions,
                expected_schema_sha256=expected_schema_sha256,
                res_origin=res_origin,
                res_red=res_red,
                engine=actor._engine_name,
                pw_version=actor._pw_version,
            )

        try:
            res: AutofillExecutionResult = actor.call(_run_resume)
            if res.status == "blocked":
                self.close_session(session_id)
            return res
        except Exception as exc:
            self.close_session(session_id)
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code="browser_crashed",
                pause_reason_detail=f"Browser resume interrupted: {str(exc)[:200]}",
                browser_live=False,
            )

    def _execute_on_page(
        self,
        *,
        page: Any,
        actor: _PlaywrightSessionActor,
        instructions: list[AutofillFieldInstruction],
        expected_schema_sha256: str,
        res_origin: str,
        res_red: str,
        engine: str | None,
        pw_version: str | None,
    ) -> AutofillExecutionResult:
        frame_snapshots, fields, meta = _inspect_live_frames(page)
        gate_code, gate_detail = _check_blocking_gates(
            frame_snapshots, fields, meta, expected_schema_sha256
        )
        if gate_code:
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code=gate_code,
                pause_reason_detail=gate_detail,
                resolved_origin=res_origin,
                resolved_url_redacted=res_red,
                browser_engine=engine,
                playwright_version=pw_version,
                browser_live=actor.is_alive,
                last_step_label=meta.get("detected_step_label"),
                warnings=list(meta.get("warnings") or []),
            )

        outcomes: list[FieldExecutionOutcome] = []
        warnings: list[str] = list(meta.get("warnings") or [])
        has_val_error = False

        for instr in instructions:
            out = _populate_single_control(page, instr)
            outcomes.append(out)

            if actor.route_flags.get("blocked_write"):
                return AutofillExecutionResult(
                    status="paused_for_human",
                    pause_reason_code="network_write_blocked",
                    pause_reason_detail=str(actor.route_flags.get("reason") or "Blocked unintended form mutation request."),
                    resolved_origin=res_origin,
                    resolved_url_redacted=res_red,
                    browser_engine=engine,
                    playwright_version=pw_version,
                    browser_live=actor.is_alive,
                    last_step_label=meta.get("detected_step_label"),
                    warnings=warnings,
                    field_outcomes=outcomes,
                )

            if out.execution_status == "failed":
                has_val_error = True
                warnings.append(out.message)

            # Check whether typing triggered dynamic OTP/CAPTCHA appearance
            post_snaps, post_fields, post_meta = _inspect_live_frames(page)
            if post_meta.get("has_captcha"):
                return AutofillExecutionResult(
                    status="paused_for_human",
                    pause_reason_code="captcha_detected",
                    pause_reason_detail="Dynamic CAPTCHA appeared during autofill; paused safely for user takeover.",
                    resolved_origin=res_origin,
                    resolved_url_redacted=res_red,
                    browser_engine=engine,
                    playwright_version=pw_version,
                    browser_live=actor.is_alive,
                    last_step_label=post_meta.get("detected_step_label"),
                    warnings=warnings,
                    field_outcomes=outcomes,
                )
            if any(f.get("canonical_field_type") == "otp_verification" for f in post_fields):
                return AutofillExecutionResult(
                    status="paused_for_human",
                    pause_reason_code="otp_detected",
                    pause_reason_detail="OTP / verification prompt appeared during autofill; paused safely for user verification.",
                    resolved_origin=res_origin,
                    resolved_url_redacted=res_red,
                    browser_engine=engine,
                    playwright_version=pw_version,
                    browser_live=actor.is_alive,
                    last_step_label=post_meta.get("detected_step_label"),
                    warnings=warnings,
                    field_outcomes=outcomes,
                )

        if has_val_error:
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code="validation_error",
                pause_reason_detail="One or more fields failed live browser validation or locator checks; inspect before submitting.",
                resolved_origin=res_origin,
                resolved_url_redacted=res_red,
                browser_engine=engine,
                playwright_version=pw_version,
                browser_live=actor.is_alive,
                last_step_label=meta.get("detected_step_label"),
                warnings=warnings,
                field_outcomes=outcomes,
            )

        if meta.get("has_uninspected_steps"):
            return AutofillExecutionResult(
                status="paused_for_human",
                pause_reason_code="multi_step_handoff",
                pause_reason_detail=(
                    f"Populated current step ({meta.get('detected_step_label') or 'Step 1'}) safely without clicking Next. "
                    "Review fields, click Next manually in the visible browser, and run P11.01 re-analysis on the new step."
                ),
                resolved_origin=res_origin,
                resolved_url_redacted=res_red,
                browser_engine=engine,
                playwright_version=pw_version,
                browser_live=actor.is_alive,
                last_step_label=meta.get("detected_step_label"),
                warnings=warnings,
                field_outcomes=outcomes,
            )

        return AutofillExecutionResult(
            status="filled_pending_review",
            pause_reason_code=None,
            pause_reason_detail=None,
            resolved_origin=res_origin,
            resolved_url_redacted=res_red,
            browser_engine=engine,
            playwright_version=pw_version,
            browser_live=actor.is_alive,
            last_step_label=meta.get("detected_step_label"),
            warnings=warnings,
            field_outcomes=outcomes,
        )

    def arm_single_submission_observation(
        self,
        *,
        session_id: int,
        allowed_origin: str,
        allowed_path: str | None = None,
    ) -> bool:
        """Authorize ONE manual human-initiated POST strictly matching exact ATS origin/action (zero body capture)."""
        actor = self.get_actor(session_id)
        if actor is None:
            return False

        def _arm(ctx: dict[str, Any]) -> bool:
            a = ctx["actor"]
            a.route_flags["allowed_submit_armed"] = True
            a.route_flags["allowed_submit_origin"] = allowed_origin
            a.route_flags["allowed_submit_path"] = allowed_path
            a.route_flags["observed_post_count"] = 0
            a.route_flags["observed_post_status"] = None
            a.route_flags["observed_post_same_origin"] = False
            a.route_flags["observed_post_url_redacted"] = None
            return True

        return bool(actor.call(_arm))

    def inspect_post_submit_and_capture_proof(
        self,
        *,
        session_id: int,
        preview_abs_path: Path | None = None,
    ) -> PostSubmitInspectionResult:
        """Inspect current page cleanly after user Submit and capture a targeted confirmation preview PNG."""
        actor = self.get_actor(session_id)
        if actor is None:
            return PostSubmitInspectionResult(
                browser_live=False,
                browser_lost=True,
                capture_warning="Live browser window was closed or disconnected; inspect employer email/portal manually before retrying.",
            )

        def _inspect(ctx: dict[str, Any]) -> PostSubmitInspectionResult:
            page = ctx["page"]
            a = ctx["actor"]
            try:
                page.wait_for_load_state("domcontentloaded", timeout=3500)
            except Exception:
                pass
            cur_url = str(page.url or "")
            f_orig, f_red = redact_url_tokens(cur_url)
            snap = page.evaluate(CONFIRMATION_INSPECT_JS) or {}
            conf_sel = snap.get("confirmation_selector")
            conf_text = str(snap.get("confirmation_text") or "")
            form_active = bool(snap.get("form_still_active", False))
            has_err = bool(snap.get("has_error_banner", False))
            err_text = snap.get("error_text")

            cap_mode: str | None = None
            red_status: str | None = None
            sha: str | None = None
            sz: int | None = None
            cap_warn: str | None = None

            if preview_abs_path is not None:
                preview_abs_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    # Hide personal form inputs & nav elements temporarily while capturing confirmation box cleanly
                    page.evaluate(
                        """() => {
                            document.querySelectorAll('input, textarea, select, [data-pii]').forEach((el) => {
                                el.dataset._prevVis = el.style.visibility || '';
                                el.style.visibility = 'hidden';
                            });
                        }"""
                    )
                    if conf_sel:
                        loc = page.locator(conf_sel).first
                        if loc.count() == 1 and loc.is_visible():
                            loc.screenshot(path=str(preview_abs_path), type="png")
                            cap_mode = "targeted_region"
                            red_status = "cropped_confirmation_only"
                    if not cap_mode:
                        page.screenshot(
                            path=str(preview_abs_path),
                            type="png",
                            clip={"x": 0, "y": 0, "width": 1200, "height": 540},
                        )
                        cap_mode = "viewport_fallback"
                        red_status = "pii_minimized_region"
                except Exception as exc:
                    cap_warn = f"Could not capture targeted screenshot automatically ({exc}); upload manual proof instead."
                finally:
                    try:
                        page.evaluate(
                            """() => {
                                document.querySelectorAll('input, textarea, select, [data-pii]').forEach((el) => {
                                    el.style.visibility = el.dataset._prevVis || '';
                                    delete el.dataset._prevVis;
                                });
                            }"""
                        )
                    except Exception:
                        pass
                if preview_abs_path.is_file():
                    data = preview_abs_path.read_bytes()
                    sha = hashlib.sha256(data).hexdigest()
                    sz = len(data)

            # Disarm single POST observation immediately after inspection!
            a.route_flags["allowed_submit_armed"] = False
            return PostSubmitInspectionResult(
                browser_live=True,
                browser_lost=False,
                final_origin=f_orig,
                final_url_redacted=f_red,
                observed_post_count=int(a.route_flags.get("observed_post_count") or 0),
                observed_post_same_origin=bool(a.route_flags.get("observed_post_same_origin", False)),
                observed_post_status=a.route_flags.get("observed_post_status"),
                form_still_active=form_active,
                confirmation_selector=conf_sel,
                confirmation_text=conf_text,
                has_error_banner=has_err,
                error_text=err_text,
                capture_mode=cap_mode,
                redaction_status=red_status,
                screenshot_sha256=sha,
                screenshot_size_bytes=sz,
                capture_warning=cap_warn,
            )

        try:
            return actor.call(_inspect)
        except Exception as exc:
            self.close_session(session_id)
            return PostSubmitInspectionResult(
                browser_live=False,
                browser_lost=True,
                capture_warning=f"Browser session crashed or closed during verification ({exc}); do not resubmit before manually checking portal/email.",
            )


GLOBAL_AUTOFILL_REGISTRY = AutofillBrowserRegistry()
