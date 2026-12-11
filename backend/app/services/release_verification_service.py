"""P12.03 Deterministic Release Verification & Readiness Report Service.

Honestly distinguishes:
- passed
- failed
- blocked
- not_run
- manual_verification_required

Never hides failed checks or marks unavailable external tools as passed.
"""

from __future__ import annotations

import json
from pathlib import Path
import platform
import shutil
import sqlite3
import tempfile
from urllib.parse import urlparse

from app import __version__
from app.core.config import REPO_ROOT, Settings
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations, discover_migrations
from app.schemas.system_hardening import (
    ReleaseCheckItem,
    ReleaseVerificationRunResponse,
    SystemHardeningWorkspaceResponse,
)
from app.services import backup_service, export_service, security_audit_service
from app.services.form_analyzer_browser import probe_browser_availability
from app.services.vault import WorkspaceVaultManager


def _run_fresh_disposable_migration_check(cache_dir: Path) -> ReleaseCheckItem:
    cache_dir.mkdir(parents=True, exist_ok=True)
    expected = discover_migrations(DEFAULT_MIGRATIONS_DIR)
    try:
        with tempfile.TemporaryDirectory(dir=cache_dir, ignore_cleanup_errors=True) as tmp:
            fresh_db_path = Path(tmp) / "fresh_release_check.db"
            dm = DatabaseManager(fresh_db_path)
            res = apply_migrations(dm, DEFAULT_MIGRATIONS_DIR)
            conn = sqlite3.connect(fresh_db_path)
            try:
                integ = str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower()
                fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
                jm = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
            finally:
                conn.close()
            if res.total_applied != len(expected) or integ != "ok" or fk or jm != "wal":
                return ReleaseCheckItem(
                    check_key="db_fresh_migration",
                    category="database",
                    title="Fresh Disposable DB Migration & Pragmas",
                    status="failed",
                    details=f"applied={res.total_applied}/{len(expected)}, integ={integ}, fk={fk}, wal={jm}",
                )
        return ReleaseCheckItem(
            check_key="db_fresh_migration",
            category="database",
            title="Fresh Disposable DB Migration & Pragmas",
            status="passed",
            details=f"Applied all {len(expected)} forward-only migrations cleanly on fresh SQLite (WAL, FKs, integrity=ok).",
        )
    except Exception as exc:
        return ReleaseCheckItem(
            check_key="db_fresh_migration",
            category="database",
            title="Fresh Disposable DB Migration & Pragmas",
            status="failed",
            details=f"{type(exc).__name__}: {exc}",
        )


