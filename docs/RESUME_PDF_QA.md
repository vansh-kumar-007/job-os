# Resume PDF Quality Assurance Suite (`P7.04`)

**Status:** Verified (`0028_resume_pdf_qa.sql`)  
**Dependencies:** `pypdf` (`7.2.0`), Poppler `pdftotext` fallback (when installed on `E:`), MIT-licensed `pyspellchecker` (`0.9.1`, pure offline dictionary), `job_parser` SSRF/robots URL validator, and `P7.02` JD extraction & evidence maps.

---

## 1. Core Guarantees
1. **PDF Hash Invalidation:** Every `pdf_qa_runs` row records `pdf_sha256`. Any modification to the PDF marks previous runs `is_stale_hash = true` cleanly — QA results are never reused across different PDF bytes.
2. **Non-Overwriting History & Immutability:** Source PDFs are never altered during QA. Failed/blocked QA runs remain recorded cleanly alongside the most recent passing run (`latest_passed_run`).
3. **Zero Fabricated OCR or Fake ATS Scores:** Scanned/image-only or encrypted PDFs return `overall_status = 'blocked'` with explicit notice that OCR was not performed. JD keyword coverage strictly enforces `is_ats_score = false`.
4. **Never Auto-Shrinking Templates:** Page-count violations surface configurable `warning` or `failed` states without touching fonts, margins, or spacing.

---

## 2. Quality Checks Implemented
- **Text Extraction & Structural Integrity:** `%PDF-` signature validation, encryption/password detection, per-page text extraction (with Poppler `pdftotext` fallback when text layer is sparse), reading-order fragmentation checks, and `scanned_or_image_only` detection.
- **Hyperlink Validation:** Extracts PDF `/Annots` (`/URI`, internal `/GoTo`) plus visible inline URLs, flags malformed GitHub/LinkedIn handles, duplicate links, insecure `http://`, and optional SSRF/robots-guarded external HTTP checks (`404` -> `broken_not_found`, network/rate-limit/robots blocks -> `unverified`).
- **Configurable Length Policy:** `exact_one_page`, `max_one_page`, `max_two_pages`, and `no_strict_limit`, plus awkward trailing spillover page warnings (`< 180` alphanumeric chars on final page).
- **Offline Spelling & Vocabulary Protection:** Uses MIT `pyspellchecker` locally with zero cloud calls, whitelisting CS/tech tokens, CamelCase identifiers, ALL-CAPS acronyms, candidate SQLite skills/certifications/repos/companies/profile, and user-managed `pdf_qa_custom_dictionary` terms.
- **Non-ATS JD Keyword Coverage:** Compares extracted PDF text against P7.02 JD requirements & synonyms, surfacing `evidenced_but_missing_from_pdf` and `in_pdf_without_verified_evidence` warnings cleanly.

---

## 3. API & Artifacts
- `POST /api/v1/resumes/qa/run` (routed via `AgentOrchestrator`: `resume_qa.run_pdf_quality_checks` / `resume_qa.generate_keyword_coverage_report`)
- `GET /api/v1/resumes/qa/history?target_kind=...&target_id=...`
- `GET /api/v1/resumes/qa/runs/{qa_run_id}/report/{json,markdown}`
- `GET /api/v1/resumes/qa/dictionary` · `POST /api/v1/resumes/qa/dictionary` · `DELETE /api/v1/resumes/qa/dictionary/{term_id}`
- Machine-readable JSON (`qa_<id>_report.json`), readable Markdown (`qa_<id>_report.md`), and extracted text (`qa_<id>_extracted.txt`) are persisted in `Companies/<Slug>/02_Resume/<version>/qa/` or `System/QA/`.
