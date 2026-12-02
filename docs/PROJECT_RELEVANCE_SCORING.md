# Project-to-Job Relevance Scoring (`P5.04`)

> Synchronized with [PROJECT_ANALYSIS.md](PROJECT_ANALYSIS.md), [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), [API_DESIGN.md](API_DESIGN.md), and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).  
> Strict guarantee: **100% deterministic, zero LLM calls, bounded `0`–`100` math** — never modifies original `.pdf` or `.tex` resume files.

---

## 1. Formula Overview (`proj_rank_v1.0`)

Every statically analyzed non-excluded repository (`project_analysis_snapshots`) is evaluated against a saved job's deduplicated structured requirements (`job_requirements` or `extracted_skills_json` fallback) and job description tokens using six explicit factors summing to **100.0 maximum points**:

| Factor Key | Label | Max Weight | Evidence Rules |
| :--- | :--- | :---: | :--- |
| `required_skill_match` | Required Job Skill Match | `40.0` | Deduplicated canonical match across mandatory requirements. Verified code usage (AST imports, detected frameworks/databases, source code evidence, confirmed skill links) earns **1.0x**; manifest-only declarations (`used_in_code = false`) earn **0.45x** with an explicit caution flag. Whole-token boundary matching prevents false substring collisions (e.g., `go` vs `django`, `sql` vs `nosql`). |
| `preferred_stack_alignment` | Preferred & Extended Stack | `15.0` | Matches preferred/optional job requirements and secondary JD whole-word tech tokens without double counting mandatory requirements. |
| `domain_architecture_alignment` | Domain & Architecture Fit | `15.0` | Maps role domain (`llm_applied_ai`, `ai_ml`, `data_science`, `full_stack`, `backend`, `frontend`, `automation`) against repository category, architecture, and detected backend/frontend modules (`15.0` direct, `10.5` adjacent, `1.5` divergent). |
| `code_quality_and_claim_integrity` | Code Reality, Tests & README Integrity | `15.0` | Scores static entry points / REST route handlers (`+4.0`), module/storage depth (`+4.0`), static tests / CI files (`+4.0`, annotated *never executed*), and README claim consistency (`+3.0` if code-supported; `-2.0` deduction if `potentially_inconsistent`). |
| `contribution_confidence` | Personal Contribution & Completion | `10.0` | Rewards confirmed personal attribution (`project_contributions`: `sole_author`/`primary_maintainer` `+5.0`, `completed` `+4.0`, `important` flag `+1.0`); conservative baseline (`3.5`) when unconfirmed. |
| `recency_and_activity` | Recency & Maintenance | `5.0` | Scores `pushed_at` / latest commit recency (`<= 90d` -> `5.0`, `<= 180d` -> `4.0`, `<= 365d` -> `3.0`); archived repositories receive `0.5`. |

---

## 2. Recommendation Guardrails, States & Tiers

- **Unavailable State (`unavailable_no_analyzed_projects`):** Returned cleanly if `0` non-excluded analyzed repositories exist, instructing the user to clone and analyze repositories before ranking.
- **No Strong Match (`no_strong_match`):** Returned if analyzed repositories exist, but zero clear the resume recommendation gate (`relevance_score >= 35.0`, not archived, and at least one verified/partial skill or adjacent domain fit).
- **Confidence Tiers:** `strong_match` (`>= 65.0`), `moderate_match` (`>= 40.0`), `weak_match` (`>= 20.0`), `low_relevance` (`< 20.0`).
- **Resume-Tailoring Traceability (`tailoring_brief`):** Collects top `<= 5` recommended repositories (`recommended_for_resume = true`), code-cited `verified_talking_points` (only from AST/code evidence, confirmed contributions, and `supported_by_code` README claims — never unverified claims), `caution_notes`, and uncovered `portfolio_skill_gaps` ready for Phase 7 resume tailoring.

---

## 3. API & Persistence (`0020_project_relevance_ranking.sql`)

- **Tables:** `job_project_ranking_runs`, `job_project_rankings`, `job_project_ranking_factors`.
- **Endpoints:**
  - `POST /api/v1/jobs/{job_id}/projects/rank` — Compute & persist a deterministic ranking snapshot (`top_n`, `include_archived`).
  - `GET /api/v1/jobs/{job_id}/projects/ranking` — Fetch the latest stored ranking snapshot and factor ledger.
