# JOB OS — Evidence-Backed Project Deep-Dive Builder (`P9.01`)

> **Module Status:** Verified (`0034_project_deep_dives.sql`)  
> **Service:** `backend/app/services/project_deep_dive_service.py` · **Router:** `/api/v1/interviews*` · **Orchestrator Task:** `project_deep_dive.generate` · **UI:** `/interviews`

---

## 1. Objective & Truthfulness First

`P9.01` builds editable interview preparation packets grounded **strictly** in existing JOB OS portfolio records (`github_repositories`, `github_clone_records`, `project_analysis_snapshots`, `project_languages`, `project_dependencies`, `project_test_evidence`, `project_readme_claims`, `project_code_evidence`, `project_contributions`, `project_skill_links`, `skill_evidence`, and approved `resume_extracted_facts`).

### Non-Negotiable Grounding & Evidence Rules
1. **Four Claim Classifications:** Every tracked statement is classified as:
   - `verified`: Directly supported by static code analysis snapshots, code-verified README claims (`supported_by_code`), or verified `skill_evidence`.
   - `user_confirmed`: Explicitly confirmed via `project_contributions`, confirmed `project_skill_links`, or claim review controls.
   - `inferred_needs_confirmation`: Reasonable interpretation from static structure (for example runtime client-server interactions or unconfirmed ownership), visibly flagged for review.
   - `unsupported`: Manifest-only dependencies (`used_in_code = 0`), unverified README claims (`no_evidence_found`/`potentially_inconsistent`), or rejected claims — excluded from spoken/verified answers.
2. **Metrics & Performance Protection:** Never invents accuracy, F1, R², throughput, latency, or user counts. Only exact repository structural counts (with static-only caveats) and user-confirmed `verified_metrics_notes` are cited.
3. **Personal Contribution & Ownership Safeguards:** When `project_contributions.ownership_type == 'unconfirmed'`, the builder refuses to claim sole-author credit and marks ownership for explicit candidate confirmation. Team/contributor roles scope contributions strictly to confirmed `personal_responsibilities` and `implemented_features`.
4. **Incomplete Repository Evidence Handling:** If a repository has not yet been shallow-cloned or analyzed (`snapshot is None`), the builder generates zero fabricated architecture components or Mermaid nodes and flags missing analysis explicitly.
5. **Prompt-Injection Firewall:** Repository descriptions, README claims, commit messages, and contribution notes are scanned against injection patterns; detected directives are neutralized before any output and recorded in `warnings`.
6. **Optional Local Ollama Polish:** Runs strictly offline via `AgentOrchestrator` (`use_local_ollama=true`), wraps repository evidence inside `<untrusted_data>`, and validates that Ollama introduces **zero unverified numeric metrics** (rejecting any hallucinated percentages/latencies cleanly and preserving deterministic verified text).

---

## 2. Generated Sections & Interview Workflow

1. **30-Second Spoken Pitch (~55–75 words target)** covering problem context, verified tech approach, personal role, and grounded outcome/evidence status.
2. **2-Minute Spoken Walkthrough (~200–260 words target)** covering motivation, implementation, verified stack, personal scope, concrete trade-offs, verified metrics/outcomes, and candid limitations.
3. **Verified Architecture Walkthrough + Mermaid Diagram:** Includes only verified repository layers (`Frontend Client`, `Backend & API Design`, `Database & Storage`, `Model / AI Workflow`, `Deployment & CI Configuration`, `Testing & Verification`), distinguishes verified facts from inferred runtime links, and omits unverified layers cleanly.
4. **Technical Decisions & Trade-Offs + Question Bank:** Tailors framework, database, ML/AI safety, and failure-handling questions to the real codebase; sets `evidence_status = 'needs_user_confirmation'` with `missing_info_prompt` when supporting facts (e.g. hardest debugging bug) do not exist locally.
5. **Optional Job / Role Emphasis (`job_id`):** Highlights P7.02-matched requirements and project relevance without inventing missing job skills onto the project.
6. **Review, Manual Editing, Staleness & Version History:**
   - Editing `pitch_30s`, `pitch_2m`, `architecture_md`, or Q&As saves separate `edited_*` buffers while preserving `generated_*` originals intact.
   - `source_fingerprint` monitors underlying repository snapshots, contributions, and confirmed skills, surfacing live `is_stale` alerts without silently altering approved text.
   - `POST /api/v1/interviews/deep-dives/preview-regenerate` displays a non-destructive diff preview before creating a successor version (`parent_version_id`).
   - Supports clipboard copy plus `.md` and `.txt` exports logged to SQLite trigger-protected append-only `project_deep_dive_audit_logs`.

---

## 3. Known Limitations

- Static P5.03 analysis inspects AST imports, dependency manifests, tests, and structure without executing repository code or tests; test results and runtime benchmarks are cited only if manually recorded in verified evidence.
- Behavioral/HR prep and 1-question interactive mock interview sessions remain deferred to subsequent Phase 9 milestones (`P9.02`–`P9.03`).
