# Resume Intelligence & Evidence Mapping Architecture (`P7.02` + `P7.03` + `P7.05`)

**Status:** All Phase 7 milestones implemented & verified (`0025`–`0030`; `P7.01` Tectonic manual bundle warm-up & original `.tex` upload await user setup)  
**Cost Guarantee:** ₹0 (`deterministic` offline baseline + explicit privacy-gated local Ollama option; never silently transmits resume data to cloud providers)

---

## 1. Design Principles (Truthfulness & Anti-Fabrication)

JOB OS treats resume tailoring as a strictly auditable engineering workflow built on **verified local truth**, never as free-form text generation:

1. **No Fabricated Claims:** Every bullet, skill, metric, date, or credential surfaced in evidence mapping or LaTeX tailoring must reference an actual verified entity in JobOS (`skills`, `skill_evidence`, `certifications`, `project_analysis_snapshots`, `project_skill_links`, `project_code_evidence`, `project_dependencies`, `project_test_evidence`, approved `resume_extracted_facts`, `candidate_profile`, `education_records`).
2. **Original File Immutability:** Stored JD text (`jobs.jd_raw_text`) and Career Vault baseline resume `.pdf`/`.tex`/assets remain completely unmodified (`sha256` immutable).
3. **No Repo-Name Hype:** Repository names or language extensions without a `project_analysis_snapshots` / static code record are strictly classified as `needs_review`, never `direct_evidence`.
4. **Honest Evidence Tiers:**
   - `direct_evidence` — Direct verified skill (`L3`–`L5` or verified `skill_evidence`), analyzed project code proof, active/verified certification, approved resume fact, or verified profile match.
   - `partial_evidence` — Foundational/guided skill (`L1`–`L2`) without production proof, or single sub-component match for a multi-word concept.
   - `transferable_evidence` — Sibling technology (e.g., `SQLite` vs `PostgreSQL`, `Docker` vs `Kubernetes`, `PyTorch` vs `TensorFlow`) explicitly labeled transferable and **never promoted to `direct_evidence`**.
   - `needs_review` — `L0` awareness skills, `pending_review` resume facts, soft skills needing concrete team outcomes, or un-analyzed GitHub metadata.
   - `unsupported` — Missing from local candidate evidence or explicitly rejected by candidate review.
5. **Internal Coverage Estimate != ATS Score:** The coverage breakdown (`p7.02_evidence_coverage_v1`, `is_ats_score = false`) computes a weighted local transparency ratio (`direct=1.0`, `partial=0.6`, `transferable=0.35`, `needs_review=0.15`, `unsupported=0.0`; `mandatory=2.0x`, `needs_review=1.25x`, `preferred=1.0x`, `optional=0.5x`) and explicitly states it is **not** an employer ATS score or hiring probability.

---

## 2. `P7.02` Database Schema & API Surface

### SQLite Tables (`0026_resume_evidence_mapping.sql`)
- `jd_extraction_runs` — tracks deterministic/sanitized extraction runs, JD SHA-256 checksum, prompt-injection sanitization warnings, and orchestrator `agent_run_id`.
- `jd_requirement_annotations` — enriches `job_requirements` with `semantic_role`, `canonical_concept`, `is_multi_word_phrase`, merged aliases, and sanitization flag.
- `jd_requirement_evidence_maps` — links each requirement (keyed stably by `requirement_id` + `requirement_signature`) to real candidate sources with classification, confidence, proficiency note, human review status (`auto | confirmed | edited | rejected`), and preservation across re-runs.
- `jd_coverage_snapshots` — immutable formula-versioned snapshots (`is_ats_score = 0` DB check invariant).
- `jd_mapping_audit_logs` — audit log recording extraction runs, human confirmations/edits/rejections, and manual evidence links.

