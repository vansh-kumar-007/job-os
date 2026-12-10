# JOB OS — Skill Assessments & Adaptive Study Planner (`P8.03`)

> **Module Status:** Verified (`0033_assessments_and_study_planner.sql`)  
> **Services:** `backend/app/services/assessments_service.py` · `backend/app/services/study_planner_service.py`  
> **Router:** `/api/v1/learning/assessments*` · `/api/v1/learning/planner*` · `/api/v1/learning/progress`

---

## 1. Offline-First Assessment Engine (`assessments_service.py`)

### Question Types & Source Separation
- **Deterministic Objective Checks:** `mcq` (single key), `multi_select` (exact set match), and `true_false` (`true`/`false`) are graded deterministically in Python (`assessments_service.evaluate_assessment_attempt`) via `AgentOrchestrator` task `assessments.evaluate_attempt`.
- **Self-Evaluated Practical Checks:** `self_eval_short` questions require an explicit rubric (`rubric_text`), record self-reflection notes separately (`self_eval_count` / `self_eval_passed_count`), and NEVER count toward automated objective mastery scores.
- **Provenance & AI Draft Isolation:** Questions carry `question_source` (`curated_offline` | `user_authored` | `ai_draft`) and `user_reviewed`. Optional Ollama drafting (`POST /api/v1/learning/assessments/{id}/draft-ollama`, task `assessments.draft_questions_ollama`) sends **zero candidate PII** (only canonical technical topic and subtopic), fails gracefully if Ollama is unavailable, and flags every generated draft as `question_source = 'ai_draft'` and `user_reviewed = false`.

### Frozen Versioned Snapshots
- Editing a question (`PATCH /api/v1/learning/assessments/{id}/questions/{qid}`) increments `version_tag` (`1 -> 2`).
- Every submitted attempt freezes `question_snapshots_json` at grading time so historical scorecards never drift if questions change later.

### Truthful Proficiency Discipline (Zero Auto-Promotion)
- Passing an assessment (`objective_score_pct >= passing_score_pct`) sets `passed_threshold = true`, detects any weak subtopics (`< passing_score_pct`), and proposes a bounded `recommended_level` (`L4`/`L5` always require real project/code evidence).
- `skill_assessment_attempts.skill_level_auto_promoted` is constrained at SQLite level (`CHECK(skill_level_auto_promoted = 0)`).
- Official `skills.proficiency_level` updates ONLY when the candidate explicitly invokes `POST /api/v1/learning/assessments/attempts/{attempt_id}/confirm-proficiency`, which records a `skill_proficiency_history` transition and attaches an `assessment` evidence item (`user_declared`).

---

## 2. Deterministic Adaptive Study Planner (`study_planner_service.py`)

### Timezone & Strict Capacity Caps
- Reads configured timezone (default `Asia/Kolkata`) from `study_planner_preferences` / `settings`, converting timestamps cleanly with `today_in_timezone`.
- Enforces `daily_target_minutes <= max_daily_minutes`, `weekly_target_minutes`, `preferred_days`, and skips all listed `unavailable_dates`.
- Respects track module prerequisite order (`prerequisite_module_id`) so dependent modules never schedule before prerequisites.
- Prioritizes high-impact cross-job gap tracks and **weak quiz subtopics** (`session_type = 'revision'`). Every session stores an explicit `selection_reason`.

### Honest Budget Shortfall Detection
- When active track backlog + revision work exceeds the schedulable minute budget across the requested horizon, `generate_study_plan` and `replan_study_schedule` set `budget_shortfall = true` and populate `unscheduled_backlog_minutes` + `shortfall_notice` instead of silently overstuffing daily sessions.

### Preview-Before-Apply Adaptive Replan & History Protection
- `POST /api/v1/learning/planner/replan` accepts `apply: false` (dry-run diff preview) before `apply: true` (`study_planner.rebalance_plan`).
- Replanning preserves **100% of completed sessions**, **100% of skipped history**, and **all future sessions with `is_manually_edited = true`** (subtracting manual durations from day capacities cleanly). Past incomplete sessions become `rescheduled`.
- Significant audit actions write to SQLite trigger-protected append-only `study_planner_audit_logs`.

---

## 3. Strictly Separated Progress Signals (`GET /api/v1/learning/progress`)

JOB OS never collapses activity checkboxes into fake competency. `GET /api/v1/learning/progress` reports four independent columns per skill:
1. **Track Module Progress** (`completed_modules / total_modules` and `module_completion_pct`).
2. **Completed Study Activity** (`study_minutes_completed`, `study_sessions_completed`).
3. **Objective Assessment Performance** (`latest_quiz_score_pct`, `latest_quiz_passed`, `weak_subtopics_count`).
4. **Official Skills Matrix & Evidence** (`official_proficiency_level` `L0`–`L5`, `verified_evidence_count`, `unconfirmed_recommended_level`).
