# Product Requirements — JOB OS

## 1. Delivery Tiers

To deliver real daily value early without sacrificing long-term architecture:

1. **Tier 1 — Early Usable Core (Phases 1–3):** Foundation + Editable Profile/Skills + Manual Job URL/JD Import + Auto Company Folder Creation + Requirements Parsing + Deterministic Eligibility & Explainable Fit Score + Application Status & Event History + Follow-Up Reminders + Real Database-Backed Dashboard.
2. **Tier 2 — Complete Daily Driver / MVP (Phases 4–7):** Automated Public ATS/Feed Discovery & Dedup + Original Resume & GitHub Portfolio Inspection (`vansh-kumar-007`) + Cited Company Research + Original-Format LaTeX Tailored Resume Generation & PDF QA.
3. **Tier 3 — Full Career Operating System (Phases 8–12):** Shared Skill Learning Tracks & Quizzes + Interactive Mock Interview Center + Networking Outreach + Approval-Gated Playwright Autofill + Conversion & Readiness Analytics + Full Backups/Hardening.

---

## 2. Functional Requirements by Module

### Module A — Master Dashboard (Phase 3)
- Display real SQL-computed counts: total jobs discovered, shortlisted, applied, recruiter responses, assessments, interviews, rejections, offers.
- Show upcoming interviews, due follow-ups, today's tasks, active skill gaps, new eligible jobs, priority companies, and recent `agent_runs` logs.
- Visualize application funnel, weekly submission velocity, response/interview conversion rates, and learning progress.
- Zero static dummy metrics.

### Module B — Job Discovery & Fit Engine (Phase 2 Manual + Phase 4 Automated)
- **Permanent Manual Workflow:** Import via pasted URL, pasted raw JD text, or CSV bulk upload.
- **Automated Free Sources:** Greenhouse, Lever, Ashby, Remotive, Himalayas, Jobicy RSS, The Muse, public RSS/JSON-LD career feeds, and optional personal-tier Adzuna (`in`). Never bypass auth, CAPTCHAs, or scraping bans.
- **Filtering:** Title, company, location, work mode, YOE (`0`, `0–1`, `0–2`, fresher), degree/branch/CGPA constraints, batch year, skills, compensation, type (intern/FT), deadline, posted date, source.
- **Deduplication:** Multi-signal matching on normalized `(company, title, location, external_job_id, canonical_url)` while retaining all source URLs in `job_sources`.
- **Explainable Eligibility & Fit Score:** Deterministic breakdown showing exact pass/fail eligibility rules (e.g., `"Requires CS/IT only — review needed"` vs `"All B.Tech / 2027 eligible"`) and transparent `+/-` point contributions across skills, project evidence, degree, batch, YOE, location, and prep gap.

