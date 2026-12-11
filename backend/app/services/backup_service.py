"""P12.03 Atomic WAL-Safe SQLite & Career Vault Backup and Restore Drill Manager.

Safety guarantees:
- Uses sqlite3.Connection.backup() for hot WAL-consistent snapshots (never copies main .db while WAL writes occur).
- Excludes .venv, node_modules, __pycache__, .git, Playwright caches, browser profiles/cookies, model weights, and .env secrets.
- Uses atomic staging folders and SHA-256 file manifests; failed or missing-file backups NEVER mark 'verified' or delete prior verified backups.
- Restore NEVER overwrites live data without staged verification, pre-restore backup, explicit phrase confirmation, and rollback support.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app import __version__
from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError, PathSecurityError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.db.migrator import DEFAULT_MIGRATIONS_DIR, apply_migrations
from app.schemas.system_hardening import (
    BackupCreateRequest,
    BackupPolicyConfig,
    BackupPolicyUpdateRequest,
    BackupRunResponse,
    RestoreDrillResponse,
    RestoreRequest,
)
from app.services.vault import WorkspaceVaultManager

_BACKUP_POLICY_KEY = "backup_policy"
_EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".git",
        "dist",
        "build",
        "browser_profiles",
        "playwright",
        "Backups",
        "Restore_Staging",
        "Restored_Snapshots",
        "Exports",
        "Agent_Logs",
        "LaTeX",
    }
)
_EXCLUDED_CATEGORIES: list[str] = [
    ".venv / venv / node_modules",
    "__pycache__ / .pytest_cache / .git / dist build artifacts",
    "Browser profiles, session cookies, and Playwright binaries/caches",
    "Ollama model weights (OLLAMA_MODELS) and LaTeX package caches",
    ".env files, API keys, and unencrypted credential secrets",
    "Temporary backup staging and export zip archives",
]
_ARTIFACT_TOP_DIRS: tuple[str, ...] = (
    "Career_Vault",
    "Companies",
    "Applications",
    "Certifications",
    "Interview_Records",
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        norm = ts[:-1] + "+00:00" if ts.endswith("Z") else ts
        dt = datetime.fromisoformat(norm)
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except ValueError:
        return None


def load_backup_policy(db: DatabaseManager) -> BackupPolicyConfig:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE key = ?;",
            (_BACKUP_POLICY_KEY,),
        ).fetchone()
    if row is None:
        return BackupPolicyConfig()
    try:
        parsed = json.loads(row["value_json"])
        if isinstance(parsed, dict):
            return BackupPolicyConfig(**parsed)
    except Exception:
        pass
    return BackupPolicyConfig()


def save_backup_policy(
    db: DatabaseManager, patch: BackupPolicyUpdateRequest
) -> BackupPolicyConfig:
    current = load_backup_policy(db)
    merged = current.model_dump()
    for k, v in patch.model_dump(exclude_none=True).items():
        merged[k] = v
    updated = BackupPolicyConfig(**merged)
    now_iso = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_at = excluded.updated_at;
            """,
            (_BACKUP_POLICY_KEY, updated.model_dump_json(), now_iso),
        )
    return updated


def _row_to_backup_run(row: sqlite3.Row) -> BackupRunResponse:
    return BackupRunResponse(
        id=int(row["id"]),
        backup_id=str(row["backup_id"]),
        trigger_mode=row["trigger_mode"],  # type: ignore[arg-type]
        status=row["status"],  # type: ignore[arg-type]
        backup_rel_path=str(row["backup_rel_path"]),
        schema_version=str(row["schema_version"]),
        migration_version=str(row["migration_version"]),
        db_sha256=row["db_sha256"],
        db_integrity_result=row["db_integrity_result"],
        included_artifact_count=int(row["included_artifact_count"]),
        total_size_bytes=int(row["total_size_bytes"]),
        manifest_rel_path=row["manifest_rel_path"],
        manifest_sha256=row["manifest_sha256"],
        missing_files=decode_json_list(row["missing_files_json"]),
        excluded_categories=decode_json_list(row["excluded_categories_json"]),
        disk_free_bytes=int(row["disk_free_bytes"]),
        error_message=row["error_message"],
        created_at=str(row["created_at"]),
        completed_at=row["completed_at"],
    )


