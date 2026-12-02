# System Architecture & Decisions — JOB OS

## 1. High-Level Architecture

JOB OS is a local-first desktop web application running on `127.0.0.1` with a strict separation between tracked source code (`D:\JobOS\`), external personal data (`D:\JobOS_Data\`), and heavy tool/model caches (`E:\JobOS_Cache\`, `E:\JobOS_Models\`).

```mermaid
flowchart TD
    User["Candidate (Browser UI)"] <-->|"HTTP + SSE (127.0.0.1)"| FE["React + Vite + TS Frontend<br/>(Heritage & Forest UI)"]
    FE <-->|"REST /api/v1 + SSE"| API["FastAPI Backend (Python 3.13)<br/>Pydantic Validation & CORS Guard"]
    API --> Orch["Central Agent Orchestrator<br/>Task Ledger, Untrusted Input Guard, Approval Gates"]
    Orch --> Mod["10 Modular Domain Services<br/>(Job, Fit, Company, GitHub, Resume, Skills, App, Interview, Network, Analytics)"]
    Mod --> Router["AI Provider Router"]
    Router --> Det["Tier 0: Deterministic Python Engine<br/>(Always Active, Offline)"]
    Router --> Ollama["Tier 1: Local Ollama (Default AI)<br/>(E:\JobOS_Models, RTX 3050 6GB)"]
    Router --> Gemini["Tier 2: Gemini Free Tier (Opt-In)<br/>(Quota Tracker + PII Consent Gate)"]
    Mod --> DB[("SQLite 3.50.4 (WAL + FTS5)<br/>D:\JobOS_Data\System\job_os.db")]
    Mod --> FS["Workspace File Manager (Path-Jailed)<br/>D:\JobOS_Data\{Companies,Career_Vault,...}"]
    Mod --> Ext["Local Engines & Verified Public APIs<br/>(MiKTeX/Tectonic, pdfplumber, Playwright, Git/GH, Greenhouse/Lever/Ashby)"]
```

---

## 2. Storage & Cache Topology

All filesystem paths are driven by environment variables (`.env` / `.env.example`), never hardcoded in Python or TypeScript modules:

| Role | Environment Variable | Approved Path | Purpose |
| :--- | :--- | :--- | :--- |
| **Source Repo** | *(workspace root)* | `D:\JobOS\` | Version-controlled code, tests, docs only |
| **Python `.venv`** | *(uv local venv)* | `D:\JobOS\.venv` | Isolated Python 3.13 environment |
| **Personal Data Root** | `JOBOS_DATA_DIR` | `D:\JobOS_Data\` | SQLite DB, resumes, companies, apps, backups |
| **uv Cache / Python / Tools** | `UV_CACHE_DIR`, `UV_PYTHON_INSTALL_DIR`, `UV_TOOL_DIR` | `E:\JobOS_Cache\uv` | Python wheel cache, standalone Pythons & tools |
| **pnpm Store / Cache / State** | `pnpm_config_store_dir`, `pnpm_config_cache_dir`, `pnpm_config_state_dir` | `E:\JobOS_Cache\pnpm` | Node package store & cache (pnpm 11+) |
| **Playwright Browsers** | `PLAYWRIGHT_BROWSERS_PATH` | `E:\JobOS_Cache\playwright` | Chromium binary (~400 MB) |
| **LaTeX Packages** | `JOBOS_LATEX_CACHE_DIR` | `E:\JobOS_Cache\latex` | Portable TeX packages/cache |
| **Ollama Weights** | `OLLAMA_MODELS` | `E:\JobOS_Models` | Local quantized LLM weights |

---

## 3. Dual Storage Integrity (SQLite + Local Folders)

- **SQLite is the sole authoritative state store.** Files inside `D:\JobOS_Data\Companies\` and `D:\JobOS_Data\Career_Vault\` are synchronized artifacts (PDFs, `.tex` sources, `company.json`, generated reports, optional CSV exports).
- **Zero Empty-Stub Bloat:** Subfolders inside a company workspace (`00_Company_Intelligence/` through `10_Notes/`) are created cleanly on demand or as lightweight workspace skeletons without fabricating dummy placeholder documents.
- **Path Traversal Prevention:** All file reads/writes pass through a central `PathGuard` utility verifying `candidate_path.resolve().is_relative_to(JOBOS_DATA_DIR.resolve())`.

---

## 4. Security & Privacy Boundaries

1. **Localhost Binding:** FastAPI binds strictly to `127.0.0.1`; CORS allows only the configured local Vite origin (`http://127.0.0.1:5173`).
2. **Untrusted Data Quarantine:** Scraped pages, job descriptions, imported CSVs, and external GitHub files are never concatenated directly as trusted instructions; prompts wrap external inputs in explicit untrusted-data tags and parse AI outputs strictly through Pydantic schemas.
3. **Cloud Privacy Gate:** Gemini Free Tier permits Google human review and training on inputs/outputs. Therefore, `GEMINI_ALLOW_SENSITIVE_DATA=false` and `GEMINI_REQUIRE_APPROVAL_FOR_PII=true` are enforced in code: full resumes, personal contact info, and private code are never transmitted without explicit per-action approval or PII redaction.
4. **Zero-Cost Lock on Cloud Features:** `GEMINI_DISABLE_GROUNDING=true` blocks any separately billable API tool (`google_search` grounding, paid context caching, etc.).
5. **Secret Hygiene:** API keys exist only in `.env` (gitignored), never in frontend bundles, SQLite logs, or Git history.

---

## 5. Backup & Recovery Architecture

- **Atomic Hot Backup:** Uses Python `sqlite3.Connection.backup()` to write a consistent snapshot of `job_os.db` even while FastAPI is serving requests in `WAL` mode.
- **Full Vault Snapshot:** Zips the SQLite snapshot + `Career_Vault/` + `Companies/` + `Interview_Records/` + `Skills/` + `Applications/` into `D:\JobOS_Data\System\Backups\jobos_backup_<UTC>.zip` alongside a `.sha256` checksum manifest.
- **Restore & Export:** Built-in restore dry-run verification (checksum + SQLite `PRAGMA integrity_check`) plus full JSON/CSV export of all tables.

---

## 6. Architecture Decision Records (ADRs)

### ADR-001 — SQLite 3.50.4 (WAL + FTS5) over Local PostgreSQL
- **Options Considered:** (a) Local PostgreSQL (installed in `E:\Win_Softwares\PostgreSQL`), (b) SQLite 3.50.4 built into Python.
- **Decision:** **SQLite 3.50.4** with `PRAGMA journal_mode=WAL`, `PRAGMA foreign_keys=ON`, and `FTS5` virtual tables.
- **Rationale & ₹0 Fit:** Single-user desktop app requires zero background DB daemon, zero port/service management, instant single-file atomic backup/restore, and full relational/FTS5 capability at ₹0.

### ADR-002 — Python 3.13 via `uv` over Global Python 3.14 / `3.14t`
- **Options Considered:** (a) Global Python 3.14.5 (`py` defaults to freethreaded `3.14t`), (b) Isolated `D:\JobOS\.venv` pinned to Python 3.13 via `uv`.
- **Decision:** **Python 3.13** isolated in `D:\JobOS\.venv` via `uv`.
- **Rationale:** Keeps global Python untouched while guaranteeing mature binary wheels across FastAPI, Pydantic, Playwright, SQLite, and PDF/NLP packages; avoids `3.14t` freethreaded C-extension friction.

### ADR-003 — External `D:\JobOS_Data\` & `E:` Caches
- **Options Considered:** (a) Storing `data/` and caches inside `D:\JobOS\` or `%USERPROFILE%` on `C:`, (b) Separate `D:\JobOS_Data\` + `E:\JobOS_Cache\` + `E:\JobOS_Models\`.
- **Decision:** Externalize personal data to `D:\JobOS_Data\` (`JOBOS_DATA_DIR`) and heavy caches/models to `E:` (`~87.38 GB` free), protecting `C:` (`~2.96 GB` free) and physically separating personal PII from the Git repo.

### ADR-004 — Early Usable Job-Hunting Core in Phases 2–3
- **Options Considered:** (a) Linear infrastructure build where Profile, Discovery, Companies, and Applications are isolated across Phases 2–9, (b) Bringing the usable manual workflow forward into Phases 2–3.
- **Decision:** Deliver Profile, Manual URL/JD Import, Auto Company Folders, Requirements, Deterministic Eligibility, Explainable Fit Scoring, Application State Machine, Follow-Ups, and Live Dashboard in **Phases 2–3**.

### ADR-005 — Modular Orchestrated Services over Autonomous Multi-Agent Swarms
- **Decision:** One central Python orchestrator coordinating 10 modular domain services through shared SQLite transactions and `agent_runs` logs, avoiding unpredictable autonomous loops and duplicate agent memories.

### ADR-006 — Privacy-First AI Priority (Deterministic → Local Ollama → Opt-In Gemini Free)
- **Decision (`P6.01` Implemented):** Deterministic Python handles critical rules/math offline (`DETERMINISTIC_ONLY`); local Ollama (`127.0.0.1:11434`, `E:\JobOS_Models`) handles sensitive career context without network egress (`LOCAL_FIRST`; benchmarked on RTX 3050 6 GB VRAM in `P6.02`); Gemini Free Tier (`gemini-3.5-flash-lite`) is strictly opt-in (`CLOUD_WITH_EXPLICIT_APPROVAL`), quota-tracked (`429` stops cleanly without retries), gated by structured/pattern PII classification + single-use `payload_sha256` approval tokens ([PII_AND_PRIVACY_POLICY.md](PII_AND_PRIVACY_POLICY.md)), and locks Search Grounding & paid tiers OFF.

### ADR-007 — Original `.tex` Preservation via Portable LaTeX (`MiKTeX Portable` or `Tectonic` on `E:`)
- **Options Considered:** (a) HTML-to-PDF redesign (WeasyPrint), (b) Full TeX Live (~5 GB), (c) Portable MiKTeX (~140 MB) / Tectonic (~50 MB) compiling tailored copies of user's original `.tex`.
- **Decision:** Compile tailored variants of the user's original `.tex` file using portable LaTeX stored on `E:` (selecting MiKTeX Portable vs Tectonic after inspecting the user's `.tex` preamble in Phase 5/7), verified with `pdfplumber` + `pypdfium2` + `poppler` against the original PDF layout.

### ADR-008 — `approval_gated` Browser Automation & Permanent Manual Job Import
- **Decision:** Playwright runs strictly `approval_gated` by default (never auto-submitting or bypassing CAPTCHAs/auth), and Manual URL/JD/CSV import is a permanent first-class workflow for portals without free public APIs (Naukri, LinkedIn, Indeed, Wellfound, Internshala, Unstop, Foundit, Cutshort).