### Module C & D — Company Intelligence & Workspace Management (Phase 2 Folders + Phase 6 Research)
- Auto-create `D:\JobOS_Data\Companies\<Company_Slug>\` whenever a company or saved job is added (`00_Company_Intelligence/` through `10_Notes/` + `company.json`), creating folders lazily/cleanly without spammy dummy files.
- Store researched company facts (overview, products, business model, stack, engineering culture, hiring notes, contacts, interview notes) with mandatory `source_url`, `researched_at`, `verified_at`, `excerpt`, and confidence tag (`Verified`, `Likely`, `Unverified`).
- Never treat anonymous forum rumors as confirmed policy.

### Module E — Resume Intelligence (Phase 5 Ingestion + Phase 7 Tailoring)
- Ingest user's authoritative `.pdf` (visual reference) and `.tex` (editable source) into `D:\JobOS_Data\Career_Vault\Master_Resume\`.
- Workflow: Parse JD → extract mandatory/preferred keywords → query Career Vault & verified GitHub projects → rank projects → map matching evidence → surface missing skill gaps → tailor `.tex` preserving original design/typography/spacing → compile PDF via portable LaTeX → run PDF QA (text extraction, link checks, page limit, spelling, keyword coverage report) → save in company `02_Resume/` folder → await explicit approval.
- Mandatory traceability: every `resume_versions` record binds to `job_id`, `jd_snapshot`, `changes_made`, `supporting_evidence_ids`, `approval_status`.

### Module F — GitHub Portfolio Intelligence (Phase 5)
- Inspect `vansh-kumar-007` via GitHub REST API + shallow local clones in `D:\JobOS_Data\Career_Vault\GitHub_Projects\`.
- Analyze actual source trees, dependencies, tests, commit cadence, live links, and README accuracy (never trust unverified README claims).
- Classify projects (`AI/ML`, `LLM/Applied AI`, `Backend`, `Frontend`, `Full-stack`, `Data Science`, `Automation`, `Other`) and generate verified interview-readiness artifacts (30s pitch, 2m walkthrough, architecture decisions, trade-offs, limitations, deep Q&As).

### Module G, H, I, J — Career Vault, Skills, Learning, Resources & Certifications (Phase 2 Core + Phase 8 Tracks)
- Centralized editable profile (education, CGPA, batch, skills, internships, achievements, certifications).
- Skill proficiency scale `L0`–`L5` backed by `skill_evidence` and `skill_assessments` (quizzes/practical validation — never AI-invented proficiency).
- **Shared Learning Tracks:** Deduplicated per skill across companies (e.g., one SQL track linked to all jobs requesting SQL), tracking resources, practice, quiz scores, revision dates, and weak areas.
- Prioritize genuinely free learning resources & distinguish free courses vs paid exams in Certifications.

### Module K, L, M, O — Application Lifecycle, Automation, Networking & Reminders (Phase 2 Core + Phase 10–11)
- Canonical 16-state application lifecycle (`discovered`, `shortlisted`, `preparing`, `ready_to_apply`, `applied`, `assessment`, `recruiter_screening`, `technical_interview`, `hr_interview`, `final_round`, `offer`, `rejected`, `ghosted`, `withdrawn`, `job_closed`, `on_hold`), paired with orthogonal `outcome_disposition` (`none`, `offer_pending`, `offer_accepted`, `offer_declined`) and `attention_flag` (`none`, `no_response`, `deadline_approaching`) so offer decisions and recruiter stalls preserve exact stage fidelity.
- Append-only `application_events` history enforced with database `BEFORE UPDATE`/`BEFORE DELETE` abort triggers (no silent overwriting or deletion of past state transitions).
- Configurable follow-up rules and deadline reminders.
- **Automation (`Playwright`):** Three explicit modes (`copilot`, `approval_gated` [default], `limited_autopilot`), defaulting strictly to `approval_gated`. Auto-halts on OTP, CAPTCHA, legal declarations, ineligible jobs, or duplicate applications; records screenshots and confirmation IDs.
- Contact manager & truthful personalized outreach templates (no spam automation).

### Module N — Interview Preparation Center (Phase 9)
- Interactive 1-question-at-a-time mock interviews (Technical, Python, SQL, ML, Backend, CS Fundamentals, HR, Project Deep Dives): prompt → user answer → evaluation → follow-up → rubric score → improvement feedback → ideal answer reveal.
- Persist full transcripts, scores, and weak topics in SQLite + `D:\JobOS_Data\Interview_Records\`.

### Module P — Analytics & Transparent Placement Indicators (Phase 12)
- Funnel rates, role/company/location/source/resume-version conversion comparisons, response-time distributions, recurring skill gaps.
- Transparent non-hallucinated indicators (`Career Readiness`, `Application Competitiveness`, `Pipeline Health`), withholding statistical probability forecasts until sufficient historical sample size exists and always displaying `n`, assumptions, and uncertainty.

---

## 3. Mandatory Data Protection & Traceability Rules

1. Every `resume_versions` row must link to an explicit `job_id`.
2. Every `applications` mutation must append an immutable `application_events` record.
3. Every AI-generated candidate claim must link to concrete `skill_evidence` / `project_id` / `certification_id` records.
4. Every externally sourced company fact must store `source_url` + `confidence_level` + `verified_at`.
5. Every orchestrator/agent task must write a structured `agent_runs` log.
6. Every API/DB write passes Pydantic + SQLite foreign-key/transaction validation.
7. One-click + scheduled SQLite `.backup()` + workspace snapshots with SHA-256 verification and CSV/JSON export.