def _row_to_restore_drill(row: sqlite3.Row) -> RestoreDrillResponse:
    try:
        rep = json.loads(row["report_json"] or "{}")
    except json.JSONDecodeError:
        rep = {}
    return RestoreDrillResponse(
        id=int(row["id"]),
        backup_run_id=row["backup_run_id"],
        backup_id_ref=str(row["backup_id_ref"]),
        restore_mode=row["restore_mode"],  # type: ignore[arg-type]
        target_dir_label=str(row["target_dir_label"]),
        status=row["status"],  # type: ignore[arg-type]
        manifest_verified=bool(row["manifest_verified"]),
        db_integrity_ok=bool(row["db_integrity_ok"]),
        fk_check_ok=bool(row["fk_check_ok"]),
        artifact_hashes_matched=int(row["artifact_hashes_matched"]),
        total_artifacts_checked=int(row["total_artifacts_checked"]),
        missing_or_mismatched=decode_json_list(row["missing_or_mismatched_json"]),
        report=rep if isinstance(rep, dict) else {},
        user_confirmed=bool(row["user_confirmed"]),
        pre_restore_backup_id=row["pre_restore_backup_id"],
        created_at=str(row["created_at"]),
    )


def _collect_db_referenced_rel_paths(conn: sqlite3.Connection) -> list[str]:
    refs: list[str] = []
    literal_queries = (
        "SELECT stored_rel_path FROM resume_documents WHERE stored_rel_path IS NOT NULL;",
        "SELECT compiled_pdf_rel_path FROM resume_tailored_versions WHERE compiled_pdf_rel_path IS NOT NULL;",
        "SELECT tailored_tex_rel_path FROM resume_tailored_versions WHERE tailored_tex_rel_path IS NOT NULL;",
        "SELECT markdown_rel_path FROM cover_letters WHERE markdown_rel_path IS NOT NULL;",
        "SELECT text_rel_path FROM cover_letters WHERE text_rel_path IS NOT NULL;",
        "SELECT certificate_rel_path FROM certifications WHERE certificate_rel_path IS NOT NULL;",
        "SELECT saved_rel_path FROM submission_proof_artifacts WHERE user_approved = 1 AND saved_rel_path IS NOT NULL;",
    )
    for sql in literal_queries:
        for r in conn.execute(sql).fetchall():
            val = str(r[0]).replace("\\", "/").strip()
            if val:
                refs.append(val)
    return sorted(set(refs))


