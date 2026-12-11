# JOB OS — Personal AI-Powered Career & Placement Operating System

> **Status:** All 12 Planned Phases (`P0.01`–`P12.03`) Implemented Locally · **`P7.01` Status:** `Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending`.  
> **Cost Constraint:** Strictly **₹0** — 100% local-first software with zero paid dependencies, subscriptions, or billing-linked cloud APIs.  
> **Start Here:** See [Final Operational Handover](FINAL_HANDOVER.md) and [Getting Started Guide](docs/GETTING_STARTED.md).

---

## Problem Statement

Job searching as a non-CS undergraduate targeting software, backend, and AI/ML engineering roles is fragmented across disconnected spreadsheets, static resumes, untracked job tabs, and unverified advice. Generic AI wrappers either hallucinate skills, overwrite historical records, break original resume typography, or depend on paid SaaS APIs.

## Core Objectives

1. **Maximize Interviews & Offers:** Focus the entire system around eligible job discovery, accurate fit evaluation, evidence-backed resume tailoring, timely follow-ups, interview readiness, and funnel conversion analysis.
2. **Evidence-Only Integrity:** Never fabricate qualifications, skills, metrics, or project claims. Every resume claim traces to verified Career Vault artifacts or real GitHub source inspections (`vansh-kumar-007`).
3. **Early Practical Usability:** Prioritize a working daily job-hunting workflow in Phase 2–3 (profile, manual URL/JD import, company folder creation, eligibility, explainable fit scoring, application tracking, follow-ups, live dashboard) before advanced automation.
4. **Local-First & Privacy-First (₹0):** Run deterministically on local SQLite + Python + React. Default AI inference to local Ollama (preserving candidate PII), with Gemini API Free Tier strictly opt-in under explicit privacy and zero-cost guardrails.

---

## Features Status Overview

Status taxonomy used across all JOB OS trackers:
- **Planned** — Designed and scoped; implementation not started.
- **In progress** — Actively being built or verified.
- **Implemented** — Code written; awaiting full test/QA verification.
- **Tested** — Automated tests pass; awaiting end-to-end acceptance sign-off.
- **Verified** — Implemented, tested, manually/E2E verified, documented, and committed.
- **Blocked** — Prevented by an explicit technical, legal, or credential dependency.

| Area | Current State | Notes |
| :--- | :--- | :--- |
| **Phase 0–1: Architecture & Local Foundation** | **Verified** | Complete docs blueprint, `.gitignore`, `backend\.venv` (Python 3.13), FastAPI WAL SQLite + `0001`–`0044` forward migrations, `D:\JobOS_Data` `PathGuard`, Heritage & Forest React shell. |
| **Phase 2–3: Career Vault, Pipeline & Command Center** | **Verified** | Profile/Education CRUD, `L0`–`L5` skills + evidence, Job Import/Requirements/Eligibility/Fit Scoring, 16-state Tracker, Follow-ups, Overview KPIs/Funnel/Onboarding, Global FTS5 Search (`Ctrl+K`). |
| **Phase 4–6: Discovery, GitHub & Company Intelligence** | **Verified** | Greenhouse/Lever/Ashby connectors, Remotive/Himalayas/Jobicy/CSV/Dedup, Resume/Cert vault, GitHub shallow clone & static analyzer, Central Orchestrator + PII Gate, Ollama Benchmarks, Quarantined Research, Workspace Sync. |
| **Phase 7–9: Resume Tailoring, Learning & Interviews** | **Verified (`P7.01` Manual Prereq Pending)** | Evidence mapping, format-preserving LaTeX tailoring, Offline PDF QA, Approval ledger, Cover Letters, Skill Gaps, Market Insights (`/insights`), Shared Learning Tracks, Assessments/Planner, Project Deep-Dives, Mock Interviewer & Weak Topics. **`P7.01` implementation/tests pass; manual Tectonic bundle warm-up & original `.tex`/`.pdf` upload pending.** |
| **Phase 10–12: Outreach, Approval Automation & Hardening** | **Verified** | Contacts & Truthful Outreach, Read-Only Form Analyzer, Approval-Gated Autofill & Submission Verification (manual final Submit), Conversion Analytics, Readiness Indicators, Atomic Hot Backups/Restore Drills/CSV-JSON Export & Security Audit. |

