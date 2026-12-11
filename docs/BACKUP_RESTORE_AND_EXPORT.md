# Backups, Restore Drills & Portable Data Export (`P12.03`)

> **Scope:** Authoritative specification and runbook for atomic WAL-safe SQLite + Career Vault backups, verified restore drills, scheduled local CLI execution, and formula-safe CSV/JSON data exports in JOB OS (`0044_backups_exports_and_hardening.sql`).

---

## 1. Non-Negotiable Recovery & Privacy Rules

1. **Zero C: Bloat:** Backups (`D:\JobOS_Data\System\Backups\vault_backups\`), restore staging (`D:\JobOS_Data\System\Restore_Staging\`, `D:\JobOS_Data\Restored_Snapshots\`), and exports (`D:\JobOS_Data\Applications\Exports\`) reside strictly on `D:\JobOS_Data\` (never on `C:`).
2. **WAL-Safe Hot Snapshot:** Live SQLite copies NEVER blindly copy `.db` alongside `.db-wal`/`.db-shm`. `backup_service.py` uses Python stdlib `sqlite3.Connection.backup()` via `db.connection()` and verifies `PRAGMA integrity_check == 'ok'` + `PRAGMA foreign_key_check == []` on the staged snapshot before finalizing.
3. **Atomic Staging & Prior Backup Protection:**
   - Every run writes into `.staging_<backup_id>` first, computes file sizes and SHA-256 checksums into `manifest.json`, checks free disk headroom (`min_free_disk_mb`), and verifies every DB-referenced artifact (`resume_documents`, `resume_tailored_versions`, `cover_letters`, `certifications`, `approved submission_proof_artifacts`).
   - Failed, disk-shortage (`status='failed'`), or missing-artifact (`status='incomplete'`) runs **never** acquire `status='verified'` and **never** trigger retention deletion of prior verified backups.
4. **Excluded Ephemeral/Secret Categories:** `.venv`, `node_modules`, `__pycache__`, `.git`, Playwright browser caches, `cookies*` files, `temp_proof_*` staging PNGs, `.env` secrets, and `.staging_*` directories are excluded cleanly from vault backup trees.
5. **Non-Overwriting Safe Restore Drills:**
   - `staging_drill`: Extracts to `System/Restore_Staging/drill_<timestamp>_<suffix>/`, checks every SHA-256 against `manifest.json`, runs `PRAGMA integrity_check` + `PRAGMA foreign_key_check`, and counts key tables without modifying live data.
   - `new_directory`: Extracts & verifies into `Restored_Snapshots/<target_new_dir>/` for side-by-side manual inspection.
   - `active_replacement`: Requires `confirm_destructive_replacement=true` **and** exact phrase `"REPLACE ACTIVE VAULT"`, runs verified `pre_restore` safety backup first, snapshots live DB to `System/Backups/rollback_<timestamp>_<suffix>/job_os.db.prev`, restores via `sqlite3.Connection.backup()`, re-checks integrity/FKs, and automatically rolls back on failure.
6. **Data Exports Are Non-Recoverable:** CSV bundles (`.zip`) and `.json` exports exclude resume PDF/`.tex` files, certification files, proof images, API keys, and browser artifacts by design and include an explicit `non_recoverable_notice`.

---

## 2. Automated Local Backup Command (`cli_backup.py`)

JOB OS never creates OS scheduled tasks silently. Users may run backups manually or attach an explicit Windows Task Scheduler trigger to:

```powershell
D:\JobOS\.venv\Scripts\python.exe -m app.cli_backup
```

Wait/working directory: `D:\JobOS\backend` (`D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup`).  
The CLI runs `create_atomic_backup(..., BackupCreateRequest(trigger_mode="cli_scheduled", apply_retention=True))`, enforces disk headroom & retention (`retention_count`, `retention_days`, `min_free_disk_mb` via `settings`), and exits `0` only if `status == "verified"`.

---

## 3. CSV Formula Injection & Export PII Gate (`export_service.py`)

- **12 Supported Entity Groups:** `profile_and_education`, `skills_and_evidence`, `companies_and_jobs`, `applications_and_history`, `follow_ups`, `contacts_and_interactions`, `resume_metadata`, `learning_and_assessments`, `mock_interviews`, `project_deep_dives`, `outreach_drafts`, `submission_verifications`.
- **CSV Formula Neutralization (`sanitize_csv_cell`):** Any string beginning (after optional whitespace/control characters) with `=`, `+`, `-`, `@`, `\t`, or `\r` is prefixed with `'` so Excel / LibreOffice Calc cannot evaluate exported cells as spreadsheet formulas.
- **Explicit PII & Export Confirmation:**
  - `preview_only=true` returns table counts, `pii_warning`, `non_recoverable_notice`, and excluded categories without writing files.
  - Materialized export requires `confirm_pii_export=true`; contact `email`/`phone` and private notes remain redacted (`None`) unless `include_private_notes=true` is explicitly selected.
  - CSV bundles write one `.csv` per selected entity table plus `export_manifest.json` inside a `.zip`; JSON exports include per-entity SHA-256 checksums and export metadata.

---

## 4. API & UI Integration

- Router prefix: `/api/v1/system` ([`system_hardening.py`](../backend/app/api/v1/system_hardening.py)):
  - `GET /workspace`
  - `PATCH /backups/policy`
  - `POST /backups/run`
  - `POST /backups/restore`
  - `POST /exports/run`
  - `GET /exports/{export_id}/download`
- UI page: `/backups` ([`BackupsPage.tsx`](../frontend/src/pages/BackupsPage.tsx)), featuring Backup Policy controls, verified backup & restore drill history, isolated Restore Drill runner (`staging_drill` / `new_directory` / guarded `active_replacement`), Export preview & PII-confirmed CSV/JSON downloader, Security Audit viewer, and Release Verification runner.