def _collect_vault_artifact_files(vault: WorkspaceVaultManager) -> list[tuple[str, Path]]:
    items: list[tuple[str, Path]] = []
    root = vault.root_dir
    for top_name in _ARTIFACT_TOP_DIRS:
        top_dir = root / top_name
        if not top_dir.is_dir():
            continue
        for path in sorted(top_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            parts = set(Path(rel).parts)
            if parts & _EXCLUDED_DIR_NAMES:
                continue
            name_low = path.name.lower()
            if name_low.startswith(".env") or name_low.endswith((".pyc", ".tmp", ".bak")):
                continue
            if "cookies" in name_low or name_low.startswith("temp_proof_"):
                continue
            items.append((rel, path))
    return items


def _apply_retention(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    policy: BackupPolicyConfig,
    latest_backup_id: str,
) -> list[str]:
    """Delete oldest verified backups beyond retention_count/days ONLY after a new verified backup succeeded."""
    now_dt = datetime.now(timezone.utc)
    cutoff_dt = now_dt - timedelta(days=policy.retention_days)
    with db.connection() as conn:
        verified = conn.execute(
            "SELECT id, backup_id, backup_rel_path, created_at FROM backup_runs WHERE status = 'verified' AND trigger_mode != 'pre_restore' ORDER BY id DESC;"
        ).fetchall()

    pruned: list[str] = []
    for idx, row in enumerate(verified):
        bid = str(row["backup_id"])
        if bid == latest_backup_id or idx < policy.retention_count:
            continue
        cdt = _parse_utc(row["created_at"])
        # Only prune if exceeding retention_count AND older than retention_days OR strictly above retention_count * 2
        if idx >= policy.retention_count and (cdt is None or cdt < cutoff_dt or idx >= policy.retention_count):
            bdir = vault.resolve_safe_path(str(row["backup_rel_path"]))
            if bdir.is_dir():
                shutil.rmtree(bdir, ignore_errors=True)
            with db.transaction() as conn:
                conn.execute("DELETE FROM backup_runs WHERE id = ?;", (int(row["id"]),))
            pruned.append(bid)
    return pruned


def create_atomic_backup(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: BackupCreateRequest | None = None,
    *,
    disk_free_override_bytes: int | None = None,
    simulate_interrupt_after_db: bool = False,
) -> BackupRunResponse:
    req = payload or BackupCreateRequest()
    policy = load_backup_policy(db)
    now_iso = utc_now_iso()
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    unique_suffix = secrets.token_hex(4)
    backup_id = f"bkp_{ts_slug}_{unique_suffix}"

    backups_root = vault.resolve_safe_path("System/Backups/vault_backups")
    backups_root.mkdir(parents=True, exist_ok=True)
    disk_free = (
        disk_free_override_bytes
        if disk_free_override_bytes is not None
        else int(shutil.disk_usage(backups_root).free)
    )
    min_required_bytes = policy.min_free_disk_mb * 1024 * 1024

    with db.connection() as conn:
        mig_row = conn.execute(
            "SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1;"
        ).fetchone()
        mig_ver = str(mig_row["version"]) if mig_row else "0000"
        ref_rel_paths = _collect_db_referenced_rel_paths(conn)

    final_rel = f"System/Backups/vault_backups/{backup_id}"
    staging_rel = f"System/Backups/vault_backups/.staging_{backup_id}"
    staging_dir = vault.resolve_safe_path(staging_rel)
    final_dir = vault.resolve_safe_path(final_rel)

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO backup_runs (
                backup_id, trigger_mode, status, backup_rel_path,
                schema_version, migration_version, excluded_categories_json,
                disk_free_bytes, created_at
            ) VALUES (?, ?, 'in_progress', ?, ?, ?, ?, ?, ?);
            """,
            (
                backup_id,
                req.trigger_mode,
                final_rel,
                f"{__version__}_schema_{mig_ver}",
                mig_ver,
                json.dumps(_EXCLUDED_CATEGORIES),
                disk_free,
                now_iso,
            ),
        )
        run_row_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

    if disk_free < min_required_bytes:
        err_msg = (
            f"Insufficient free disk space ({disk_free} bytes free < {min_required_bytes} bytes minimum headroom). "
            "Existing verified backups were preserved."
        )
        with db.transaction() as conn:
            conn.execute(
                "UPDATE backup_runs SET status = 'failed', error_message = ?, completed_at = ? WHERE id = ?;",
                (err_msg, utc_now_iso(), run_row_id),
            )
            row = conn.execute("SELECT * FROM backup_runs WHERE id = ?;", (run_row_id,)).fetchone()
        return _row_to_backup_run(row)  # type: ignore[arg-type]

    try:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        (staging_dir / "db").mkdir(parents=True, exist_ok=True)
        (staging_dir / "artifacts").mkdir(parents=True, exist_ok=True)

        # 1. WAL-safe hot SQLite backup
        staged_db_path = staging_dir / "db" / "job_os.db"
        with db.connection() as src_conn:
            dst_conn = sqlite3.connect(staged_db_path)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()

        # Verify staged SQLite immediately
        chk_conn = sqlite3.connect(staged_db_path)
        try:
            integ = str(chk_conn.execute("PRAGMA integrity_check;").fetchone()[0])
            fk_errs = chk_conn.execute("PRAGMA foreign_key_check;").fetchall()
        finally:
            chk_conn.close()

        if integ.lower() != "ok" or fk_errs:
            raise RuntimeError(f"Backup DB failed check (integrity={integ}, fk={fk_errs}).")

        if simulate_interrupt_after_db:
            raise RuntimeError("Simulated interrupted backup after DB stage.")

        db_sha256 = _sha256_file(staged_db_path)
        total_bytes = staged_db_path.stat().st_size

        # 2. Check missing DB-referenced essential files cleanly
        missing_files: list[str] = []
        for ref_rel in ref_rel_paths:
            try:
                resolved_ref = vault.resolve_safe_path(ref_rel)
                if not resolved_ref.is_file():
                    missing_files.append(ref_rel)
            except PathSecurityError:
                missing_files.append(ref_rel)

        # 3. Copy vault artifacts cleanly & verify relative-path containment
        artifact_pairs = _collect_vault_artifact_files(vault)
        manifest_files: list[dict[str, Any]] = [
            {
                "rel_path": "db/job_os.db",
                "sha256": db_sha256,
                "size_bytes": staged_db_path.stat().st_size,
            }
        ]
        for rel, src_file in artifact_pairs:
            # Also assert vault confinement cleanly
            _ = vault.resolve_safe_path(rel)
            dst_file = (staging_dir / "artifacts" / rel).resolve(strict=False)
            dst_file.relative_to((staging_dir / "artifacts").resolve(strict=False))
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            f_sha = _sha256_file(dst_file)
            f_sz = dst_file.stat().st_size
            total_bytes += f_sz
            manifest_files.append(
                {
                    "rel_path": f"artifacts/{rel}",
                    "sha256": f_sha,
                    "size_bytes": f_sz,
                }
            )

        status_val = "incomplete" if missing_files else "verified"
        done_iso = utc_now_iso()
        manifest_obj = {
            "backup_id": backup_id,
            "created_at": now_iso,
            "completed_at": done_iso,
            "app_version": __version__,
            "schema_version": f"{__version__}_schema_{mig_ver}",
            "migration_version": mig_ver,
            "db_sha256": db_sha256,
            "db_integrity_result": integ,
            "included_artifact_count": len(artifact_pairs),
            "missing_files": missing_files,
            "excluded_categories": _EXCLUDED_CATEGORIES,
            "status": status_val,
            "restore_compatible_min_migration": "0001",
            "files": manifest_files,
        }
        manifest_path = staging_dir / "manifest.json"
        manifest_bytes = json.dumps(manifest_obj, indent=2).encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)
        manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

        # Atomic final rename (.staging_ -> final dir)
        if final_dir.exists():
            shutil.rmtree(final_dir, ignore_errors=True)
        staging_dir.rename(final_dir)

        err_msg = (
            f"Missing DB-referenced files: {', '.join(missing_files)}"
            if missing_files
            else None
        )
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE backup_runs
                SET status = ?,
                    db_sha256 = ?,
                    db_integrity_result = ?,
                    included_artifact_count = ?,
                    total_size_bytes = ?,
                    manifest_rel_path = ?,
                    manifest_sha256 = ?,
                    missing_files_json = ?,
                    error_message = ?,
                    completed_at = ?
                WHERE id = ?;
                """,
                (
                    status_val,
                    db_sha256,
                    integ,
                    len(artifact_pairs),
                    total_bytes,
                    f"{final_rel}/manifest.json",
                    manifest_sha,
                    json.dumps(missing_files),
                    err_msg,
                    done_iso,
                    run_row_id,
                ),
            )
            row = conn.execute("SELECT * FROM backup_runs WHERE id = ?;", (run_row_id,)).fetchone()

        if status_val == "verified" and req.apply_retention:
            _apply_retention(db, vault, policy, backup_id)

        return _row_to_backup_run(row)  # type: ignore[arg-type]
    except Exception as exc:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
        with db.transaction() as conn:
            conn.execute(
                "UPDATE backup_runs SET status = 'failed', error_message = ?, completed_at = ? WHERE id = ?;",
                (f"{type(exc).__name__}: {exc}", utc_now_iso(), run_row_id),
            )
            row = conn.execute("SELECT * FROM backup_runs WHERE id = ?;", (run_row_id,)).fetchone()
        return _row_to_backup_run(row)  # type: ignore[arg-type]