---

## Architecture & Storage Layout

JOB OS cleanly separates source code, personal career data, and heavy tool caches across drives to protect the `C:` OS partition (measured at ~2.96 GB free during environment audit):

```text
D:\JobOS\                    # Git repository (main branch) — source code & docs ONLY
├── .gitignore               # Blocks .env, .venv, node_modules, personal PDFs/TeX, DBs
├── .env.example             # Environment variable template (zero secrets)
├── README.md                # Living project & progress tracker
├── CHANGELOG.md             # Milestone-by-milestone change log
└── docs\                    # Complete architecture, DB, API, UI, agent & ₹0 specs

D:\JobOS_Data\               # External personal workspace (configured via JOBOS_DATA_DIR)
├── System\job_os.db         # Authoritative SQLite 3.50.4 (WAL + FTS5) database
├── System\Backups\          # Atomic SQLite backups + workspace snapshots
├── Career_Vault\            # Master resume (.pdf + .tex), versions, certificates, GitHub clones
├── Companies\               # Auto-generated Company Workspaces (00_Company_Intelligence..10_Notes)
├── Applications\            # Exported CSV views, follow-ups, submission records
├── Skills\                  # Skill matrix & learning evidence
├── Interview_Records\       # Mock/real interview transcripts & feedback
└── Analytics\               # Generated reports

E:\JobOS_Cache\              # Heavy caches (configured via env vars, never hardcoded)
├── uv\                      # UV_CACHE_DIR (+ uv\python, uv\tools)
├── pnpm\                    # pnpm_config_store_dir (+ pnpm\cache, pnpm\state)
├── playwright\              # PLAYWRIGHT_BROWSERS_PATH
└── latex\                   # JOBOS_LATEX_CACHE_DIR (Tectonic / MiKTeX portable cache)
E:\JobOS_Models\             # OLLAMA_MODELS (local LLM weights)
```

### Implemented Technology Stack (Local Windows 11 + ₹0)
- **Backend:** Python 3.13 (authoritative `uv` environment in `D:\JobOS\backend\.venv` with all 30 locked packages; legacy `D:\JobOS\.venv` is deprecated and lacks `playwright`), FastAPI, Pydantic v2, SQLite 3.51+ (`WAL` + `FTS5`).
- **Frontend:** React, Vite, TypeScript, Tailwind CSS, **Heritage & Forest** palette (`#292D28`, `#354C3C`, `#879078`, `#E9E2D0`, `#754B39`).
- **AI Providers:**
  1. **Deterministic Python Engine (Baseline):** Rules, scoring, state transitions, PDF QA & analytics run with zero AI dependency.
  2. **Local Ollama (Default AI):** Optional local inference (`E:\JobOS_Models`); benchmarkable on RTX 3050 6 GB VRAM via `P6.02`. Falls back cleanly to Deterministic mode when Ollama is absent.
  3. **Gemini API Free Tier (Opt-In Cloud Assist):** Google AI Studio free model (`gemini-3.5-flash-lite`) with billing disabled, Search Grounding disabled, local quota tracking, and mandatory per-request PII approval gate.
- **Resume Engine:** Preserves user's original `.tex` layout & typography via portable `Tectonic 0.17.0` on `E:\JobOS_Tools\Tectonic\tectonic.exe` + offline PDF checks (`pypdf`, `poppler`, `pyspellchecker`).
- **Automation:** `playwright==1.65.3` reusing local Windows Chrome/Edge (`approval_gated`; strictly read-only analysis in `P11.01` and manual human Submit in `P11.02`–`P11.03`).

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md), [docs/AGENT_DESIGN.md](docs/AGENT_DESIGN.md), and [docs/FREE_SERVICES_REGISTER.md](docs/FREE_SERVICES_REGISTER.md) for complete specifications.

---

## Development Roadmap & Progress Checklist

> Every milestone below uses the explicit status tags: `Planned`, `In progress`, `Implemented`, `Tested`, `Verified`, `Blocked`.  
> Synchronized with [CHANGELOG.md](CHANGELOG.md), [docs/ROADMAP.md](docs/ROADMAP.md), and [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).

