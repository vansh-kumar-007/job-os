# JOB OS — Final Operational Readiness & Handover Guide

> **Audit Date:** 2026-12-11 · **Release Baseline:** `v0.1.0` (`main` @ `450f42a`, `0` commits ahead/behind `origin/main`, `54` Phase 0–12 commits verified, `44` SQLite migrations applied).

---

## 1. Application Startup, Access & Safe Shutdown

### Required Python Environment (Important Audit Finding)
Two virtual environments currently exist:
- **Authoritative Backend Environment (Use This):** `D:\JobOS\backend\.venv\Scripts\python.exe` — contains all 30 locked dependencies (`fastapi 0.165.0`, `uvicorn 0.55.0`, `playwright 1.65.3`, `pypdf`, `pyspellchecker`, `pytest`).
- **Legacy Root Environment:** `D:\JobOS\.venv\Scripts\python.exe` — leftover from `P1.01`; has `fastapi`/`uvicorn` **but is missing `playwright`**. Do not activate `D:\JobOS\.venv` when starting the full application. *(Note: `README.md` still references `D:\JobOS\.venv` and an older post-Phase 1 limitations block.)*

### Start Commands (Two Terminals)
1. **Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**
   ```powershell
   Set-Location D:\JobOS\backend
   D:\JobOS\backend\.venv\Scripts\Activate.ps1
   uvicorn app.main:app --app-dir D:\JobOS\backend --host 127.0.0.1 --port 8000
   ```
2. **Terminal 2 — React + Vite Frontend (`http://127.0.0.1:5173`):**
   ```powershell
   pnpm --dir D:\JobOS\frontend dev
   ```
1. **Open in Browser:** **`http://127.0.0.1:5173`** (`vite.config.ts` proxies `/api/*` to `http://127.0.0.1:8000`). The Overview (`/`) page includes a collapsible, database-driven **Getting Started with JOB OS** checklist linking directly to each setup step; see [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) for a walkthrough.
4. **Verify Health (`GET /api/v1/health`):**
   ```powershell
   Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
   ```
   Expected healthy values: `status = "ok"`, `database.connected = true`, `database.journal_mode = "wal"`, `database.foreign_keys_enabled = true`, `database.migrations_applied = 44`.
5. **Safe Shutdown:** Press **`Ctrl+C`** in both Terminal 2 (Vite) and Terminal 1 (Uvicorn). Wait for `JOB OS backend shutting down` so SQLite WAL checkpoints close cleanly; never force-kill `python.exe` mid-backup/migration.

---

## 2. Environment, Storage Layout & Tool Paths

