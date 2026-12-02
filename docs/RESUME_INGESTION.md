# Original Resume Ingestion & Certifications Vault — JOB OS (`P5.01`)

> **Phase 5 (`P5.01`) Scope:** Immutable original PDF/LaTeX storage, static non-executing inspection, Poppler PNG visual previews, PDF vs `.tex` consistency reporting, user-gated fact extraction, and Certifications + Skill Evidence integration. No automated resume tailoring or PDF generation runs in Phase 5.

---

## 1. Vault Architecture (`D:\JobOS_Data\Career_Vault\`)

```text
D:\JobOS_Data\Career_Vault\
├── Master_Resume\
│   ├── Original\
│   │   ├── Original_Resume.pdf     # Active canonical pointer
│   │   ├── Original_Resume.tex     # Active canonical pointer
│   │   ├── metadata.json
│   │   └── v1\ ... vN\             # Immutable archived version originals (never overwritten)
│   ├── Extracted\
│   │   ├── resume_text.txt
│   │   ├── extracted_metadata.json
│   │   └── v1\ ... vN\
│   └── Preview\
│       ├── page_1.png
│       └── v1\ ... vN\
└── Certificates\                   # Validated certificate PDF/image proofs
```

---

## 2. Document Integrity & Non-Execution Rules

1. **Original Files Never Modified:** Every uploaded `.pdf` or `.tex` is saved atomically under `Original/v{N}/` with exact SHA-256 checksum, byte size, MIME type, and original filename recorded in `resume_documents`. Uploading a replacement creates `v{N+1}`.
2. **PDF Validation & Scanned Detection:** Uploads must contain the `%PDF-` signature (`<= 15 MiB`). `pypdf` extracts page count, PDF metadata, per-page text, and `/URI` annotations; Poppler `pdftoppm` (`E:\Win_Softwares\poppler-26.02.0\Library\bin\pdftoppm.exe`) renders visual `Preview/page_*.png` pages without adding heavy suites. Blank/scanned PDFs lacking a readable text layer are flagged `scanned_manual_review` instead of guessing OCR text.
3. **Static Non-Executing LaTeX Inspection:** Uploaded `.tex` files (`<= 2 MiB`) are inspected purely via static text/regex parsing. `shell-escape`, `pdflatex`, `xelatex`, and `tectonic` are **never invoked** during `P5.01`. Dangerous primitives (`\write18`, `\openout`, `\immediate`, absolute `\input`) are surfaced cleanly in `security_warnings`.
4. **Honest Fact Promotion & Certifications Verification:** Extracted facts stay `pending_review` until approved via `POST /api/v1/resumes/facts/{id}/review`. Uploading a certificate sets `user_declared` (never auto-`verified`) and links `skill_evidence` (`evidence_type='certification'`) without inflating `L0`–`L5` proficiency levels.
