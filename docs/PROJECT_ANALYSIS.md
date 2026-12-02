# Static Project Code, Dependency, Test & README Claim Analyzer (`P5.03`)

> Synchronized with [GITHUB_INTEGRATION.md](GITHUB_INTEGRATION.md), [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md), [API_DESIGN.md](API_DESIGN.md), and [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).  
> Strict guarantee: **100% static, read-only inspection** — cloned repository scripts, test suites, builds, and binaries are **never** executed.

---

## 1. Security & Integrity Principles

1. **Zero Execution:** Source code analysis (`backend/app/services/project_analyzer.py`) relies exclusively on Python's `ast.parse`, TOML/JSON/text parsing, and path-safe line counting. It never imports repository modules, executes `setup.py`, invokes `pytest`/`vitest`, runs Dockerfiles, or spawns repo binaries.
2. **Symlink Traversal Prevention:** Directory walking never follows symlinks (`followlinks=False`), skips escaping paths (`rel.resolve()` containment check against the repository root), skips heavy build artifacts (`node_modules`, `.venv`, `.git`, `dist`, `build`, `__pycache__`), and bounds per-file read sizes safely.
3. **Manifest vs Actual Usage Separation:** Packages listed in `requirements.txt`, `pyproject.toml`, or `package.json` are cross-referenced against static AST/import statements (`used_in_code` flag + exact `import_evidence` locations). Unimported manifest entries are marked `Declared in manifest only`, never claimed as verified coding experience.
4. **No Inflated / Auto-Confirmed Skills:** Detected skills enter `project_skill_links` as suggestions (`user_confirmed = 0`). Linking a project skill into the Skills Matrix (`skill_evidence`) requires explicit user action via `POST /api/v1/github/repositories/{id}/skills/{link_id}/confirm`.

---

## 2. README Claims vs Code Reality Verification

Claims extracted from `README.md` are verified across five explicit states (`project_readme_claims.verification_status`):

| Verification Status | Meaning |
| :--- | :--- |
| `supported_by_code` | Static AST imports, API route decorators, DB usage, test files, Docker/CI files, or source files corroborate the claimed topics with exact `file:line` citations. |
| `partially_supported` | Part of a multi-part claim is evidenced in code, while another part exists only in a manifest or lacks static proof (e.g., FastAPI present alongside unverified benchmark claims). |
| `no_evidence_found` | Claimed technology or infrastructure has zero supporting files, imports, or manifest declarations. |
| `potentially_inconsistent` | Claim contradicts detected code artifacts (e.g., README claims MongoDB/PostgreSQL while code only configures SQLite). |
| `requires_manual_review` | Quantitative performance, latency, or accuracy claims (e.g., `99.4% accuracy`, `< 12ms real-time`) cannot be proven statically without execution/benchmark verification. |

---

## 3. Versioned Snapshots, Diffs & Personal Attribution

- **Migration:** `0019_project_analysis.sql` adds `project_analysis_snapshots`, `project_languages`, `project_dependencies`, `project_test_evidence`, `project_readme_claims`, `project_code_evidence`, `project_commits`, `project_skill_links`, and `project_contributions`.
- **Snapshot Diffs:** Each re-analysis creates an incremental `snapshot_version` recording `diff_from_previous` (`added_files`, `removed_files`, `modified_files`, `added_dependencies`, `removed_dependencies`, `new_test_files`, `readme_changed`).
- **Tests Detected:** Static test detection checks pytest, unittest, vitest, jest, playwright, and `.github/workflows/*.yml`, tagging every test entry `execution_status = "not_executed_static_only"`.
- **Personal Contribution Attribution:** Users record `ownership_type` (`sole_author`, `primary_maintainer`, `contributor`, `team_project`, `unconfirmed`), `user_role`, `personal_responsibilities`, `implemented_features`, `completion_status`, and `verified_metrics_notes` via `PUT /api/v1/github/repositories/{id}/contribution`.

---

## 4. API Reference (`P5.03`)

- `POST /api/v1/github/repositories/{repo_id}/analyze` — Run pure static analysis on the local shallow clone and create a versioned snapshot.
- `GET /api/v1/github/repositories/{repo_id}/analysis?snapshot_id=...` — Retrieve the latest or historical snapshot bundle, diffs, claims, dependencies, code evidence, commits, skills, and contribution attribution.
- `POST /api/v1/github/repositories/{repo_id}/skills/{link_id}/confirm` — Confirm or revoke linking a detected project skill into `skill_evidence` (`evidence_type = 'project'`).
- `PUT /api/v1/github/repositories/{repo_id}/contribution` — Upsert user-confirmed personal role, responsibilities, implemented features, and completion status.
