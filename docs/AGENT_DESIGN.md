# Agent & AI Provider Design — JOB OS

## 1. Lightweight Central Orchestrator Architecture (Implemented Core in `P6.01`)

Rather than running 10+ independent autonomous loops that duplicate memory or overwrite state, JOB OS implements **one central Python Orchestrator** (`backend/app/services/agents/orchestrator.py` — detailed in [AGENT_ORCHESTRATION.md](AGENT_ORCHESTRATION.md) & [AI_PROVIDER_ARCHITECTURE.md](AI_PROVIDER_ARCHITECTURE.md)) coordinating existing deterministic modules and upcoming phase agents over SQLite `agent_runs` + append-only `agent_run_events`:

| # | Agent Service | Primary Responsibilities | Deterministic vs AI |
| :--- | :--- | :--- | :--- |
| 1 | **Job Hunter** | Pulls permitted ATS/feed APIs, normalizes & deduplicates listings | **100% Deterministic** |
| 2 | **Eligibility & Fit Evaluator** | Checks batch/degree/CGPA/YOE rules and computes explainable `+/-` fit score | **100% Deterministic** |
| 3 | **Company Researcher** | Fetches public company pages/blogs, extracts cited facts (`Verified`/`Likely`/`Unverified`) | Fetch: Deterministic · Summary: Local Ollama / Opt-In Gemini |
| 4 | **GitHub Portfolio Analyst** | Scans `vansh-kumar-007` via REST API + shallow git clone AST/test/commit checks | Discovery/AST: Deterministic · Interview pitch synthesis: Ollama |
| 5 | **Resume Intelligence** | Extracts JD requirements, ranks verified projects, tailors `.tex`, validates PDF QA | Keyword/QA/LaTeX compile: Deterministic · Bullet phrasing: Local Ollama ONLY (default) |
| 6 | **Skills & Learning Coach** | Aggregates cross-job gaps, manages shared skill tracks & quizzes | Gap aggregation/tracking: Deterministic · Quiz generation: Ollama |
| 7 | **Application Agent** | Enforces 16-state machine, appends `application_events`, drives approval-gated Playwright | State/events: Deterministic · Field mapping assist: Ollama |
| 8 | **Interview Coach** | Runs 1-question-at-a-time mock loops, project deep dives, rubric scoring | State/scoring logs: Deterministic · Interactive Q&A: Ollama / Opt-In Gemini |
| 9 | **Networking Assistant** | Manages recruiter/referral contacts and truthful outreach message drafts | Contact CRUD/history: Deterministic · Draft wording: Ollama |
| 10 | **Analytics Agent** | Computes conversion rates, response latency, readiness/pipeline indicators | **100% Deterministic** |

---

## 2. Orchestrator Execution Pipeline

Every orchestrated task follows this strict lifecycle:

1. **Context Hydration:** Load only the verified SQLite slices needed for the task (`user_profile`, target `job_id`, verified `projects`, `skills`).
2. **Untrusted Data Wrapping:** External JDs, scraped web HTML, and third-party READMEs are encapsulated in explicit `<untrusted_data>` delimiters; embedded prompt-like directives inside JDs/pages are ignored and never mapped to write permissions.
3. **Provider Selection (`AIProviderRouter`):**
   - Step A: Run deterministic logic first. If deterministic logic fully resolves the task, **do not invoke any LLM**.
   - Step B: Check task sensitivity (`contains_pii_or_private_resume` / `contains_private_code`).
   - Step C: Route sensitive tasks strictly to **Local Ollama** (never Gemini Free Tier without explicit per-request user override + PII warning).
   - Step D: If Gemini Free Tier is chosen for non-sensitive public tasks (e.g., summarizing public company engineering blog text) and quota is exhausted (`429`) or offline, gracefully fall back to Local Ollama or Deterministic output.
4. **Schema Validation:** Every AI response is validated via Pydantic v2 before database insertion. Any claim referencing candidate skills/projects must include valid existing database IDs; ungrounded claims are rejected.
5. **Approval & Audit Logging:** High-impact mutations (tailored `.tex`/PDF approval, external Gemini PII consent, Playwright application submission) pause at an explicit `blocked_approval` gate. Every run writes a full record to `agent_runs`.

---

## 3. AI Provider & Privacy Controls

### Tier 0 — Deterministic Python Engine
- Always active, offline, `₹0`, zero hallucination risk.

### Tier 1 — Local Ollama (`http://127.0.0.1:11434`, `OLLAMA_MODELS=E:\JobOS_Models`)
- **Default provider** for resume tailoring, private candidate profile tasks, project deep-dive prep, and private repository inspection.
- **Hardware Reality Check:** Your system has **RTX 3050 6 GB VRAM** (`6144 MiB`, Driver `610.88`) and **15.71 GB RAM**. The `P6.02` benchmark harness (`docs/OLLAMA_HARDWARE_BENCHMARKS.md`) probes local hardware and benchmarks installed candidate models (`3B`–`4B` Q4 vs `7B` Q4_K_M) for tokens/sec, VRAM fit, and structured JSON reliability before selecting a default.
- Individual downloaded weight licenses are tracked separately from Ollama's MIT runtime license in [docs/FREE_SERVICES_REGISTER.md](FREE_SERVICES_REGISTER.md).

### Tier 2 — Gemini API Free Tier (Optional, Strictly Guarded)
- **Zero-Cost Lock:** Never require billing attachment. Uses only active free-tier models (`gemini-3.5-flash-lite`, `gemini-3.8-flash` / Gemini 3.x Flash family; legacy `gemini-2.5-*` excluded due to Dec 2026 deprecation/routing).
- **Billable Feature Block:** `google_search` (Grounding with Google Search) and all paid-only features remain **disabled in code** (`GEMINI_DISABLE_GROUNDING=true`).
- **Privacy Guard:** Because Google AI Studio Free Tier terms allow human review and model training on prompts/responses:
  - `GEMINI_ALLOW_SENSITIVE_DATA=false` by default.
  - Full resumes, personal contact info (email, phone, address), and private repository source files are blocked from Gemini transmission unless explicitly approved after an on-screen warning (or stripped by deterministic PII redaction).
- **Quota Governor:** Tracks per-minute (RPM), tokens-per-minute (TPM), and daily (RPD) request budgets locally, backs off on `429`, and falls back automatically to Local Ollama or Deterministic mode.