### Phase 0 — Planning & Architecture
- [x] `P0.01` — Initialize Git repository (`main`), `.gitignore`, `.env.example`, living `README.md`, `CHANGELOG.md`, and complete `docs/` blueprint + `FREE_SERVICES_REGISTER.md` — **Verified**

### Phase 1 — Project Foundation
- [x] `P1.01` — Configure Python 3.13 `uv` `.venv` + `E:` cache environment configuration — **Verified**
- [x] `P1.02` — Initialize FastAPI backend skeleton, structured logging, and strict config validation — **Verified**
- [x] `P1.03` — Initialize SQLite (`WAL`, `foreign_keys=ON`) + versioned SQL migration runner — **Verified**
- [x] `P1.04` — Implement `JOBOS_DATA_DIR` external filesystem workspace manager with path-traversal protection — **Verified**
- [x] `P1.05` — Initialize React + Vite + TypeScript + Tailwind frontend with Heritage & Forest shell & routing — **Verified**
- [x] `P1.06` — Add `/health` and `/settings` API endpoints + foundation unit/API/UI tests — **Verified**

### Phase 2 — Early Usable Career & Application Core
- [x] `P2.01` — Candidate profile & education CRUD (editable Career Vault baseline) — **Verified**
- [x] `P2.02` — Skills matrix (L0–L5) and verified evidence linking — **Verified**
- [x] `P2.03` — Manual job import (URL fetch where permitted + raw JD paste + structured extraction) — **Verified**
- [x] `P2.04` — Company record creation + automatic `Companies/<Name>/` workspace folder generation — **Verified**
- [x] `P2.05` — Job requirements storage (mandatory vs preferred skills, degree, batch, CGPA, YOE) — **Verified**
- [x] `P2.06` — Deterministic eligibility checker — **Verified**
- [x] `P2.07` — Explainable job-fit scoring engine (`+/-` factor breakdown) — **Verified**
- [x] `P2.08` — Application lifecycle tracker (16-state machine) & immutable `application_events` history — **Verified**
- [x] `P2.09` — Follow-up date management & due reminders — **Verified**

### Phase 3 — Master Dashboard & Daily Command Center
- [x] `P3.01` — Database-backed KPI and funnel aggregation endpoints — **Verified**
- [x] `P3.02` — Overview dashboard UI (funnel, weekly activity, due follow-ups, eligible queue) — **Verified**
- [x] `P3.03` — Global search, filtering, sorting, and verified empty/error states — **Verified**

### Phase 4 — Automated Job Discovery & Deduplication
- [x] `P4.01` — Official/public ATS connectors (Greenhouse, Lever Global/EU, Ashby) — **Verified** (`0013`, `/api/v1/ats`, preview-before-import UI, [ATS Connectors](docs/ATS_CONNECTORS.md))
- [x] `P4.02` — Permitted free job feed connectors (Remotive, Himalayas, Jobicy, The Muse *(blocked/disabled)*, optional personal Adzuna `in` *(opt-in)*) — **Verified** (`0014`, `/api/v1/feeds`, [Job Feed Providers](docs/JOB_FEED_PROVIDERS.md))
- [x] `P4.03` — Bulk CSV job importer + normalization pipeline — **Verified** (`0015`, `/api/v1/jobs/import/csv/*`, formula-safe export)
- [x] `P4.04` — Multi-signal job deduplication engine — **Verified** (`0016`, `/api/v1/dedup/*`, side-by-side merge UI & audit logs)

### Phase 5 — Career Vault Documents & GitHub Portfolio Intelligence
- [x] `P5.01` — Original resume ingestion (`.pdf` visual reference + `.tex` source) & Certifications manager — **Verified** (`0017`, `/api/v1/resumes/*`, `/api/v1/certifications/*`, [Resume Ingestion](docs/RESUME_INGESTION.md))
- [x] `P5.02` — GitHub REST API discovery + shallow local clone manager (`vansh-kumar-007`) — **Verified** (`0018`, `/api/v1/github/*`, [GitHub Integration](docs/GITHUB_INTEGRATION.md))
- [x] `P5.03` — Source code, dependency, test & commit analyzer (code reality vs README claims) — **Verified** (`0019`, static AST/manifest/README verification, [Project Analysis](docs/PROJECT_ANALYSIS.md))
- [x] `P5.04` — Project-to-job relevance ranker — **Verified** (`0020`, `/api/v1/jobs/{id}/projects/*`, [Project Relevance Scoring](docs/PROJECT_RELEVANCE_SCORING.md))