def run_release_verification(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    settings: Settings,
) -> ReleaseVerificationRunResponse:
    checks: list[ReleaseCheckItem] = []
    limitations: list[str] = []

    # 1. Environment checks
    py_ver = platform.python_version()
    py_ok = py_ver.startswith("3.13.")
    checks.append(
        ReleaseCheckItem(
            check_key="env_python_version",
            category="environment",
            title="Python 3.13 Runtime",
            status="passed" if py_ok else "failed",
            details=f"Running CPython {py_ver}",
        )
    )

    uv_ok = (REPO_ROOT / "backend" / "uv.lock").is_file()
    pnpm_ok = (REPO_ROOT / "frontend" / "pnpm-lock.yaml").is_file()
    checks.append(
        ReleaseCheckItem(
            check_key="env_lockfiles",
            category="environment",
            title="Offline Dependency Lockfiles",
            status="passed" if (uv_ok and pnpm_ok) else "failed",
            details=f"backend/uv.lock={uv_ok}, frontend/pnpm-lock.yaml={pnpm_ok}",
        )
    )

    data_writable = vault.root_dir.is_dir()
    free_mb = round(shutil.disk_usage(vault.root_dir).free / (1024 * 1024), 1) if data_writable else 0.0
    checks.append(
        ReleaseCheckItem(
            check_key="env_data_dir_headroom",
            category="environment",
            title="External JOBOS_DATA_DIR & Disk Headroom",
            status="passed" if (data_writable and free_mb >= 200.0) else "failed",
            details=f"path={vault.root_dir}, exists={data_writable}, free={free_mb} MiB",
        )
    )

    # Browser readiness probe (read-only)
    browser = probe_browser_availability(settings)
    checks.append(
        ReleaseCheckItem(
            check_key="env_playwright_browser",
            category="environment",
            title="Local Playwright / Chrome Browser Availability",
            status="passed" if browser.is_ready else "blocked",
            details=(
                f"playwright={browser.playwright_version}, engine={browser.preferred_engine}, chrome={bool(browser.chrome_path)}, edge={bool(browser.edge_path)}"
                if browser.is_ready
                else (browser.missing_prerequisite or "Playwright browser runtime unavailable")
            ),
        )
    )

    # Tectonic compiler probe (read-only check; never auto-downloads TeX packages)
    tec_exe = settings.tectonic_executable_path
    tec_exists = bool(tec_exe and tec_exe.is_file())
    tec_cache_has_files = settings.tectonic_cache_dir.is_dir() and any(settings.tectonic_cache_dir.iterdir())
    if tec_exists and tec_cache_has_files:
        checks.append(
            ReleaseCheckItem(
                check_key="env_latex_compiler",
                category="environment",
                title="Portable LaTeX Compiler (Tectonic) & Offline Bundle Cache",
                status="passed",
                details=f"Executable and cached packages found on {tec_exe}.",
            )
        )
    else:
        checks.append(
            ReleaseCheckItem(
                check_key="env_latex_compiler",
                category="environment",
                title="Portable LaTeX Compiler (Tectonic) & Offline Bundle Cache",
                status="blocked",
                details=f"tectonic_exists={tec_exists}, bundle_cached={tec_cache_has_files}; bundle warm-up required outside offline sandbox.",
            )
        )
        limitations.append("Tectonic LaTeX TeX bundle cache requires one-time warm-up outside TLS-restricted environments.")

    # 2. Database live & fresh checks
    fresh_cache = settings.latex_temp_dir if settings.latex_temp_dir else (vault.root_dir / "System" / "Restore_Staging")
    checks.append(_run_fresh_disposable_migration_check(fresh_cache))

    with db.connection() as conn:
        live_integ = str(conn.execute("PRAGMA integrity_check;").fetchone()[0]).lower()
        live_fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
        mig_row = conn.execute("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1;").fetchone()
        mig_ver = str(mig_row["version"]) if mig_row else "0000"
        latest_audit = conn.execute("SELECT status, critical_count, high_count FROM security_audit_runs ORDER BY id DESC LIMIT 1;").fetchone()
        latest_bkp = conn.execute("SELECT status, backup_id FROM backup_runs WHERE status = 'verified' ORDER BY id DESC LIMIT 1;").fetchone()
        latest_drill = conn.execute("SELECT status, id FROM restore_drills WHERE status IN ('staged_verified', 'activated') ORDER BY id DESC LIMIT 1;").fetchone()

    checks.append(
        ReleaseCheckItem(
            check_key="db_live_integrity",
            category="database",
            title="Live SQLite Integrity & Foreign Keys",
            status="passed" if (live_integ == "ok" and not live_fk) else "failed",
            details=f"migration={mig_ver}, integrity={live_integ}, fk_errors={len(live_fk)}",
        )
    )

    # 3. Frontend build artifact presence check
    dist_index = REPO_ROOT / "frontend" / "dist" / "index.html"
    checks.append(
        ReleaseCheckItem(
            check_key="frontend_dist_build",
            category="frontend",
            title="Frontend Production Build Output (dist/index.html)",
            status="passed" if dist_index.is_file() else "not_run",
            details=f"dist/index.html exists={dist_index.is_file()} (run `pnpm build` for final release artifact verification).",
        )
    )

    # 4. Security audit & backup/restore proof checks
    checks.append(
        ReleaseCheckItem(
            check_key="security_audit_latest",
            category="backend",
            title="Deterministic Security Audit Recorded",
            status=(
                "passed"
                if (latest_audit is not None and int(latest_audit["critical_count"]) == 0 and int(latest_audit["high_count"]) == 0)
                else ("not_run" if latest_audit is None else "failed")
            ),
            details=(
                f"Latest security audit: {latest_audit['status']} (critical={latest_audit['critical_count']}, high={latest_audit['high_count']})"
                if latest_audit is not None
                else "No security audit run recorded yet."
            ),
        )
    )
    checks.append(
        ReleaseCheckItem(
            check_key="backup_restore_verified",
            category="workflow",
            title="Verified Hot Backup & Isolated Restore Drill",
            status="passed" if (latest_bkp is not None and latest_drill is not None) else "not_run",
            details=(
                f"Verified backup={latest_bkp['backup_id']}; restore drill #{latest_drill['id']}={latest_drill['status']}"
                if (latest_bkp is not None and latest_drill is not None)
                else f"verified_backup={latest_bkp is not None}, verified_restore_drill={latest_drill is not None}"
            ),
        )
    )

    # 5. Honest Manual Gates
    checks.append(
        ReleaseCheckItem(
            check_key="manual_live_ats_and_push",
            category="manual_gate",
            title="Live Employer ATS Session & GitHub Push Outside Sandbox TLS",
            status="manual_verification_required",
            details="Automated suites verify local fixture workflows without hitting live employer portals; manual submission review & Windows Git push run interactively by the user.",
        )
    )
    limitations.extend(
        [
            "Pytest/Vitest execution results are verified via CLI test runners separately rather than recursively spawning pytest inside this HTTP handler.",
            "External live employer ATS submissions remain strictly human-gated by design.",
        ]
    )

    passed_c = sum(1 for c in checks if c.status == "passed")
    failed_c = sum(1 for c in checks if c.status == "failed")
    blocked_c = sum(1 for c in checks if c.status == "blocked")
    not_run_c = sum(1 for c in checks if c.status == "not_run")
    manual_c = sum(1 for c in checks if c.status == "manual_verification_required")

    if failed_c > 0:
        overall = "failed"
    elif blocked_c > 0 and passed_c < 4:
        overall = "blocked"
    elif blocked_c > 0 or not_run_c > 0 or manual_c > 0:
        overall = "passed_with_manual_notes"
    else:
        overall = "passed"

    now_iso = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO release_verification_runs (
                app_version, migration_version, overall_status,
                passed_count, failed_count, blocked_count, not_run_count, manual_required_count,
                checks_json, known_limitations_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                __version__,
                mig_ver,
                overall,
                passed_c,
                failed_c,
                blocked_c,
                not_run_c,
                manual_c,
                json.dumps([c.model_dump() for c in checks]),
                json.dumps(limitations),
                now_iso,
            ),
        )
        rid = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

    return ReleaseVerificationRunResponse(
        id=rid,
        app_version=__version__,
        migration_version=mig_ver,
        overall_status=overall,  # type: ignore[arg-type]
        passed_count=passed_c,
        failed_count=failed_c,
        blocked_count=blocked_c,
        not_run_count=not_run_c,
        manual_required_count=manual_c,
        checks=checks,
        known_limitations=limitations,
        created_at=now_iso,
    )


