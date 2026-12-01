# UI & Design System — JOB OS

## 1. Visual Identity: Heritage & Forest

JOB OS uses an editorial, high-clarity, desktop-first aesthetic tailored for daily focus rather than generic blue AI SaaS styling:

| Token | Hex | Usage |
| :--- | :--- | :--- |
| **Deep Charcoal** | `#292D28` | Primary text (light mode), dark mode canvas, navigation anchor |
| **Forest Green** | `#354C3C` | Primary actions, active sidebar item, primary funnel & positive indicators |
| **Sage** | `#879078` | Secondary borders, muted tags, subtle progress bars, metadata chips |
| **Warm Beige** | `#E9E2D0` | Primary light-mode surface canvas & warm card containers |
| **Earth Brown** | `#754B39` | Priority badges, gap/review warnings, accent highlights |

- **Light & Dark Modes:** Warm Beige (`#E9E2D0`) / Soft Parchment light mode as primary default, with Deep Charcoal (`#292D28`) dark mode toggle persisted in `settings`.
- **Typography & Density:** Clean sans-serif UI (`Inter` / system fallback) + crisp tabular monospace (`JetBrains Mono` / `Cascadia Mono` fallback) for scores, dates, commit hashes, and SQL counts. No excessive gradients, glowing cards, or giant hero banners.

---

## 2. Sidebar Navigation & Functional Route Map

Matches the exact structure defined in Part 8 of the project specification:

| Group | Route | Phase Activated | Core Capability |
| :--- | :--- | :--- | :--- |
| *(Core)* | **Overview** (`/`) | Phase 3 | Live KPI cards, application funnel, due follow-ups, eligible queue, recent agent activity |
| | **Job Discovery** (`/jobs`) | Phase 2 (Manual) + 4 (Feeds) | URL/JD/CSV import, ATS feed sync, filterable job table, eligibility & `+/-` fit score drawer |
| | **My Applications** (`/applications`) | Phase 2 | Kanban/table tracker across 16 states, immutable event timeline, follow-up scheduler |
| | **Companies** (`/companies`) | Phase 2 + 6 | Company directory, synced `D:\JobOS_Data\Companies\` file viewer, contacts |
| | **Interview Center** (`/interviews`) | Phase 9 | 1-question mock simulator, project deep dives, scorecards & weak-topic log |
| **CAREER** | **My Profile** (`/profile`) | Phase 2 | Dynamic Candidate Profile & Education editor |
| | **My Skills** (`/skills`) | Phase 2 + 8 | `L0`–`L5` proficiency matrix, evidence attachments, quiz validations |
| | **Learning Plans** (`/learning`) | Phase 8 | Shared cross-job skill tracks, study queue, resources |
| | **GitHub Projects** (`/projects`) | Phase 5 | Verified `vansh-kumar-007` project inventory & code-vs-README audit |
| | **Certifications** (`/certifications`) | Phase 5 | Credentials tracker distinguishing free courses vs paid exams |
| | **Resume Vault** (`/resumes`) | Phase 5 + 7 | Master `.pdf`/`.tex` viewer, tailored diffs, PDF QA checklist, approval controls |
| **INTELLIGENCE** | **Company Research** (`/research`) | Phase 6 | Cited company intelligence reports (`Verified` / `Likely` / `Unverified`) |
| | **AI Agents** (`/agents`) | Phase 6 | Orchestrator control panel, Ollama benchmark status, Gemini privacy/quota toggles |
| | **Market Insights** (`/insights`) | Phase 8 + 12 | Recurring skill demand across saved jobs |
| | **Analytics** (`/analytics`) | Phase 12 | Funnel conversion, source/resume performance, transparent readiness indicators |
| **SYSTEM** | **Agent Activity** (`/activity`) | Phase 6 | Searchable `agent_runs` execution ledger |
| | **Settings** (`/settings`) | Phase 1 | Path status (`JOBOS_DATA_DIR`, `E:` caches), AI provider defaults, follow-up rules |
| | **Backups** (`/backups`) | Phase 12 (Basic in Phase 1) | One-click backup, SHA-256 verification, CSV/JSON export, restore |

---

## 3. UI Engineering Standards

- **Zero Dead Buttons:** Routes for future phases remain clearly labeled or disabled/scoped until their milestone is implemented; no fake interactive buttons or dummy charts in completed milestones.
- **Explicit States on Every View:** Skeleton/spinner loading, clear inline error banners with retry, meaningful empty states with primary CTA (e.g., *"Import your first job URL or JD"*), and confirmation dialogs before destructive/external actions (deleting records, Gemini PII transmission, Playwright submission).
- **Accessible & Keyboard-Friendly:** Focus rings, semantic headings, ESC-closable drawers, quick-search shortcut (`Ctrl+K` / `/`).
