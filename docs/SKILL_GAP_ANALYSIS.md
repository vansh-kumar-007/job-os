# JOB OS — Cross-Job Recurring Skill Gap Aggregator (`P8.01`)

## Overview

Phase 8.01 provides deterministic cross-job skill demand and readiness aggregation so you know which skills repeatedly appear across your target opportunities, which gaps are critical vs already demonstrated, and which exact jobs would benefit from improving a given skill.

## Architecture & Key Safeguards

1. **Job Scope & Exclusion Rules:** Supports `active` (excludes `is_active = 0` and terminal `rejected`, `withdrawn`, `job_closed` applications), `all`, `shortlisted`, `applied`, `saved`, and `custom` job ID selections. Jobs without extracted technical requirements (`job_requirements`) or with modified `jd_raw_text` (`jd_sha256` mismatch) are explicitly surfaced in `incomplete_jobs` and never have synthetic requirements invented.
2. **Controlled Canonical Normalization (`skill_normalization_aliases`):**
   - Consolidates identical synonyms (`Postgres`/`PostgreSQL`/`psql` -> `PostgreSQL`, `Machine Learning`/`ML` -> `Machine Learning`, `Natural Language Processing`/`NLP` -> `Natural Language Processing`, `LLMs`/`GenAI` -> `Large Language Models (LLMs)`, `RAG`/`Retrieval-Augmented Generation` -> `Retrieval-Augmented Generation (RAG)`, `REST API`/`RESTful APIs` -> `RESTful APIs`).
   - Strictly separates similar-looking distinct technologies (`Java` vs `JavaScript`, `C` vs `C++` vs `C#`, `React` vs `React Native`, `SQL` vs `SQLite` vs `PostgreSQL` vs `MySQL`, `PyTorch` vs `TensorFlow`).
   - Flags slash/disjunctive phrases (e.g., `PyTorch/TensorFlow`, `AWS / GCP`) and generic tokens for explicit manual review (`needs_mapping_review`) instead of blindly merging them. User confirmations/remappings persist permanently across recalculations.
3. **No Double-Counting Within One Job:** Multiple wording variants of the same canonical skill inside one JD are deduplicated to one job contribution using the strongest requirement tier (`mandatory > needs_review > preferred > optional`).
4. **Truthful L0–L5 Evidence Verification:**
   - Respects the Skills Matrix (`L0` Aware -> `L5` Mastery).
   - Separates `already_demonstrated` (`level >= target` with verified `skill_evidence` or confirmed analyzed `project_analysis_snapshots`) from `insufficient_evidence` (claims lacking verified proof), `insufficient_proficiency` (below target), and `missing_skill`.
   - Transferable siblings (`SQLite` L4 vs `PostgreSQL`) and un-analyzed GitHub repository names never promote a missing skill to demonstrated.
5. **Explainable Priority Formula (`gap_priority_v1.0` — NOT an ATS score):**
   - **Job Frequency (0–40 pts):** `(matching_jobs_count / eligible_jobs_count) * 40`
   - **Requirement Criticality (0–30 pts):** Mean job criticality (`mandatory=1.0`, `needs_review=0.65`, `preferred=0.45`, `optional=0.20`) `* 30`
   - **Readiness Gap Severity (0–25 pts):** `missing_skill=25`, `insufficient_proficiency` scaled `8–22` by L-level gap, `insufficient_evidence=12`, review flags `10`, `already_demonstrated=0`
   - **Target / Active Application Boost (0–5 pts):** `+3` if core target skill + `+2` if an active shortlisted/applied job matches.
6. **Live Staleness Detection:** Every snapshot records `source_fingerprint` across jobs, requirements, extractions, skills, evidence, analyzed snapshots, and alias overrides. `GET /api/v1/skills/gaps/latest` detects changes automatically (`is_stale = true`).