### Phase 6 — Company Intelligence & Research Engine
- [x] `P6.01` — Central orchestrator & `agent_runs` execution ledger + AI provider router (Deterministic / Ollama / Gemini Free + PII gate) — **Verified** (`0021`, `/api/v1/agents/*`, [Agent Orchestration](docs/AGENT_ORCHESTRATION.md), [AI Provider Architecture](docs/AI_PROVIDER_ARCHITECTURE.md), [PII & Privacy Policy](docs/PII_AND_PRIVACY_POLICY.md))
- [x] `P6.02` — Ollama hardware benchmark harness on RTX 3050 6 GB VRAM — **Verified** (`0022`, `/api/v1/agents/benchmarks/*`, [Ollama Hardware Benchmarks](docs/OLLAMA_HARDWARE_BENCHMARKS.md))
- [x] `P6.03` — Prompt-injection quarantined company research fetcher (source URL + `Verified`/`Likely`/`Unverified` confidence) — **Verified** (`0023`, `/api/v1/companies/{id}/research/*`, `/research`, [Company Research](docs/COMPANY_RESEARCH.md))
- [x] `P6.04` — Resource manager & company workspace file synchronization — **Verified** (`0024`, `/api/v1/resources/*`, `/api/v1/companies/{id}/workspace-sync`, `/resources`, [Resource Manager](docs/RESOURCE_MANAGER.md), [Workspace Sync](docs/WORKSPACE_SYNC.md))

### Phase 7 — Resume Intelligence (Original LaTeX Format Preservation)
- [x] `P7.01` — Portable LaTeX compiler setup (`Tectonic 0.17.0` on `E:`) — **Implemented — Manual Bundle Warm-Up & Original Resume Upload Pending** (`0025`, `/api/v1/resumes/compiler/*`, [LaTeX Compiler Setup](docs/LATEX_COMPILER_SETUP.md))

> **Manual `P7.01` Activation Status Note:**
> - **Implementation completed & automated tests pass** (`Tectonic 0.17.0` binary verified on `E:\JobOS_Tools\Tectonic\tectonic.exe`, `E:` cache/temp paths configured, `--untrusted` security checks passing).
> - **Manual operational prerequisites pending:** (1) one-time TeXLive bundle warm-up into `E:\JobOS_Cache\tectonic` outside sandbox TLS; (2) upload of your original `.tex` + `.pdf` master resume pair in `/resumes`.
> - **Real-user baseline compilation not yet verified** and is intentionally NOT labeled `Verified` until the manual prerequisites succeed against your actual resume.
- [x] `P7.02` — JD keyword/responsibility extraction & evidence mapping — **Verified** (`0026`, `/api/v1/jobs/{job_id}/resume-intelligence*`, [Resume Intelligence Architecture](docs/RESUME_INTELLIGENCE.md))
- [x] `P7.03` — Evidence-backed `.tex` tailoring preserving original template typography & structure — **Verified** (`0027`, `/api/v1/jobs/{job_id}/resume-tailoring*`, [Resume Intelligence Architecture](docs/RESUME_INTELLIGENCE.md))
- [x] `P7.04` — PDF QA suite (text extraction, hyperlink validation, 1-page/length check, spelling check, keyword coverage report) — **Verified** (`0028`, `/api/v1/resumes/qa/*`, [Resume PDF QA](docs/RESUME_PDF_QA.md))
- [x] `P7.05A` — Resume version traceability (`parent_version_id`, readable diff summary, PDF hash + QA release gates, append-only approval ledger) — **Verified** (`0029`, `/api/v1/jobs/{job_id}/resume-tailoring/versions/*`, [Resume Version Approval](docs/RESUME_VERSION_APPROVAL.md))
- [x] `P7.05B` — Evidence-backed job-specific Cover Letter generator — **Verified** (`0030`, `/api/v1/jobs/{job_id}/cover-letters*`, [Cover Letter Generator](docs/COVER_LETTER_GENERATOR.md))