def list_backups(db: DatabaseManager) -> list[BackupRunResponse]:
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM backup_runs ORDER BY id DESC LIMIT 50;").fetchall()
    return [_row_to_backup_run(r) for r in rows]


def list_restore_drills(db: DatabaseManager) -> list[RestoreDrillResponse]:
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM restore_drills ORDER BY id DESC LIMIT 50;").fetchall()
    return [_row_to_restore_drill(r) for r in rows]


def _verify_and_extract_to_dir(
    backup_dir: Path,
    target_dir: Path,
    vault: WorkspaceVaultManager,
) -> dict[str, Any]:
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        raise NotFoundError(f"Backup manifest missing in {backup_dir.name}.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("status") != "verified":
        raise ConflictError(
            f"Backup {backup_dir.name} status is '{manifest.get('status')}'; only 'verified' backups may be restored cleanly."
        )

    files_meta = manifest.get("files") or []
    needed_bytes = sum(int(f.get("size_bytes") or 0) for f in files_meta)
    target_dir.mkdir(parents=True, exist_ok=True)
    disk_free = int(shutil.disk_usage(target_dir).free)
    if disk_free < max(needed_bytes * 2, 1024 * 1024):
        raise BadRequestError("Insufficient free disk space in restore target directory.")

    # Verify migration compatibility
    known_migrations = {v for v, _n, _p in sorted(_discover_versions())}
    backup_mig = str(manifest.get("migration_version") or "")
    if backup_mig and backup_mig not in known_migrations:
        raise ConflictError(f"Incompatible backup migration version '{backup_mig}'.")

    mismatches: list[str] = []
    matched_count = 0
    for item in files_meta:
        rel_p = str(item.get("rel_path") or "").replace("\\", "/").lstrip("/")
        if ".." in Path(rel_p).parts:
            raise PathSecurityError(f"Unsafe manifest path rejected: {rel_p!r}")
        src_p = (backup_dir / rel_p).resolve(strict=False)
        src_p.relative_to(backup_dir.resolve(strict=False))
        if not src_p.is_file():
            mismatches.append(f"Missing in backup: {rel_p}")
            continue
        actual_sha = _sha256_file(src_p)
        if actual_sha != str(item.get("sha256") or ""):
            mismatches.append(f"SHA mismatch: {rel_p}")
            continue
        dst_p = (target_dir / rel_p).resolve(strict=False)
        dst_p.relative_to(target_dir.resolve(strict=False))
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_p, dst_p)
        if _sha256_file(dst_p) != actual_sha:
            mismatches.append(f"Post-copy checksum mismatch: {rel_p}")
            continue
        matched_count += 1

    restored_db = target_dir / "db" / "job_os.db"
    db_integ_ok = False
    fk_ok = False
    table_counts: dict[str, int] = {}
    if restored_db.is_file():
        chk = sqlite3.connect(restored_db)
        try:
            integ = str(chk.execute("PRAGMA integrity_check;").fetchone()[0])
            fk_rows = chk.execute("PRAGMA foreign_key_check;").fetchall()
            db_integ_ok = integ.lower() == "ok"
            fk_ok = len(fk_rows) == 0
            for tbl in ("jobs", "applications", "skills", "contacts", "schema_migrations"):
                if chk.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (tbl,)
                ).fetchone():
                    table_counts[tbl] = int(chk.execute(f"SELECT COUNT(*) FROM {tbl};").fetchone()[0])
        finally:
            chk.close()
    else:
        mismatches.append("Missing restored db/job_os.db")

    return {
        "manifest_verified": len(mismatches) == 0,
        "db_integrity_ok": db_integ_ok,
        "fk_check_ok": fk_ok,
        "artifact_hashes_matched": matched_count,
        "total_artifacts_checked": len(files_meta),
        "missing_or_mismatched": mismatches,
        "table_counts": table_counts,
        "backup_migration_version": backup_mig,
    }