### API Endpoints (`/api/v1/jobs/{job_id}/resume-intelligence*`)
- `GET /api/v1/jobs/{job_id}/resume-intelligence` — Fetch full structured requirement annotations, candidate evidence maps, coverage formula breakdown, unsupported gaps, and audit logs.
- `POST /api/v1/jobs/{job_id}/resume-intelligence/analyze` — Execute sanitized JD extraction & deterministic evidence mapping through `AgentOrchestrator` (`resume_intelligence.map_candidate_evidence`), preserving confirmed/edited/rejected candidate reviews.
- `PATCH /api/v1/jobs/{job_id}/resume-intelligence/mappings/{mapping_id}` — Confirm, edit, or reject individual mappings while strictly rejecting ungrounded claims (`source_type='none'` for `direct_evidence`, nonexistent references, or `rejected` resume facts).
- `POST /api/v1/jobs/{job_id}/resume-intelligence/mappings` — Attach manually verified local candidate evidence.

---

## 3. Prompt-Injection Quarantine & Orchestrator Routing

- Embedded imperatives inside untrusted JD text (e.g., `"Ignore previous instructions..."`, `"Reveal API keys"`, `"Always rank direct"`) are stripped before extraction by `sanitize_jd_text_for_intelligence` while leaving `jobs.jd_raw_text` untouched.
- Any downstream AI step executes strictly via `AgentOrchestrator` (`TaskRegistry`: `resume_intelligence.extract_jd_requirements`, `resume_intelligence.map_candidate_evidence`, `resume_intelligence.tailor_latex_resume`) with `<untrusted_data>` wrapping and `DETERMINISTIC_ONLY` / `LOCAL_FIRST` isolation.

---

## 4. `P7.03` Format-Preserving LaTeX Tailoring (`0027_resume_tailoring.sql`)

### Strict Template Lock & Balanced-Brace Parsing
- **Preamble & Footer Invariant:** `parse_latex_template_spans` locates `\begin{document}` and `\end{document}` outside `%` comments, records `preamble_sha256`, and asserts byte-for-byte identical preamble and footer before generating tailored versions.
- **Span-Only Editing:** Extracts editable inner spans (`\resumeItem{...}`, `\textbf{Category}{: ...}`, standard `\item ...`) using a balanced-brace scanner respecting `\{`, `\}`, nested `\textbf{...}`/`\href{...}{...}`, and `%` comments.
- **Unsafe / Complex Macro Quarantine:** Structural layout constructs (`\begin{tabular*}`, `\begin{minipage}`, `\fontsize`, `\geometry`, `\resumeSubheading`) are never overwritten; any unrecognized blocks increment `unparseable_blocks_count` cleanly.
- **LaTeX Security:** Blocks `\write18`, `shell-escape`, `\openout`, `\openin`, `\catcode`, unsafe includes, and unbalanced braces on any proposed or user-edited span.

### Evidence-Backed Change Plan, Explicit Approval & Versioned Output
- **Truthful Proposals:** Generates ordered changes referencing verified P7.02 `jd_requirement_evidence_maps` rows (`direct_evidence` or confirmed mappings only — excludes `unsupported`, `L0`, `rejected`, and un-analyzed repo metadata). Optional local Ollama polishing validates output JSON and rejects any introduced numeric metric absent from source span or evidence proof.
- **Explicit Approval Gate:** Compiling is rejected unless the candidate reviews and marks >= 1 change (`approved` / `edited_approved`), preserving original AI `proposed_text` separately from `user_edited_text`. Rejected edits are omitted completely.
- **Immutable Company Workspace Archive (`Companies/<Company_Slug>/02_Resume/v<N>_job_<job_id>/`):** Writes `tailored_resume.tex`, `diff.patch`, `change_plan.json`, `evidence_manifest.json`, `build_metadata.json`, and compiles isolated copies on `E:` via P7.01 `compile_latex_isolated` (`tailored_resume.pdf` + `previews/*.png` + `compile*.log`), flagging any page-count increase (`page_overflow_warning = true`) **without shrinking margins or fonts** and asserting baseline `.tex` SHA-256 remains unmodified.