| Component | Verified Path / Setting | Status |
| :--- | :--- | :--- |
| **Git Repository** | `D:\JobOS` | Clean tracked tree (`450f42a`) |
| **Personal Vault & SQLite DB** | `D:\JobOS_Data` (`D:\JobOS_Data\System\job_os.db`) | `62.99 GB` free on `D:`, `44` migrations, `0` user rows |
| **Offline Caches (`UV`, `pnpm`, `Playwright`)** | `E:\JobOS_Cache\{uv,pnpm,playwright}` | `75.09 GB` free on `E:` |
| **LaTeX Cache & Temp Workspace** | `E:\JobOS_Cache\tectonic`, `E:\JobOS_Cache\latex_tmp` | Configured as `Settings` defaults (`tectonic` bundle uncached) |
| **Portable LaTeX Binary** | `E:\JobOS_Tools\Tectonic\tectonic.exe` | Installed (`Tectonic 0.17.0`), `C:` cache clean |
| **Poppler Utilities (`pdftoppm`, `pdftotext`)** | `E:\Win_Softwares\poppler-26.02.0\Library\bin\` | Found automatically by `resume_parser.py` |
| **Ollama Models Directory** | `E:\JobOS_Models` | Exists (`0` files; Ollama executable not installed) |
| **System Partition (`C:`)** | Protected against caches/models | **`3.18–3.21 GB` free** — keep heavy installs off `C:` |

### Active `D:\JobOS\.env` Configuration Audit
- **Configured Keys Present:** `GEMINI_API_KEY`, `GITHUB_TOKEN`, `HIMALAYAS_API_KEY` (`GITHUB_USERNAME=vansh-kumar-007`).
- **Unset / Disabled Optional Keys:** `THE_MUSE_API_KEY` (empty; Cloudflare 403 blocked), `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` (empty), `OLLAMA_DEFAULT_MODEL` (empty).
- **Guardrails Active:** `JOBOS_AI_DEFAULT_PROVIDER=ollama`, `GEMINI_DEFAULT_MODEL=gemini-3.5-flash-lite`, `GEMINI_ALLOW_SENSITIVE_DATA=false`, `GEMINI_REQUIRE_APPROVAL_FOR_PII=true`, `GEMINI_DISABLE_GROUNDING=true`, `JOBOS_AUTOMATION_MODE=approval_gated`.
- **Minor Config Note:** `TECTONIC_CACHE_DIR` and `LATEX_TEMP_DIR` are unset in Windows User Environment (`HKCU\Environment`) and omitted in `.env`, though Python `Settings` safely defaults them to `E:\JobOS_Cache\tectonic` and `E:\JobOS_Cache\latex_tmp`. Set them explicitly in `.env` or PowerShell before running `tectonic.exe` directly by hand.

---

## 3. Backup, Restore & Windows Task Scheduler

### Verified Backup Command
- **Command:** `D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup`
- **Working Directory (`Start in`):** `D:\JobOS\backend`
- **Output Location:** `D:\JobOS_Data\System\Backups\vault_backups\bkp_<UTC_TS>_<hex>\`
- **Verification & Manifest:** Uses hot WAL-safe `sqlite3.Connection.backup()`, verifies `PRAGMA integrity_check == "ok"` and `PRAGMA foreign_key_check == []`, checks all DB-referenced artifact paths exist, and writes `manifest.json` with SHA-256 hashes for every file. Failed or incomplete runs never overwrite or trigger pruning of verified backups.
- **Default Retention Policy (`BackupPolicyConfig`):** `frequency = "daily"`, `retention_count = 5`, `retention_days = 30`, `min_free_disk_mb = 100` (configurable under **Backups (`/backups`)** -> `PATCH /api/v1/system/backups/policy`).

### Safe Restore & Rollback Safeguards
1. **Isolated Staging Drill (`staging_drill`):** Extracts to `D:\JobOS_Data\System\Restore_Staging\drill_<ts>_<hex>\` and verifies manifest + SQLite hashes/integrity/FKs without touching live data.
2. **Safe Copy Restore (`new_directory`):** Extracts and verifies a chosen backup into `D:\JobOS_Data\Restored_Snapshots\<target_new_dir>\` for inspection or manual recovery.
3. **Guarded Live Replacement (`active_replacement`):** Never runs accidentally — requires `confirm_destructive_replacement=true` **and** exact phrase `"REPLACE ACTIVE VAULT"`, runs a verified `pre_restore` backup first, snapshots the current DB to `System\Backups\rollback_<ts>_<hex>\job_os.db.prev`, restores via `sqlite3.Connection.backup()`, re-checks integrity/FKs, and rolls back automatically on failure.
4. **Live Audit Run Completed:** Verified live backup **`bkp_20261211T114900Z_675055b3`** (`db_sha256: 01018f42...ebfac238`, `total_size_bytes: 1769472`) and staged restore drill **`drill_20261211T114911Z_804b53`** (`status: "staged_verified"`, `manifest_verified: true`, `db_integrity_ok: true`, `fk_check_ok: true`).

### Windows Task Scheduler Setup (Manual User Step — Not Auto-Created)
Run in **Task Scheduler (`taskschd.msc`) -> Create Basic Task / Create Task** (or run `schtasks.exe` manually in PowerShell):
- **Trigger:** Daily (or Weekly) at a chosen time when the PC is awake (check *"Run task as soon as possible after a scheduled start is missed"*).
- **Action:** Start a program
  - **Program/script:** `D:\JobOS\backend\.venv\Scripts\python.exe`
  - **Add arguments:** `-m app.cli_backup`
  - **Start in:** `D:\JobOS\backend`

Equivalent manual command (do **not** add `/RL HIGHEST` unless needed):
```powershell
schtasks /Create /TN "JobOS_Daily_Backup" /SC DAILY /ST 22:30 /TR "cmd /c cd /d D:\JobOS\backend && D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup"
```

---

## 4. First-Use Onboarding Checklist (`D:\JobOS_Data` Is Clean & Ready)

> Legend: **[Essential]** needed for core daily workflow · **[Recommended]** unlocks tailoring/discovery · **[Optional]** deeper prep/analytics.

1. **[Essential] Candidate Profile (`/profile`):** Fill identity, graduation batch, branch, university, CGPA/scale, backlogs, work authorization, target roles, and relocation preferences (`PUT /api/v1/profile`).
2. **[Essential] Education & Certifications (`/profile`, `/certifications`):** Add degree records cleanly (preventing invalid dates) and log completed certifications with free/paid classification and proof files if owned.
3. **[Essential] Skills Matrix & Evidence (`/skills`):** Record honest `L0`–`L5` skills (`L0` stay unpromoted until evidenced) and attach concrete skill evidence.
4. **[Essential for Tailoring] Master Resume Upload (`/resumes`) + LaTeX Check:** Upload your original `.pdf` and `.tex` pair on **Resume Vault**, review extracted resume facts (`POST /resumes/facts/{id}/review`), and keep originals unmodified.
5. **[Recommended] GitHub Portfolio Discovery & Static Analysis (`/projects`):** Run repository discovery (`vansh-kumar-007`), select repositories to shallow-clone (`depth=1`), run static analysis (`POST /github/repositories/{id}/analyze`), review README checks, confirm skill links, and save ownership notes.
6. **[Essential] Job Discovery & Manual Import (`/jobs`):** Import your first real target roles via manual URL/JD paste (`P2.03`), registered Greenhouse/Lever/Ashby boards (`P4.01`), Remotive/Himalayas/Jobicy feeds (`P4.02`), or Bulk CSV (`P4.03`), then run deduplication (`P4.04`) and review Eligibility (`P2.06`), Requirements (`P2.05`), and Fit Score (`P2.07`) on `/jobs/:jobId`.
7. **[Optional] Company Workspace & Research (`/companies`, `/research`):** Add companies (auto-creates `D:\JobOS_Data\Companies\<Slug>\`) and fetch source-cited public claims marked `Verified` / `Likely` / `Unverified`.
8. **[Essential when applying] Job-Specific Resume & Cover Letter (`/jobs/:jobId`):** Run Resume Intelligence (`P7.02`), draft evidence-backed LaTeX changes (`P7.03`), review/approve each proposed bullet change individually, compile inside isolated `E:` storage, and optionally generate a grounded cover letter (`P7.05B`).
9. **[Essential when applying] PDF QA & Formal Version Approval (`/jobs/:jobId`):** Run Offline PDF QA (`P7.04` — checks text extraction, links, 1-page length, spelling, and non-ATS coverage) and formally approve/release the exact SHA-256 version (`P7.05A`).
10. **[Essential] Application Lifecycle & Follow-Ups (`/applications`, `/follow-ups`):** Start tracked applications across the 16 states (`P2.08`), record transitions cleanly, and manage `Asia/Kolkata` reminders on `/follow-ups` and Overview (`/`).
11. **[Optional] Contacts & Outreach (`/networking`):** Track recruiters, hiring managers, alumni, and referrals (`P10.01`), log interactions, and generate copy/export grounded drafts (`P10.02`; manual sending only).
12. **[Recommended] Skill Gaps, Shared Learning Tracks & Study Planner (`/learning`):** Aggregate recurring cross-job skill gaps (`P8.01`), build one deduplicated free-resource learning track per skill (`P8.02`), take offline skill assessments (`P8.03`), and schedule daily/weekly study blocks.
13. **[Optional] Project Deep-Dives & Mock Interviews (`/interviews`):** Build verified 30s/2m pitches and trade-off answers (`P9.01`), run strict 1-question-at-a-time mock interviews (`P9.02`), review rubric feedback/ideal reveals, and sync weak topics (`P9.03`).
14. **[Optional] Analytics, Market Insights & Readiness (`/analytics`, `/insights`):** Inspect recurring tracked-JD skill demand & structured criteria (`Market Insights` at `/insights`), plus real SQL conversion funnels, response times (`P12.01`), and the 3 separate Readiness / Competitiveness / Pipeline Health indicators (`P12.02`).
15. **[Essential Ongoing] Backup Policy & Routine Drills (`/backups`):** Configure retention under `/backups`, create your Task Scheduler daily job, and run a periodic non-destructive `staging_drill` + PII-reviewed CSV/JSON export when needed.

---

## 5. Remaining Manual Setup & Prerequisites

1. **`P7.01` Tectonic TeXLive Bundle Warm-Up + `.tex` Resume Upload (`bundle_cached = false`):**
   `E:\JobOS_Tools\Tectonic\tectonic.exe` (`0.17.0`) is installed, but `E:\JobOS_Cache\tectonic` has `0` cached bundle files because sandbox TLS blocked Tectonic's initial relay fetch. In a normal PowerShell outside sandbox restrictions, run one compile once:
   ```powershell
   $env:TECTONIC_CACHE_DIR="E:\JobOS_Cache\tectonic"
   $env:TMP="E:\JobOS_Cache\latex_tmp"
   $env:TEMP="E:\JobOS_Cache\latex_tmp"
   E:\JobOS_Tools\Tectonic\tectonic.exe -X compile --untrusted path\to\your\resume.tex -o E:\JobOS_Cache\latex_tmp
   ```
   Then upload your `.tex`/`.pdf` on `/resumes` and verify **Test Original Resume**.
2. **Windows Task Scheduler Backup Task:** Not created automatically (see Section 3).
3. **Optional Local Ollama Installation (`E:\JobOS_Models`):** Ollama is **not installed**. The app works cleanly offline using Deterministic fallbacks. If you later install Ollama manually (with `OLLAMA_MODELS=E:\JobOS_Models`), benchmark local RTX 3050 6 GB candidate models first under `/agents` (`P6.02` harness) without downloading large unverified weights onto `C:`:
   - Suggested Q4 candidates in register: `qwen2.5:3b` (~1.9 GB), `gemma3:4b` (~3.3 GB), `llama3.2:3b` (~2.0 GB), `deepseek-r1:1.5b` (~1.1 GB). Verify exact model tag licenses (`Apache 2.0` vs custom Gemma/Llama terms) and keep `OLLAMA_DEFAULT_MODEL` updated only after measured JSON/latency pass.
4. **Optional Gemini Free Tier (`gemini-3.5-flash-lite`):** `GEMINI_API_KEY` is present in `.env`, with `GEMINI_ALLOW_SENSITIVE_DATA=false`, `GEMINI_REQUIRE_APPROVAL_FOR_PII=true`, and `GEMINI_DISABLE_GROUNDING=true` (`₹0` zero-billing guardrail). Every cloud request remains blocked until you review the redacted payload and grant one-time SHA-256 approval. Keep billing disabled on your Google AI Studio project.
5. **Playwright Browser Support (`is_ready = true`):** `playwright==1.65.3` is installed in `D:\JobOS\backend\.venv` and detects local Windows Chrome (`C:\Program Files\Google\Chrome\Application\chrome.exe`) and Edge (`msedge.exe`) cleanly without downloading Chromium (`cached_chromium_available=false`).
6. **First Live ATS Run:** Use **Analyze Form (`P11.01`)** -> **Prepare Autofill (`P11.02`)** -> **Pre-Submit Review (`P11.03`)** on one real URL (`approval_gated`), verify every field manually, click Submit yourself in the browser, and record confirmation proof.
7. **GitHub Push Status:** Already synchronized (`main` == `origin/main` @ `450f42a`).

---

## 6. Verification Scope & Honest Known Limitations

### What Was Verified vs What Remains Manual/Untested
- **Verified via Local Fixtures & Test Harness (`156/156` pytest, `44/44` Vitest files / `53/53` tests):** Schema migrations (`0001..0044`), SQLite triggers, SSRF/path guards, parsing, scoring, eligibility, state machines, 1-question mock interviews, LaTeX brace tailoring, PDF QA, privacy gates, CSV/JSON export sanitization, and local HTML Greenhouse/Lever/Ashby form analysis/autofill/handoff with real headless Chromium.
- **Verified via Isolated Live Servers:** Real loopback HTTP boot of Uvicorn (`127.0.0.1:8000`) + Vite dev/preview (`127.0.0.1:5173`) verifying `/api/v1/health`, Vite proxy, security audit, and `tsc -b && vite build`.
- **Verified on Real Local System State:** `D:\JobOS_Data\System\job_os.db` (`44` migrations, `ok`, `[]`, zero fake user data), `cli_backup.py` live backup (`bkp_20261211T114900Z_675055b3`), isolated staging restore drill (`drill_20261211T114911Z_804b53`), `Tectonic 0.17.0` binary, Poppler `26.02.0`, and Windows Chrome/Edge probe.
- **NOT Yet Validated in Live External Production:**
  - Real candidate data flows (no resume, skills, jobs, or GitHub repos exist in live `job_os.db` yet).
  - Live external employer ATS portals (multi-step custom forms, CAPTCHAs, login walls, and dynamic JS widgets vary by employer and were **not** validated across live external company forms).
  - **Submission is NEVER automated:** Final `Submit` clicks, legal declarations, OTP/CAPTCHA steps, and email/LinkedIn sends strictly remain human actions.
  - **The Muse API v2:** Cleanly disabled/blocked (`HTTP 403` Cloudflare anti-bot challenge); no anti-bot bypass exists.
  - **Security Audit Scope:** `sec_audit_v1.0` under `/backups` is a deterministic static code & local config audit (assumes trusted single-user localhost `127.0.0.1` without per-request HTTP login); it is **not** a dynamic penetration test.
  - **Market Insights Scope (`/insights`):** Aggregates demand strictly across your locally tracked jobs with extracted JDs (`P8.01` + `P7.02` + `P12.01`); it is **not** a global labor-market report, and jobs lacking requirement extraction are excluded from % denominators cleanly.

---

## 7. Troubleshooting Quick Reference

- **`No module named 'playwright'` or missing backend imports:** You activated `D:\JobOS\.venv` instead of **`D:\JobOS\backend\.venv`**. Reactivate `D:\JobOS\backend\.venv\Scripts\Activate.ps1` (or invoke `D:\JobOS\backend\.venv\Scripts\python.exe`).
- **Frontend shows network error / API unavailable:** Verify Terminal 1 Uvicorn is listening on `127.0.0.1:8000` (`Invoke-RestMethod http://127.0.0.1:8000/api/v1/health`). Check whether another process holds port `8000` or `5173` (`Get-NetTCPConnection -LocalPort 8000,5173`).
- **Tectonic compile fails offline:** Run the 4-line manual PowerShell warm-up compile in Section 5 so `E:\JobOS_Cache\tectonic` caches the relay bundle.
- **AI generation falls back to Deterministic mode:** Expected whenever Ollama is not running (`http://127.0.0.1:11434` timeout) or Gemini PII approval is not granted. Use Deterministic templates or install Ollama + set `OLLAMA_DEFAULT_MODEL`.
- **Database locked (`database is locked`) or unclean shutdown:** Close Uvicorn, backup scripts, and any DB browser tools cleanly (`Ctrl+C`), confirm `.wal`/`.shm` clear, and run `PRAGMA integrity_check;` or verify latest snapshot under `/backups`.
- **`C:` drive running low on space (`~3.2 GB` free):** Verify `HKCU:\Environment` points caches to `E:\JobOS_Cache\*` and models to `E:\JobOS_Models`; never install `playwright install` onto default `AppData` without `PLAYWRIGHT_BROWSERS_PATH`.

---

## 8. Final Git & Release Status

- **Branch / Head:** `main` @ `450f42a` (`[origin/main]`, `0\t0` divergence — all `54` commits across Phases 0–12 synchronized with `origin/main`).
- **Latest Phase Commits:**
  - `6371aca` (`P12.01` Career & conversion analytics)
  - `a90915f` (`P12.02` Readiness, competitiveness & pipeline health indicators)
  - `450f42a` (`P12.03` Atomic backups, restore drills, CSV/JSON export, security audit & E2E verification)
- **Database & Vault:** `44/44` forward-only migrations applied, `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []`, `0` synthetic career records in `D:\JobOS_Data\System\job_os.db`.