### Phase 8 — Skills, Gap Analysis & Shared Learning Tracks
- [x] `P8.01` — Cross-job recurring skill gap aggregator — **Verified** (`0031`, `/api/v1/skills/gaps/*`, `/api/v1/insights/market`, `/learning`, `/insights`, [Skill Gap Analysis](docs/SKILL_GAP_ANALYSIS.md))
- [x] `P8.02` — Shared learning tracks engine (one skill track linked to all matching jobs) — **Verified** (`0032`, `/api/v1/learning/tracks*`, `/learning?tab=tracks`, [Learning Tracks](docs/LEARNING_TRACKS.md))
- [x] `P8.03` — Skill assessments/quizzes & daily/weekly adaptive study planner — **Verified** (`0033`, `/api/v1/learning/{assessments,planner,progress}*`, `/learning?tab=assessments|planner|progress`, [Assessments & Study Planner](docs/ASSESSMENTS_AND_STUDY_PLANNER.md))

### Phase 9 — Interview Preparation Center
- [x] `P9.01` — Project deep-dive builder (30s / 2m / architecture / trade-off Q&As) — **Verified** (`0034`, `/api/v1/interviews*`, `/interviews`, [Project Deep-Dive Builder](docs/PROJECT_DEEP_DIVE.md))
- [x] `P9.02` — Interactive 1-question-at-a-time mock interviewer (Technical, DSA/Python/SQL/ML, HR, Mixed & Project) — **Verified** (`0035`, `/api/v1/interviews/{questions,sessions}*`, `/interviews`, [Mock Interviewer](docs/MOCK_INTERVIEWER.md))
- [x] `P9.03` — Scoring rubric, ideal answer reveal & weak-topic tracking — **Verified** (`0036`, `/api/v1/interviews/{sessions/*/{evaluate,ideal-answer},weak-topics*}`, `/interviews?tab=weak_topics`, [Interview Scoring & Weak Topics](docs/INTERVIEW_SCORING_AND_WEAK_TOPICS.md))

### Phase 10 — Networking & Recruiter Outreach
- [x] `P10.01` — Contact manager (recruiters, hiring managers, alumni, referrals) & interaction log — **Verified** (`0037`, `/api/v1/contacts*`, `/networking`, [Contact Manager](docs/CONTACT_MANAGER.md))
- [x] `P10.02` — Truthful personalized outreach/follow-up message drafter — **Verified** (`0038`, `/api/v1/outreach*`, `/networking`, [Outreach Message Drafter](docs/OUTREACH_MESSAGE_DRAFTER.md))

### Phase 11 — Approval-Gated Application Automation
- [x] `P11.01` — Strictly read-only Playwright ATS form analyzer (Greenhouse/Lever/Ashby schemas & Career Vault mappings) — **Verified** (`0039`, `/api/v1/automation/form-analyzer*`, `/jobs/:id` & `/applications`, [Playwright Form Analyzer](docs/PLAYWRIGHT_FORM_ANALYZER.md))
- [x] `P11.02` — `approval_gated` autofill runner (per-field/document approvals, single-use token binding, OTP/CAPTCHA/legal/schema-drift pauses, stops before Submit) — **Verified** (`0040`, `/api/v1/automation/autofill*`, `/jobs/:id` & `/applications`, [Application Autofill](docs/APPLICATION_AUTOFILL.md))
- [x] `P11.03` — Submission verification, screenshot proof & confirmation ID capture (pre-submit review, URL-only false-positive rejection, preview-before-save Vault archival & duplicate guard) — **Verified** (`0041`, `/api/v1/automation/submissions*`, `/jobs/:id` & `/applications`, [Submission Verification](docs/SUBMISSION_VERIFICATION.md))