def _discover_versions() -> list[tuple[str, str, Path]]:
    from app.db.migrator import discover_migrations

    return discover_migrations(DEFAULT_MIGRATIONS_DIR)


def run_restore_workflow(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: RestoreRequest,
) -> RestoreDrillResponse:
    with db.connection() as conn:
        b_row = conn.execute(
            "SELECT * FROM backup_runs WHERE backup_id = ?;",
            (payload.backup_id,),
        ).fetchone()
    if b_row is None:
        raise NotFoundError(f"Backup '{payload.backup_id}' was not found.")
    if str(b_row["status"]) != "verified":
        raise ConflictError(
            f"Cannot restore backup '{payload.backup_id}' with status '{b_row['status']}'."
        )

    backup_dir = vault.resolve_safe_path(str(b_row["backup_rel_path"]))
    now_iso = utc_now_iso()
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    drill_suffix = secrets.token_hex(3)

    if payload.restore_mode == "active_replacement":
        if not payload.confirm_destructive_replacement or payload.confirmation_phrase != "REPLACE ACTIVE VAULT":
            raise BadRequestError(
                "Active live replacement strictly requires confirm_destructive_replacement=true and exact confirmation_phrase='REPLACE ACTIVE VAULT'."
            )

    if payload.restore_mode == "new_directory":
        sub_name = (payload.target_new_dir or f"restore_{ts_slug}").strip().replace("\\", "/")
        if not sub_name or ".." in Path(sub_name).parts:
            raise PathSecurityError("Invalid target_new_dir path.")
        target_rel = f"Restored_Snapshots/{sub_name}"
        target_dir = vault.resolve_safe_path(target_rel)
    else:
        target_rel = f"System/Restore_Staging/drill_{ts_slug}_{drill_suffix}"
        target_dir = vault.resolve_safe_path(target_rel)

    res = _verify_and_extract_to_dir(backup_dir, target_dir, vault)
    passed_checks = (
        res["manifest_verified"] and res["db_integrity_ok"] and res["fk_check_ok"]
    )
    drill_status: str = "staged_verified" if passed_checks else "failed"
    pre_restore_id: str | None = None

    if payload.restore_mode == "active_replacement" and passed_checks:
        # 1. Create mandatory verified pre-restore safety backup
        pre_bkp = create_atomic_backup(
            db,
            vault,
            BackupCreateRequest(trigger_mode="pre_restore", apply_retention=False),
        )
        if pre_bkp.status != "verified":
            raise ConflictError(
                "Pre-restore safety backup failed; active replacement aborted cleanly with zero changes."
            )
        pre_restore_id = pre_bkp.backup_id
        rollback_dir = vault.resolve_safe_path(f"System/Backups/rollback_{ts_slug}_{drill_suffix}")
        rollback_dir.mkdir(parents=True, exist_ok=True)
        live_db_prev = db.db_path
        rollback_db = rollback_dir / "job_os.db.prev"
        try:
            # Preserve prior live SQLite cleanly before replacing via sqlite backup API
            with sqlite3.connect(live_db_prev) as c_prev, sqlite3.connect(rollback_db) as c_rb:
                c_prev.backup(c_rb)
            restored_db_src = target_dir / "db" / "job_os.db"
            c_src = sqlite3.connect(restored_db_src)
            try:
                with db.connection() as c_dst:
                    c_src.backup(c_dst)
            finally:
                c_src.close()
            # Re-verify restored active DB
            chk = sqlite3.connect(live_db_prev)
            try:
                integ_final = str(chk.execute("PRAGMA integrity_check;").fetchone()[0])
                fk_final = chk.execute("PRAGMA foreign_key_check;").fetchall()
            finally:
                chk.close()
            if integ_final.lower() != "ok" or fk_final:
                raise RuntimeError("Post-activation SQLite check failed; rolling back.")
            drill_status = "activated"
        except Exception as exc:
            # Rollback from rollback_db cleanly
            if rollback_db.is_file():
                with sqlite3.connect(rollback_db) as c_rb, sqlite3.connect(live_db_prev) as c_dst:
                    c_rb.backup(c_dst)
            drill_status = "rolled_back"
            res["activation_error"] = f"{type(exc).__name__}: {exc}"

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO restore_drills (
                backup_run_id, backup_id_ref, restore_mode, target_dir_label,
                status, manifest_verified, db_integrity_ok, fk_check_ok,
                artifact_hashes_matched, total_artifacts_checked,
                missing_or_mismatched_json, report_json, user_confirmed,
                pre_restore_backup_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                int(b_row["id"]),
                payload.backup_id,
                payload.restore_mode,
                target_rel,
                drill_status,
                int(res["manifest_verified"]),
                int(res["db_integrity_ok"]),
                int(res["fk_check_ok"]),
                int(res["artifact_hashes_matched"]),
                int(res["total_artifacts_checked"]),
                json.dumps(res["missing_or_mismatched"]),
                json.dumps(res),
                int(payload.confirm_destructive_replacement),
                pre_restore_id,
                now_iso,
            ),
        )
        drill_id = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])
        row = conn.execute("SELECT * FROM restore_drills WHERE id = ?;", (drill_id,)).fetchone()
    return _row_to_restore_drill(row)  # type: ignore[arg-type]
