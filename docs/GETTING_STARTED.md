# Getting Started with JOB OS

> **Purpose:** Concise beginner guide explaining how the Overview Command Center, Career Vault, Market Insights, Learning Plans, Readiness Indicators, Resume Tailoring, Applications, and Backups work together on your local machine (`₹0`, zero synthetic data).

---

## 1. What the Overview Dashboard Does (`/`)

The **Overview (`/` — Daily Career Command Center)** answers five daily questions strictly from your local SQLite database:
1. **What is incomplete in setup?** The collapsible **Getting Started with JOB OS** checklist calculates step completion live from real records (e.g., whether your profile, verified skills, resume pair, analyzed repositories, jobs, applications, and backups exist — never marking incomplete manual prerequisites complete).
2. **Where does the pipeline stand?** The **6 KPI Cards** (`Total Jobs`, `Eligible Jobs`, `Submitted Apps`, `Interviews Reached`, `Offers`, `Follow-Ups Due`) show exact counts and `7d` trend deltas. Hover any `?` badge for its definition.
3. **Why are numbers empty on first launch?** A fresh vault starts cleanly with `0` jobs, `0` applications, and zero synthetic data. Zero-denominator conversion rates display `Unavailable` rather than fabricated percentages.
4. **What needs action today?** **Daily Action Queue** lists overdue and due-today `Asia/Kolkata` reminders alongside applications needing updates.
5. **Which jobs should I inspect next?** **Eligible Opportunities** prioritizes unapplied eligible jobs (while keeping missing-criteria jobs under review rather than falsely rejecting them).

Use **Quick Jump** links at the top of Overview to move directly to **Jobs**, **Applications**, **Resume Vault**, **Learning**, **Interviews**, **Networking**, **Market Insights**, **Analytics**, and **Backups**.

---

## 2. Recommended Workflow Order

Follow the 17-step checklist on `/` in dependency order:
1. **Vault Foundation (Essential First):** Complete **My Profile (`/profile`)**, add **Education & Certifications (`/profile`, `/certifications`)**, and record honest `L0`–`L5` skills with **Verified Evidence (`/skills`)**.
2. **Originals & Code Truth (Recommended / Before Applying):** Upload your `.pdf` + `.tex` pair in **Resume Vault (`/resumes`)** (after running the one-time `P7.01` Tectonic bundle warm-up on `E:`), and run **GitHub Projects (`/projects`)** static analysis so JOB OS reads actual code/tests/commits rather than guesses.
3. **Import & Evaluate Roles (Essential):** Import real JDs on **Job Discovery (`/jobs`)** via safe URL fetch, raw JD paste, Greenhouse/Lever/Ashby connectors, free public feeds, or CSV import, then inspect **Requirements (`P2.05`)**, **Eligibility (`P2.06`)**, and **Fit Breakdown (`P2.07`)** on `/jobs/:jobId`.
4. **Tailor, QA & Approve Resume Before Applying:** On `/jobs/:jobId`, review **Resume Intelligence (`P7.02`)**, generate evidence-backed **LaTeX Tailoring (`P7.03`)**, check **Offline PDF QA (`P7.04`)**, formally **Approve & Release (`P7.05A`)**, and optionally generate a **Cover Letter (`P7.05B`)**.
5. **Apply, Track & Follow Up:** Start a tracked application in `/applications` (`16` lifecycle states backed by immutable `application_events`), optionally use the approval-gated browser helper (`P11.01`–`P11.03` — final Submit click is always yours), and track follow-ups (`/follow-ups`) and contacts (`/networking`).

---

## 3. How Market Insights, Learning Plans, and Analytics Differ

| Page | Primary Question Answered | Scope & Rules |
| :--- | :--- | :--- |
| **Market Insights (`/insights`)** | *What skills and criteria appear most frequently in the jobs I am tracking?* | Read-only demand across **your tracked JDs with extracted requirements**. Deduplicates repeated mentions within one JD, keeps mandatory vs preferred separate, excludes unextracted jobs from % denominators, shows role groupings (`Unclassified` separate), and links to Learning Plans. **Not a global labor-market report.** |
| **Learning Plans (`/learning`)** | *What should I study next across those gaps, and what is my daily study plan?* | Aggregates cross-job recurring skill gaps (`P8.01`), builds one deduplicated strictly `₹0` **Shared Learning Track** per skill (`P8.02`), grades offline assessments without auto-promoting `L0`–`L5` (`P8.03`), and plans study sessions. |
| **Analytics (`/analytics`)** | *How are my applications converting, responding, and progressing over time?* | Measures funnel stage transitions, role/source/resume-version outcomes, recorded response times (`P12.01`), and the 3 separate **Readiness Indicators** (`P12.02`). |

---

## 4. Interpreting Readiness Indicators (`/analytics?tab=readiness`)

JOB OS intentionally refuses to hide progress inside one opaque score or fake ATS score. It shows three separate deterministic gauges:
- **Preparation Readiness (`readiness_v1.0`):** Vault completeness (profile, verified skills, resume compile/QA, assessed gaps, analyzed repos, verified project pitches). Unverified drafts never inflate this score.
- **Role Competitiveness (`competitiveness_v1.0`):** How strongly your verified skills & projects match requirements in a chosen role category (displays `Not enough data` when fewer than minimum extracted jobs exist).
- **Pipeline Health (`pipeline_health_v1.0`):** Momentum, overdue follow-ups, and stale applications; distinguishes zero recorded responses cleanly from rejections, and stays neutral when paused intentionally.

---

## 5. Preserving Your Records via Backups (`/backups`)

- **Create Verified Snapshots:** Use **Backups (`/backups`)** or run `D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup` (cwd: `D:\JobOS\backend`) to create WAL-safe hot SQLite + Vault backups under `D:\JobOS_Data\System\Backups\vault_backups\` with `manifest.json` SHA-256 verification.
- **Periodic Scheduled Backups:** Register `D:\JobOS\backend\.venv\Scripts\python.exe -m app.cli_backup` in Windows Task Scheduler manually (see [FINAL_HANDOVER.md](../FINAL_HANDOVER.md)).
- **Verify Safely:** Periodically run **Isolated Staging Drill** or **Restore to New Directory** under `/backups` — neither touches live data. CSV/JSON exports exclude binaries, `.tex` templates, API keys, and cookies, so always rely on Backups for full recovery.
