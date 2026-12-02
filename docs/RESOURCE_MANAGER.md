# Global Resource Manager (`P6.04`)

## Overview
Phase `P6.04` adds a global deduplicated learning and preparation Resource Manager backed by `0024_resources_and_workspace_sync.sql`.

## Key Design Decisions
- **Global Canonical Deduplication:** Saving the same canonical `http(s)` URL across multiple companies, jobs, skills, or certifications reuses the existing `resources` record and merges relational link rows (`resource_company_links`, `resource_job_links`, `resource_skill_links`, `resource_certification_links`).
- **Explicit Cost Integrity:** Resources classify explicitly as `free`, `free_course_paid_certificate`, `freemium`, `paid`, or `unknown` — never labeling freemium or paywalled products as unconditionally free.
- **Research Suggestions Review Queue:** Public documentation/GitHub/article links discovered in `P6.03` company research are staged into `resource_suggestions` (`pending`) for explicit `approve` / `reject` review rather than auto-saving unvetted links.
- **Safe Local File Vault Uploads:** Accepts validated base64 uploads (`POST /api/v1/resources/upload`) restricted to `ALLOWED_RESOURCE_EXTENSIONS` (`.pdf`, `.md`, `.txt`, `.csv`, `.json`, `.png`, `.jpg`, `.jpeg`, `.webp`, `.tex`), rejects empty/traversal/Windows-reserved names, verifies size caps (`<= 25 MiB`), records SHA-256 checksums (`resource_file_records`), and stores files strictly under `Companies/<Slug>/06_Resources/Files/` or `System/Resource_Vault/`.
- **Non-Destructive DB Deletions:** Deleting a resource from SQLite marks any tracked `workspace_sync_items` entry as `deleted_db_preserved_disk` and **never deletes user files on disk**.

## API Endpoints (`/api/v1`)
- `GET /resources` · `POST /resources` · `POST /resources/upload` · `PATCH /resources/{id}` · `POST /resources/{id}/link` · `DELETE /resources/{id}`
- `POST /companies/{id}/resources/collect-suggestions` · `GET /companies/{id}/resources/suggestions` · `POST /resources/suggestions/{suggestion_id}/review`
