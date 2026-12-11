export type NavGroupId = "CORE" | "CAREER" | "INTELLIGENCE" | "SYSTEM";

export interface NavItem {
  id: string;
  label: string;
  path: string;
  group: NavGroupId;
  phaseLabel: string;
  status: "active" | "planned";
  summary: string;
  plannedCapabilities: string[];
}

export const NAV_GROUPS: { id: NavGroupId; label: string }[] = [
  { id: "CORE", label: "WORKSPACE" },
  { id: "CAREER", label: "CAREER" },
  { id: "INTELLIGENCE", label: "INTELLIGENCE" },
  { id: "SYSTEM", label: "SYSTEM" },
];

export const NAV_ITEMS: NavItem[] = [
  {
    id: "overview",
    label: "Overview",
    path: "/",
    group: "CORE",
    phaseLabel: "Phase 1 (Live System) · Phase 3 (Full KPIs)",
    status: "active",
    summary:
      "Live system health, SQLite database diagnostics, disk headroom, and milestone readiness.",
    plannedCapabilities: [
      "Live API, database, and external vault status",
      "Phase 3: Funnel conversion, due follow-ups, and eligible job queue",
    ],
  },
  {
    id: "jobs",
    label: "Job Discovery",
    path: "/jobs",
    group: "CORE",
    phaseLabel: "Phase 2 (Active) · Phase 4 (ATS Feeds)",
    status: "active",
    summary:
      "Manual URL/JD/CSV import, permitted ATS feeds (Greenhouse/Lever/Ashby), eligibility check, and explainable fit scoring.",
    plannedCapabilities: [
      "Import job from URL or pasted JD text",
      "Deterministic Civil/2027/CGPA/YOE eligibility check",
      "Transparent +/- job-fit score breakdown",
      "Multi-signal job deduplication",
    ],
  },
  {
    id: "applications",
    label: "My Applications",
    path: "/applications",
    group: "CORE",
    phaseLabel: "Phase 2 + Phase 11 (Complete P11.01–P11.03)",
    status: "active",
    summary:
      "16-state application lifecycle tracker with immutable application_events history, read-only ATS form analyzer, approval-gated autofill runner, and submission verification proof capture.",
    plannedCapabilities: [
      "State transition validation across 16 hiring stages",
      "Append-only application_events timeline & follow-up due date rules",
      "P11.01 read-only Greenhouse/Lever/Ashby form inspector & candidate mapping",
      "P11.02–P11.03 approval-gated autofill, confirmation ID extraction & screenshot proof",
    ],
  },
  {
    id: "follow-ups",
    label: "Follow-Ups",
    path: "/follow-ups",
    group: "CORE",
    phaseLabel: "Phase 2 (Active)",
    status: "active",
    summary:
      "Timezone-aware follow-up rules, overdue/due-today queues, snooze, reschedule, and stage reminders.",
    plannedCapabilities: [
      "Daily overdue & due-today queue (Asia/Kolkata)",
      "Stage-aware reminder suggestions respecting company notes",
      "Non-destructive stale marking after stage transitions",
    ],
  },
  {
    id: "companies",
    label: "Companies",
    path: "/companies",
    group: "CORE",
    phaseLabel: "Phase 2 (Active) · Phase 6 (Research)",
    status: "active",
    summary:
      "Company directory synced with D:\\JobOS_Data\\Companies\\ workspaces, requirements, and contacts.",
    plannedCapabilities: [
      "Automatic company workspace creation on demand",
      "Path-jailed company document browser",
      "Company-specific contacts and notes",
    ],
  },
  {
    id: "interviews",
    label: "Interview Center",
    path: "/interviews",
    group: "CORE",
    phaseLabel: "Phase 9 (Complete · P9.01–P9.03)",
    status: "active",
    summary:
      "Evidence-backed project deep-dive builder, strict 1-question-at-a-time mock interviewer, category scoring rubrics, post-submission ideal reveals, and multi-sample weak-topic tracking.",
    plannedCapabilities: [
      "30s / 2m project walkthroughs, trade-offs & verified architecture",
      "Strict 1-question mock interviews with weighted rubrics & weak-topic sync to Shared Learning Tracks",
    ],
  },
  {
    id: "networking",
    label: "Networking",
    path: "/networking",
    group: "CORE",
    phaseLabel: "Phase 10 (Complete · P10.01–P10.02)",
    status: "active",
    summary:
      "Recruiter, hiring manager, alumni, and referral contact directory with deduplication, chronological interactions, follow-up scheduling, and truthful copy/export outreach drafting.",
    plannedCapabilities: [
      "Contact lifecycle tracking, deduplication review & audit-logged interaction timeline",
      "Evidence-grounded outreach & follow-up drafter (copy/export + explicit send confirmation only)",
    ],
  },
  {
    id: "profile",
    label: "My Profile",
    path: "/profile",
    group: "CAREER",
    phaseLabel: "Phase 2 (Active)",
    status: "active",
    summary:
      "Dynamic Candidate Profile and Education editor (never hardcoded into application logic).",
    plannedCapabilities: [
      "Editable education, CGPA, batch year, and role targets",
      "Location and work-mode preferences",
    ],
  },
  {
    id: "skills",
    label: "My Skills",
    path: "/skills",
    group: "CAREER",
    phaseLabel: "Phase 2 (Active) · Phase 8 (Assessments)",
    status: "active",
    summary:
      "Evidence-backed skills inventory using standardized L0–L5 proficiency levels and practical validations.",
    plannedCapabilities: [
      "L0–L5 skill matrix linked to concrete evidence",
      "Quiz and practical assessment history",
    ],
  },
  {
    id: "learning",
    label: "Learning Plans",
    path: "/learning",
    group: "CAREER",
    phaseLabel: "Phase 8 (Active · P8.01–P8.03)",
    status: "active",
    summary:
      "Cross-job recurring skill gap analysis, deduplicated shared learning tracks, offline assessments, and adaptive study planner.",
    plannedCapabilities: [
      "One shared track per skill across N target companies",
      "Daily and weekly adaptive preparation schedule",
    ],
  },
  {
    id: "projects",
    label: "GitHub Projects",
    path: "/projects",
    group: "CAREER",
    phaseLabel: "Phase 5 (Active)",
    status: "active",
    summary:
      "Verified portfolio inventory for vansh-kumar-007 inspecting actual code, tests, and commits rather than README claims alone.",
    plannedCapabilities: [
      "GitHub REST API sync + shallow local repository inspection",
      "Role-aware project relevance ranking",
    ],
  },
  {
    id: "certifications",
    label: "Certifications",
    path: "/certifications",
    group: "CAREER",
    phaseLabel: "Phase 5 (Active)",
    status: "active",
    summary:
      "Credentials tracker distinguishing genuinely free courses/certificates from paid exams.",
    plannedCapabilities: [
      "Free vs paid exam cost tracking",
      "Skill-gap aligned certification recommendations",
    ],
  },
  {
    id: "resumes",
    label: "Resume Vault",
    path: "/resumes",
    group: "CAREER",
    phaseLabel: "Phase 5 (Ingestion Active) · Phase 7 (Tailoring)",
    status: "active",
    summary:
      "Original PDF/LaTeX master resume storage, static consistency checks, and fact review.",
    plannedCapabilities: [
      "Preserve original LaTeX layout and typography",
      "Evidence-traced bullet adjustments & keyword coverage report",
      "PDF text, hyperlink, spelling, and page-count checks",
    ],
  },
  {
    id: "resources",
    label: "Resources",
    path: "/resources",
    group: "CAREER",
    phaseLabel: "Phase 6 (Active · P6.04)",
    status: "active",
    summary:
      "Deduplicated resource catalog and SHA-256 conflict-guarded 06_Resources workspace synchronization.",
    plannedCapabilities: [
      "Free / Freemium / Paid distinction & URL deduplication",
      "Bidirectional company 06_Resources sync without overwriting local files",
    ],
  },
  {
    id: "research",
    label: "Company Research",
    path: "/research",
    group: "INTELLIGENCE",
    phaseLabel: "Phase 6 (Active · P6.03)",
    status: "active",
    summary:
      "Source-cited company intelligence marked Verified, Likely, or Unverified with prompt-injection quarantine.",
    plannedCapabilities: [
      "Mandatory source URL and verification date per claim",
      "Tech stack, products, and hiring practice notes",
    ],
  },
  {
    id: "agents",
    label: "AI Agents",
    path: "/agents",
    group: "INTELLIGENCE",
    phaseLabel: "Phase 6 (Active · P6.01)",
    status: "active",
    summary:
      "Central orchestrator controls, Deterministic / Ollama / Gemini Free provider routing, and outbound PII consent gate.",
    plannedCapabilities: [
      "Deterministic / Local Ollama / Opt-In Gemini Free routing",
      "Explicit PII approval gate & zero-cost Search Grounding lock",
    ],
  },
  {
    id: "insights",
    label: "Market Insights",
    path: "/insights",
    group: "INTELLIGENCE",
    phaseLabel: "Phase 8 + Phase 12 (Active)",
    status: "active",
    summary:
      "Recurring skill demand, role-category breakdown, vault gap checks, and structured requirement patterns aggregated from tracked JDs.",
    plannedCapabilities: [
      "Most requested canonical skills (mandatory vs preferred) across analyzed jobs",
      "Role demand, structured eligibility patterns, and learning track links",
    ],
  },
  {
    id: "analytics",
    label: "Analytics",
    path: "/analytics",
    group: "INTELLIGENCE",
    phaseLabel: "Phase 12 (Active · P12.01–P12.02)",
    status: "active",
    summary:
      "Application funnel conversion, role/source/resume-version performance, response times, and transparent Readiness/Competitiveness/Pipeline Health indicators.",
    plannedCapabilities: [
      "Conversion rates with numerators, denominators & coverage",
      "Readiness, Competitiveness, and Pipeline Health indicators",
    ],
  },
  {
    id: "activity",
    label: "Agent Activity",
    path: "/activity",
    group: "SYSTEM",
    phaseLabel: "Phase 6 (Active · P6.01)",
    status: "active",
    summary:
      "Searchable SQLite agent_runs & append-only agent_run_events ledger with outbound approval queue & privacy block explanations.",
    plannedCapabilities: [
      "Full provenance for every automated or AI-assisted step",
    ],
  },
  {
    id: "settings",
    label: "Settings",
    path: "/settings",
    group: "SYSTEM",
    phaseLabel: "Phase 1 (Active)",
    status: "active",
    summary:
      "Non-secret runtime settings, external data/cache path diagnostics, and safe preference updates.",
    plannedCapabilities: [
      "Live environment & E: cache path verification",
      "Theme and non-secret preference persistence",
    ],
  },
  {
    id: "backups",
    label: "Backups",
    path: "/backups",
    group: "SYSTEM",
    phaseLabel: "Phase 12 (Active · P12.03)",
    status: "active",
    summary:
      "Atomic SQLite hot backups, D:\\JobOS_Data snapshots, SHA-256 restore drills, CSV/JSON export, security audit, and release verification.",
    plannedCapabilities: [
      "One-click backup creation & checksum verification",
      "Database restore drill, CSV/JSON export & security audit",
    ],
  },
];
