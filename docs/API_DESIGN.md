# API Design — JOB OS

## 1. Conventions & Security

- **Base URL:** `http://127.0.0.1:8000/api/v1`
- **Transport:** JSON over HTTP + Server-Sent Events (`text/event-stream`) for long-running orchestrator tasks (GitHub cloning/scanning, LaTeX compilation, mock interviews, Playwright runs).
- **Validation:** Strict Pydantic v2 request/response schemas; invalid inputs fail with `422 Unprocessable Entity`.
- **Error Envelope:**
  ```json
  {
    "error": {
      "code": "VALIDATION_ERROR",
      "message": "Human-readable explanation",
      "details": {}
    }
  }
  ```
- **CORS:** Restricted exclusively to configured local frontend origin (`http://127.0.0.1:5173` / `http://localhost:5173`).

---

## 2. Endpoint Catalog by Domain

### System & Settings (Phase 1)
- `GET /health` — DB status, `JOBOS_DATA_DIR` writability, active AI provider availability (Ollama / Gemini quota status), disk headroom (`C:`, `D:`, `E:`).
- `GET /settings` · `PATCH /settings` — Read/update non-secret preferences (`JOBOS_AI_DEFAULT_PROVIDER`, `JOBOS_AUTOMATION_MODE`, follow-up intervals, privacy consent flags). Never returns raw API keys.

### Career Vault & Skills (Phase 2 & 5)
- `GET /profile` · `PUT /profile` — Candidate profile & education CRUD.
- `GET /skills` · `POST /skills` · `PATCH /skills/{id}` — Skills matrix (`L0`–`L5`), evidence links, assessments.
- `POST /skills/{id}/evidence` · `POST /skills/{id}/assessments` — Attach proof & record practical/quiz validations.
- `POST /vault/master-resume` — Upload/register original `.pdf` reference & `.tex` source into `D:\JobOS_Data\Career_Vault\Master_Resume\`.
- `GET /certifications` · `POST /certifications` · `PATCH /certifications/{id}` — Certification tracker with free/paid course vs exam flags.

### Jobs, Eligibility & Fit Scoring (Phase 2 & 4)
- `POST /jobs/import/manual` — Import job by URL and/or pasted JD text → normalize → create/link company & workspace → parse requirements → run eligibility & fit score.
- `POST /jobs/import/csv` — Bulk CSV import with preview & deduplication report.
- `POST /jobs/discover/run` — Trigger permitted ATS/feed connectors (Greenhouse, Lever, Ashby, Remotive, Himalayas, Jobicy, The Muse, personal Adzuna `in`).
- `GET /jobs` — Filterable/sortable/paginated job catalog (`eligible`, `min_fit`, `work_mode`, `source`, `q` via FTS5).
- `GET /jobs/{id}` · `PATCH /jobs/{id}` · `POST /jobs/{id}/recalculate-fit` — Full requirements, eligibility reasons, and `+/-` fit factor breakdown.

### Companies & Workspaces (Phase 2 & 6)
- `GET /companies` · `POST /companies` · `GET /companies/{id}` — Company directory + workspace path sync (`D:\JobOS_Data\Companies\<Slug>\`).
- `POST /companies/{id}/research` — Run prompt-injection-safe public company research; stores cited facts (`source_url`, `confidence_level`).
- `GET /companies/{id}/files` — Safe path-jailed workspace file tree viewer.
- `GET /companies/{id}/contacts` · `POST /companies/{id}/contacts` — Company recruiters, referrals, and alumni.

### Applications & Follow-Ups (Phase 2 & 10)
- `GET /applications` · `POST /applications` — List & create applications bound to `job_id`.
- `PATCH /applications/{id}/status` — Validate state transition across the 16-state lifecycle and atomically append `application_events`.
- `GET /applications/{id}/events` — Immutable chronological event history.
- `GET /follow-ups` · `POST /follow-ups` · `PATCH /follow-ups/{id}` — Manage due follow-ups and reminders.

### GitHub Portfolio Intelligence (Phase 5)
- `POST /github/scan` (SSE) — Sync repositories for `vansh-kumar-007`, perform shallow local clone + AST/dependency/test/commit inspection.
- `GET /projects` · `GET /projects/{id}` · `PATCH /projects/{id}` — Verified project catalog and job-relevance ranking.

### Resume Intelligence (Phase 7)
- `POST /resumes/tailor` (SSE) — Analyze JD + rank projects + map verified evidence + generate tailored `.tex` + compile PDF via portable LaTeX + run PDF QA checks.
- `GET /resumes/{id}` · `GET /resumes/{id}/diff` · `GET /resumes/{id}/qa` — Inspect changes, evidence traceability, keyword coverage, page count, links, spelling.
- `POST /resumes/{id}/approve` — Explicitly mark resume approved before application attachment.

### Learning, Interviews, Automation & Analytics (Phase 8–12)
- `GET /learning/tracks` · `POST /learning/tasks` · `PATCH /learning/tasks/{id}` — Shared skill tracks & daily/weekly plans.
- `POST /interviews/start` · `POST /interviews/{id}/answer` · `GET /interviews/{id}` — Interactive 1-question-at-a-time mock interview session & project deep-dive prep.
- `POST /automation/prepare` · `POST /automation/{run_id}/approve` — `approval_gated` Playwright autofill workflow & screenshot proof.
- `GET /analytics/dashboard` · `GET /analytics/conversion` · `GET /analytics/readiness` — Real SQL-backed KPIs, funnel rates, and sample-size-labeled indicators.
- `GET /agents/runs` — Orchestrator execution audit trail (`agent_runs`).
- `POST /backups/create` · `GET /backups` · `POST /backups/restore` · `GET /export/{format}` — Hot SQLite + vault backup, restore drill, and CSV/JSON export.