### Phase 12 — Analytics, Backups & Hardening
- [x] `P12.01` — Conversion, role/source/resume-version & response-time analytics — **Verified** (`0042`, `/api/v1/analytics/career/*`, `/analytics`, [Analytics & Readiness](docs/ANALYTICS_AND_READINESS.md))
- [x] `P12.02` — Transparent readiness indicators (Readiness, Competitiveness, Pipeline Health) — **Verified** (`0043`, `/api/v1/readiness/*`, `/analytics?tab=readiness`, [Analytics & Readiness](docs/ANALYTICS_AND_READINESS.md))
- [x] `P12.03` — Automated backup/restore drill, CSV/JSON export, security audit & full E2E release verification — **Verified** (`0044`, `/api/v1/system/*`, `/backups`, `python -m app.cli_backup`, [Backups, Restore & Export](docs/BACKUP_RESTORE_AND_EXPORT.md), [Security Audit & Release Verification](docs/SECURITY_AUDIT_AND_RELEASE_VERIFICATION.md))

---

## Documentation Index

- [Final Operational Handover](FINAL_HANDOVER.md)
- [Getting Started User Guide](docs/GETTING_STARTED.md)
- [Project Vision](docs/PROJECT_VISION.md)
- [Product Requirements](docs/PRODUCT_REQUIREMENTS.md)
- [System Architecture & ADRs](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [ATS Connectors (`P4.01`)](docs/ATS_CONNECTORS.md)
- [Job Feed Providers (`P4.02`)](docs/JOB_FEED_PROVIDERS.md)
- [Resume Ingestion & Certifications (`P5.01`)](docs/RESUME_INGESTION.md)
- [GitHub Integration (`P5.02`)](docs/GITHUB_INTEGRATION.md)
- [Static Project Analysis (`P5.03`)](docs/PROJECT_ANALYSIS.md)
- [Project Relevance Scoring (`P5.04`)](docs/PROJECT_RELEVANCE_SCORING.md)
- [AI Provider Architecture (`P6.01`)](docs/AI_PROVIDER_ARCHITECTURE.md)
- [Agent Orchestration & Execution Ledger (`P6.01`)](docs/AGENT_ORCHESTRATION.md)
- [PII & Privacy Policy (`P6.01`)](docs/PII_AND_PRIVACY_POLICY.md)
- [Model Weight Licenses & Free-Tier Register (`P6.01`)](docs/MODEL_LICENSES.md)
- [Ollama Hardware Benchmarks (`P6.02`)](docs/OLLAMA_HARDWARE_BENCHMARKS.md)
- [Quarantined Company Research (`P6.03`)](docs/COMPANY_RESEARCH.md)
- [Resource Manager (`P6.04`)](docs/RESOURCE_MANAGER.md)
- [Controlled Workspace Sync (`P6.04`)](docs/WORKSPACE_SYNC.md)
- [Portable LaTeX Compiler Setup (`P7.01`)](docs/LATEX_COMPILER_SETUP.md)
- [Resume Intelligence Architecture (`P7.02`–`P7.03`)](docs/RESUME_INTELLIGENCE.md)
- [Resume PDF QA Suite (`P7.04`)](docs/RESUME_PDF_QA.md)
- [Resume Version Approval (`P7.05A`)](docs/RESUME_VERSION_APPROVAL.md)
- [Cover Letter Generator (`P7.05B`)](docs/COVER_LETTER_GENERATOR.md)
- [Skill Gap Analysis (`P8.01`)](docs/SKILL_GAP_ANALYSIS.md)
- [Shared Learning Tracks (`P8.02`)](docs/LEARNING_TRACKS.md)
- [Assessments & Study Planner (`P8.03`)](docs/ASSESSMENTS_AND_STUDY_PLANNER.md)
- [Project Deep-Dive Builder (`P9.01`)](docs/PROJECT_DEEP_DIVE.md)
- [Interactive Mock Interviewer (`P9.02`)](docs/MOCK_INTERVIEWER.md)
- [Interview Scoring & Weak Topics (`P9.03`)](docs/INTERVIEW_SCORING_AND_WEAK_TOPICS.md)
- [Contact Manager (`P10.01`)](docs/CONTACT_MANAGER.md)
- [Outreach Message Drafter (`P10.02`)](docs/OUTREACH_MESSAGE_DRAFTER.md)
- [Playwright Form Analyzer (`P11.01`)](docs/PLAYWRIGHT_FORM_ANALYZER.md)
- [Application Autofill Runner (`P11.02`)](docs/APPLICATION_AUTOFILL.md)
- [Submission Verification & Proof (`P11.03`)](docs/SUBMISSION_VERIFICATION.md)
- [Analytics & Readiness Indicators (`P12.01`–`P12.02`)](docs/ANALYTICS_AND_READINESS.md)
- [Backups, Restore Drills & Portable Export (`P12.03`)](docs/BACKUP_RESTORE_AND_EXPORT.md)
- [Security Audit & Release Verification (`P12.03`)](docs/SECURITY_AUDIT_AND_RELEASE_VERIFICATION.md)
- [Agent & AI Provider Design](docs/AGENT_DESIGN.md)
- [API Design](docs/API_DESIGN.md)
- [UI & Design System](docs/UI_DESIGN.md)
- [Development Roadmap](docs/ROADMAP.md)
- [Implementation Status](docs/IMPLEMENTATION_STATUS.md)
- [Free-Services & Model License Register](docs/FREE_SERVICES_REGISTER.md)
- [Development Guidelines](docs/DEVELOPMENT_GUIDELINES.md)
- [Testing Strategy](docs/TESTING_STRATEGY.md)
- [Changelog](CHANGELOG.md)

---

## Installation & Running

> **All 12 Phases Implemented Locally:** Backend (`FastAPI`), SQLite WAL database (`D:\JobOS_Data\System\job_os.db`), and frontend (`React + Vite`) run locally using **`D:\JobOS\backend\.venv`**, `D:\JobOS_Data\`, and `E:\JobOS_Cache\*`. See [FINAL_HANDOVER.md](FINAL_HANDOVER.md) for the complete operational runbook.

1. **Environment:** Ensure `.env` exists (copied from `.env.example`) and Windows environment variables point `JOBOS_DATA_DIR=D:\JobOS_Data` and heavy caches to `E:\JobOS_Cache\*` (`TECTONIC_CACHE_DIR=E:\JobOS_Cache\tectonic`, `LATEX_TEMP_DIR=E:\JobOS_Cache\latex_tmp`).
2. **Backend (Terminal 1 — `http://127.0.0.1:8000`):**
   ```powershell
   Set-Location D:\JobOS\backend
   D:\JobOS\backend\.venv\Scripts\Activate.ps1
   uvicorn app.main:app --app-dir D:\JobOS\backend --host 127.0.0.1 --port 8000
   ```
   *(Note: Use **`D:\JobOS\backend\.venv`**, which holds all 30 locked packages including `playwright`; the legacy root `D:\JobOS\.venv` lacks `playwright`.)*
3. **Frontend (Terminal 2 — `http://127.0.0.1:5173`):**
   ```powershell
   pnpm --dir D:\JobOS\frontend dev
   ```
4. Open **`http://127.0.0.1:5173`** in your browser (`Vite` proxies `/api` to `http://127.0.0.1:8000`), and follow the **Getting Started** checklist on Overview (`/`).

## Known Limitations & Operational Prerequisites

- **Manual `P7.01` LaTeX Warm-Up & Master Resume Upload:** Tectonic compilation against real candidate files requires a one-time manual bundle cache warm-up on `E:\JobOS_Cache\tectonic` outside sandbox TLS and uploading your original `.tex` + `.pdf` resume pair on `/resumes`.
- **Blocked/Manual External Portals:** Major Indian job portals (Naukri, LinkedIn, Indeed, Wellfound, Internshala, Unstop, Foundit, Cutshort) lack free open candidate APIs and prohibit scraping; use Manual URL / JD Paste / CSV import (`P2.03`/`P4.03`). The Muse API (`403` Cloudflare) remains disabled cleanly. Final ATS form `Submit` clicks and outreach message sends remain strictly manual by design.
- **Optional Local AI (`Ollama`):** Not installed automatically; deterministic Python workflows operate cleanly offline without an LLM.
- **System Storage (`C:` Protection):** Keep all caches (`UV_CACHE_DIR`, `pnpm_config_*`, `PLAYWRIGHT_BROWSERS_PATH`, `OLLAMA_MODELS`, `TECTONIC_CACHE_DIR`, `LATEX_TEMP_DIR`) on `E:` to preserve limited `C:` space.
