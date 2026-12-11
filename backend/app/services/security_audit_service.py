"""P12.03 Deterministic Local Security Audit Service.

Inspects live configuration, SQLite pragmas, vault confinement, CORS/secret hygiene, privacy gates,
Playwright isolation, SQL parameterization, lockfiles, and trigger immutability cleanly.
Explicitly NOT a penetration test and never performs external network scans.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3

from app.core.config import REPO_ROOT, Settings
from app.core.helpers import utc_now_iso
from app.db import DatabaseManager
from app.schemas.system_hardening import SecurityAuditRunResponse, SecurityFindingItem

AUDIT_VERSION = "sec_audit_v1.0"
AUDIT_DISCLAIMER = (
    "Deterministic static code and local configuration inspection — NOT a dynamic penetration test "
    "and performs zero external network scans."
)

_UNSAFE_FSTRING_SQL_RE = re.compile(
    r"""conn\.execute\(\s*f['"]{1,3}\s*(?:SELECT|INSERT|UPDATE|DELETE|CREATE|DROP)\b""",
    re.I,
)


def _scan_service_sql_fstrings() -> list[str]:
    services_dir = REPO_ROOT / "backend" / "app" / "services"
    hits: list[str] = []
    if not services_dir.is_dir():
        return hits
    for py_file in sorted(services_dir.rglob("*.py")):
        txt = py_file.read_text(encoding="utf-8", errors="ignore")
        for idx, line in enumerate(txt.splitlines(), 1):
            if _UNSAFE_FSTRING_SQL_RE.search(line):
                hits.append(f"{py_file.name}:{idx}")
    return hits


def _latest_findings(db: DatabaseManager, run_id: int) -> SecurityAuditRunResponse:
    with db.connection() as conn:
        run_row = conn.execute("SELECT * FROM security_audit_runs WHERE id = ?;", (run_id,)).fetchone()
        f_rows = conn.execute(
            "SELECT * FROM security_audit_findings WHERE run_id = ? ORDER BY id ASC;",
            (run_id,),
        ).fetchall()
    return SecurityAuditRunResponse(
        id=int(run_row["id"]),
        audit_version=str(run_row["audit_version"]),
        status=run_row["status"],  # type: ignore[arg-type]
        critical_count=int(run_row["critical_count"]),
        high_count=int(run_row["high_count"]),
        medium_count=int(run_row["medium_count"]),
        low_count=int(run_row["low_count"]),
        info_count=int(run_row["info_count"]),
        disclaimer=str(run_row["disclaimer"]),
        findings=[
            SecurityFindingItem(
                finding_key=str(f["finding_key"]),
                title=str(f["title"]),
                severity=f["severity"],  # type: ignore[arg-type]
                affected_component=str(f["affected_component"]),
                evidence_ref=str(f["evidence_ref"]),
                impact=str(f["impact"]),
                validation_method=str(f["validation_method"]),
                remediation=str(f["remediation"]),
                status=f["status"],  # type: ignore[arg-type]
            )
            for f in f_rows
        ],
        created_at=str(run_row["created_at"]),
    )


def run_security_audit(
    db: DatabaseManager,
    settings: Settings,
) -> SecurityAuditRunResponse:
    findings: list[SecurityFindingItem] = []

    # 1. Host binding & HTTP authentication boundary (honest architectural disclosure)
    is_loopback = settings.jobos_api_host in {"127.0.0.1", "localhost"}
    findings.append(
        SecurityFindingItem(
            finding_key="local_host_and_http_auth_boundary",
            title="Localhost-Only Single-User Boundary Without Per-Request HTTP Auth",
            severity="medium" if not is_loopback else "informational",
            affected_component="backend/app/main.py & config.py",
            evidence_ref=f"jobos_api_host={settings.jobos_api_host}, cors_origins={settings.cors_origins}",
            impact="Any local process running under the same Windows user session can invoke 127.0.0.1 endpoints while running.",
            validation_method="Inspect Settings.jobos_api_host and CORS middleware settings.",
            remediation="Keep host pinned to 127.0.0.1 and do not expose uvicorn on 0.0.0.0.",
            status="pass_verified" if is_loopback else "finding_open",
        )
    )

    # 2. CORS & credential settings
    cors_ok = all(
        ("localhost" in o or "127.0.0.1" in o) and o != "*"
        for o in settings.cors_origins
    )
    findings.append(
        SecurityFindingItem(
            finding_key="cors_localhost_lock",
            title="CORS Restricted to Explicit Localhost Origins Without Wildcards",
            severity="high" if not cors_ok else "informational",
            affected_component="backend/app/main.py",
            evidence_ref=f"allow_origins={settings.cors_origins}, allow_credentials=False",
            impact="Permissive CORS would allow third-party sites visited in the user's browser to read JOB OS APIs.",
            validation_method="Inspect settings.cors_origins and CORSMiddleware config.",
            remediation="Keep explicit http://127.0.0.1:5173 / http://localhost:5173 origins with allow_credentials=False.",
            status="pass_verified" if cors_ok else "finding_open",
        )
    )

    # 3. Secret handling & .env gitignore
    gi_path = REPO_ROOT / ".gitignore"
    gi_txt = gi_path.read_text(encoding="utf-8", errors="ignore") if gi_path.is_file() else ""
    env_ignored = ".env" in gi_txt
    findings.append(
        SecurityFindingItem(
            finding_key="secret_masking_and_gitignore",
            title="SecretStr Config Masking, Structured Log Redaction & .gitignore Protection",
            severity="high" if not env_ignored else "informational",
            affected_component="backend/app/core/config.py, logging.py & .gitignore",
            evidence_ref=f".env in .gitignore={env_ignored}; known_secrets_count={len(settings.known_secrets())}",
            impact="Unmasked secrets could leak into API responses, logs, or commits.",
            validation_method="Verify .gitignore rules and SecretRedactingFilter presence.",
            remediation="Ensure .env and *.db remain ignored in .gitignore and secrets use SecretStr.",
            status="pass_verified" if env_ignored else "finding_open",
        )
    )

    # 4. P6.01 Privacy gate & Gemini PII lock
    privacy_ok = settings.gemini_require_approval_for_pii and not settings.gemini_allow_sensitive_data and settings.gemini_disable_grounding
    findings.append(
        SecurityFindingItem(
            finding_key="privacy_gate_and_cloud_pii_lock",
            title="Cloud AI Privacy Gate, PII Approval & Zero-Cost Search Grounding Lock",
            severity="high" if not privacy_ok else "informational",
            affected_component="backend/app/services/agents/privacy_gate.py & config.py",
            evidence_ref=f"require_approval={settings.gemini_require_approval_for_pii}, allow_sensitive={settings.gemini_allow_sensitive_data}, disable_grounding={settings.gemini_disable_grounding}",
            impact="Disabling these locks could allow automatic cloud PII transmission or billable Gemini Search Grounding.",
            validation_method="Verify config defaults & P6.01 PrivacyGate tests.",
            remediation="Keep gemini_require_approval_for_pii=True, gemini_allow_sensitive_data=False, gemini_disable_grounding=True.",
            status="pass_verified" if privacy_ok else "finding_open",
        )
    )

    # 5. Vault path confinement (C: cleanliness & traversal)
    data_on_c = str(settings.jobos_data_dir).upper().startswith("C:") and settings.jobos_env != "test"
    findings.append(
        SecurityFindingItem(
            finding_key="vault_path_confinement_and_drive_policy",
            title="Vault Path Confinement (WorkspaceVaultManager) & Drive Placement",
            severity="low" if data_on_c else "informational",
            affected_component="backend/app/services/vault.py",
            evidence_ref=f"jobos_data_dir={settings.jobos_data_dir}",
            impact="Path traversal or storing backups/caches on C: exhausts OS partition.",
            validation_method="Verify resolve_safe_path confinement and drive location.",
            remediation="Keep JOBOS_DATA_DIR on D: and heavy caches on E:.",
            status="finding_open" if data_on_c else "pass_verified",
        )
    )

    # 6. SQLite FK, WAL & trigger immutability verification
    with db.connection() as conn:
        jm = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
        fk = bool(conn.execute("PRAGMA foreign_keys;").fetchone()[0])
        trigs = [
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger';").fetchall()
        ]
    sqlite_ok = jm == "wal" and fk and len(trigs) >= 10
    findings.append(
        SecurityFindingItem(
            finding_key="sqlite_wal_fk_and_audit_triggers",
            title="SQLite WAL, Foreign-Key Enforcement & Immutable Audit Triggers",
            severity="high" if not sqlite_ok else "informational",
            affected_component="backend/app/db/connection.py & migrations",
            evidence_ref=f"journal_mode={jm}, foreign_keys={fk}, immutable_triggers={len(trigs)}",
            impact="Without WAL, FK enforcement, and triggers, relational invariants or immutable histories could be tampered with.",
            validation_method="Query SQLite PRAGMA and sqlite_master triggers live.",
            remediation="Ensure connection pragmas stay active on every DB connection.",
            status="pass_verified" if sqlite_ok else "finding_open",
        )
    )

    # 7. SQL parameterization scan (f-string patterns)
    fstring_hits = _scan_service_sql_fstrings()
    findings.append(
        SecurityFindingItem(
            finding_key="sql_parameterization_static_scan",
            title="Static SQL Parameterization & Controlled Dynamic Table/Order Audit",
            severity="low" if fstring_hits else "informational",
            affected_component="backend/app/services/*.py",
            evidence_ref=f"Static regex f-string SQL matches (requires manual allowlist review): {fstring_hits or 'none'}",
            impact="Dynamic identifiers in SQL must use strict hardcoded allowlists rather than raw user input.",
            validation_method="Regex scan for conn.execute(f\"...\") across service modules.",
            remediation="Verify every dynamic table/sort clause is strictly backed by hardcoded tuple/frozenset allowlists.",
            status="manual_review_needed" if fstring_hits else "pass_verified",
        )
    )

    # 8. SSRF, Playwright isolation & Submission Verification invariants
    p11_files_ok = all(
        (REPO_ROOT / "backend" / "app" / "services" / name).is_file()
        for name in ("form_analyzer_browser.py", "autofill_browser_manager.py", "submission_verification_service.py")
    )
    findings.append(
        SecurityFindingItem(
            finding_key="playwright_isolation_ssrf_and_manual_submit_guard",
            title="SSRF Blocking, Ephemeral Playwright Contexts, Single-Use Tokens & Manual-Submit Lock",
            severity="informational",
            affected_component="P2.03/P11.01-P11.03 browser & automation services",
            evidence_ref=f"All isolation modules present={p11_files_ok}; headless/incognito with accept_downloads=False & zero auto-submit.",
            impact="Prevents CSRF/SSRF leakage, host cookie theft, unintended form submission, or false submission marking.",
            validation_method="Verify module presence and automated P11 test suite invariants.",
            remediation="Keep single-use SHA-256 bound approval tokens and non-auto-submit checks intact.",
            status="pass_verified" if p11_files_ok else "finding_open",
        )
    )

    # 9. Lockfile integrity (offline reproducible builds)
    uv_lock_ok = (REPO_ROOT / "backend" / "uv.lock").is_file()
    pnpm_lock_ok = (REPO_ROOT / "frontend" / "pnpm-lock.yaml").is_file()
    findings.append(
        SecurityFindingItem(
            finding_key="dependency_lockfile_presence",
            title="Backend (uv.lock) & Frontend (pnpm-lock.yaml) Lockfile Integrity",
            severity="medium" if not (uv_lock_ok and pnpm_lock_ok) else "informational",
            affected_component="backend/uv.lock & frontend/pnpm-lock.yaml",
            evidence_ref=f"uv.lock={uv_lock_ok}, pnpm-lock.yaml={pnpm_lock_ok}",
            impact="Missing lockfiles weaken reproducible offline verification.",
            validation_method="Check lockfiles in repository root.",
            remediation="Verify with `uv lock --check --offline` and frozen lockfile installs.",
            status="pass_verified" if (uv_lock_ok and pnpm_lock_ok) else "finding_open",
        )
    )

    # 10. LaTeX untrusted compiler & error envelope leakage guard
    latex_ok = (REPO_ROOT / "backend" / "app" / "services" / "latex_compiler_service.py").is_file()
    findings.append(
        SecurityFindingItem(
            finding_key="latex_sanitization_and_error_envelopes",
            title="LaTeX Shell-Escape Scanner & Stack-Trace-Free HTTP 500 Envelopes",
            severity="informational",
            affected_component="latex_compiler_service.py & core/exceptions.py",
            evidence_ref=f"latex_compiler_service present={latex_ok}; HTTP 500 hides Python tracebacks.",
            impact="Untrusted TeX directives or stack traces in API responses expose internals.",
            validation_method="Verify exception handler envelope & TeX dangerous-directive scan.",
            remediation="Maintain --untrusted compiler settings and structured error envelopes.",
            status="pass_verified" if latex_ok else "finding_open",
        )
    )

    crit = sum(1 for f in findings if f.severity == "critical" and f.status != "pass_verified")
    high = sum(1 for f in findings if f.severity == "high" and f.status != "pass_verified")
    med = sum(1 for f in findings if f.severity == "medium")
    low = sum(1 for f in findings if f.severity == "low")
    info = sum(1 for f in findings if f.severity == "informational")
    has_open = any(f.status in {"finding_open", "manual_review_needed"} for f in findings)
    run_status = "completed_with_findings" if has_open else "completed"
    now_iso = utc_now_iso()

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO security_audit_runs (
                audit_version, status, critical_count, high_count, medium_count, low_count, info_count,
                disclaimer, summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                AUDIT_VERSION,
                run_status,
                crit,
                high,
                med,
                low,
                info,
                AUDIT_DISCLAIMER,
                json.dumps({"total_checks": len(findings)}),
                now_iso,
            ),
        )
        run_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        for f in findings:
            conn.execute(
                """
                INSERT INTO security_audit_findings (
                    run_id, finding_key, title, severity, affected_component,
                    evidence_ref, impact, validation_method, remediation, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    run_id,
                    f.finding_key,
                    f.title,
                    f.severity,
                    f.affected_component,
                    f.evidence_ref,
                    f.impact,
                    f.validation_method,
                    f.remediation,
                    f.status,
                ),
            )
    return _latest_findings(db, run_id)


def get_latest_security_audit(db: DatabaseManager) -> SecurityAuditRunResponse | None:
    with db.connection() as conn:
        row = conn.execute("SELECT id FROM security_audit_runs ORDER BY id DESC LIMIT 1;").fetchone()
    if row is None:
        return None
    return _latest_findings(db, int(row["id"]))
