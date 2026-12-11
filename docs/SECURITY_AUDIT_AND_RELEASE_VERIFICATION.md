# Security Audit & Release Verification Architecture (`P12.03`)

> **Scope:** Deterministic local configuration & static code security inspection (`security_audit_service.py`) and end-to-end release readiness reporter (`release_verification_service.py`) persisted in `security_audit_runs`, `security_audit_findings`, and `release_verification_runs`.

---

## 1. Local Security Audit (`sec_audit_v1.0`)

**Explicit Audit Boundary:**  
> *"Deterministic static code and local configuration inspection — NOT a dynamic penetration test and performs zero external network scans."*

Each audit run records `audit_version`, `status` (`completed` | `completed_with_findings`), severity counts (`critical`, `high`, `medium`, `low`, `informational`), and 10 verifiable checks:

| `finding_key` | What Is Inspected | Evidence Source |
| :--- | :--- | :--- |
| `local_host_and_http_auth_boundary` | Verifies API host is loopback (`127.0.0.1`/`localhost`) and discloses single-user local trust boundary without per-request auth | `Settings.jobos_api_host`, `Settings.cors_origins` |
| `cors_localhost_lock` | Verifies explicit localhost origins only (no wildcard `*`) with `allow_credentials=False` | `Settings.cors_origins`, `main.py` |
| `secret_masking_and_gitignore` | Verifies `.env` is in `.gitignore` and `SecretRedactingFilter` / `SecretStr` mask credentials | `.gitignore`, `config.py`, `logging.py` |
| `privacy_gate_and_cloud_pii_lock` | Confirms `gemini_require_approval_for_pii=True`, `gemini_allow_sensitive_data=False`, `gemini_disable_grounding=True` | `privacy_gate.py`, `config.py` |
| `vault_path_confinement_and_drive_policy` | Confirms `WorkspaceVaultManager.resolve_safe_path` usage and external `D:` vault placement in non-test environments | `vault.py`, `Settings.jobos_data_dir` |
| `sqlite_wal_fk_and_audit_triggers` | Queries live `PRAGMA journal_mode == 'wal'`, `PRAGMA foreign_keys == 1`, and immutable audit triggers count (`>= 10`) | Live SQLite connection pragmas & `sqlite_master` |
| `sql_parameterization_static_scan` | Scans `backend/app/services/*.py` for `conn.execute(f"...")` patterns and flags them `manual_review_needed` unless allowlist-backed | Static regex AST scan |
| `playwright_isolation_ssrf_and_manual_submit_guard` | Verifies presence & isolation invariants of P11.01–P11.03 SSRF guards, ephemeral contexts, single-use tokens, and manual submit locks | `form_analyzer_browser.py`, `autofill_browser_manager.py`, `submission_verification_service.py` |
| `dependency_lockfile_presence` | Verifies reproducible offline lockfiles (`backend/uv.lock`, `frontend/pnpm-lock.yaml`) exist | Repository root lockfiles |
| `latex_sanitization_and_error_envelopes` | Verifies P7.01 `--untrusted` / dangerous-directive TeX scanner and sanitized HTTP 500 error handlers | `latex_compiler_service.py`, `exceptions.py` |

---

## 2. Release Verification Reporter (`POST /api/v1/system/release-verification/run`)

Each check reports one of five explicit states — **`passed`**, **`failed`**, **`blocked`**, **`not_run`**, or **`manual_verification_required`** — never hiding unavailable tools or unrun steps:

1. `env_python_version`: Verifies CPython `3.13.*`.
2. `env_lockfiles`: Verifies `backend/uv.lock` and `frontend/pnpm-lock.yaml`.
3. `env_data_dir_headroom`: Verifies writable `JOBOS_DATA_DIR` with `>= 200 MiB` headroom.
4. `env_playwright_browser`: Runs read-only `probe_browser_availability(settings)` (never auto-downloads Chromium).
5. `env_latex_compiler`: Checks `tectonic.exe` and offline package bundle cache under `TECTONIC_CACHE_DIR` (reports `blocked` honestly when bundle warm-up has not been executed outside TLS sandbox).
6. `db_fresh_migration`: Creates a disposable SQLite DB in cache temp dir, applies all migrations `0001..0044`, and checks `WAL`, `integrity_check == 'ok'`, and `foreign_key_check == []`.
7. `db_live_integrity`: Checks live `job_os.db` migration head, `PRAGMA integrity_check`, and `PRAGMA foreign_key_check`.
8. `frontend_dist_build`: Checks `frontend/dist/index.html` build output presence.
9. `security_audit_latest`: Checks latest persisted `security_audit_runs` record has `critical_count == 0` and `high_count == 0`.
10. `backup_restore_verified`: Checks at least one `verified` `backup_runs` row and one `staged_verified` / `activated` `restore_drills` row exist.
11. `manual_live_ats_and_push`: Records `manual_verification_required` for live interactive employer ATS sessions and GitHub pushes outside TLS-proxied sandboxes.

Pytest and Vitest suites run via the CLI test runners (`uv run --offline --active pytest` and `pnpm test` / `pnpm build`) rather than recursively spawning subprocesses inside FastAPI HTTP handlers, and live user `D:\JobOS_Data\System\job_os.db` contains zero synthetic test fixtures.
