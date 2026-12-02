# Controlled Company Workspace Synchronization (`P6.04`)

## Overview
Phase `P6.04` synchronizes database-tracked resources cleanly with each company's physical `Companies/<Slug>/06_Resources/` tree while strictly preserving human-created local notes and edits.

## Synchronization Safety Protocol
1. **Deterministic Subfolder Structure:** Ensures `Documentation/`, `Courses/`, `Articles/`, `Videos/`, `Practice/`, `Interview_Experiences/`, `Notes/`, and `Files/` inside `Companies/<Slug>/06_Resources/` (repairing broken folders automatically if missing on apply).
2. **Generated Workspace Artifacts:** Writes `Resources_Index.md`, `resource_manifest.json` (`schema_version: "p6.04_v1"`), and per-resource Markdown reference cards (`res_<id>_<slug>.md`) atomically via `WorkspaceVaultManager`.
3. **SHA-256 Conflict Detection (No Silent Overwrites):** Before writing any managed file whose disk SHA-256 differs from the expected content hash, `sync_company_workspace` compares the disk checksum against the last recorded `written_sha256` in `workspace_sync_items`. If the file was modified locally on disk, sync logs `conflict_local_modified` (`partial_conflict`), **keeps the manual disk edits intact**, and only overwrites if explicitly requested with `conflict_policy: "overwrite_app"`.
4. **Local File Discovery & Explicit Import:** Walks `06_Resources/` recursively (confined inside `JOBOS_DATA_DIR`), discovers any manual local files dropped on disk (`discovered_untracked`), surfaces them in `sync_report.discovered_files`, and allows explicit one-click import into SQLite via `POST /api/v1/companies/{id}/workspace-sync/import-file`.
5. **Preview Before Apply & Batch Sync:** Supports dry-run planning (`mode: "preview"`), single-company apply (`POST /api/v1/companies/{id}/workspace-sync` tracked by Orchestrator `resource_manager.sync_company_workspace`), and batch sync across every company (`POST /api/v1/companies/sync-all`).