def get_latest_release_verification(db: DatabaseManager) -> ReleaseVerificationRunResponse | None:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM release_verification_runs ORDER BY id DESC LIMIT 1;").fetchone()
    if row is None:
        return None
    try:
        checks_raw = json.loads(row["checks_json"] or "[]")
    except json.JSONDecodeError:
        checks_raw = []
    return ReleaseVerificationRunResponse(
        id=int(row["id"]),
        app_version=str(row["app_version"]),
        migration_version=str(row["migration_version"]),
        overall_status=row["overall_status"],  # type: ignore[arg-type]
        passed_count=int(row["passed_count"]),
        failed_count=int(row["failed_count"]),
        blocked_count=int(row["blocked_count"]),
        not_run_count=int(row["not_run_count"]),
        manual_required_count=int(row["manual_required_count"]),
        checks=[ReleaseCheckItem(**c) for c in checks_raw if isinstance(c, dict)],
        known_limitations=decode_json_list(row["known_limitations_json"]),
        created_at=str(row["created_at"]),
    )


def get_system_hardening_workspace(db: DatabaseManager) -> SystemHardeningWorkspaceResponse:
    policy = backup_service.load_backup_policy(db)
    backups = backup_service.list_backups(db)
    last_ok = next((b.completed_at or b.created_at for b in backups if b.status == "verified"), None)
    return SystemHardeningWorkspaceResponse(
        backup_policy=policy,
        last_verified_backup_at=last_ok,
        scheduler_command=r"D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup",
        backups=backups,
        restore_drills=backup_service.list_restore_drills(db),
        exports=export_service.list_exports(db),
        latest_security_audit=security_audit_service.get_latest_security_audit(db),
        latest_release_verification=get_latest_release_verification(db),
    )
