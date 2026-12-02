"""SQLite-backed Company Records, Normalized Dedup, and Automatic Workspace Sync."""

from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from app.core.exceptions import ConflictError, JobOSError, NotFoundError, PathSecurityError
from app.core.helpers import decode_json_list, sort_and_paginate_items, utc_now_iso
from app.db import DatabaseManager
from app.schemas.companies import (
    CompanyCreate,
    CompanyDetailResponse,
    CompanyLinkedJobSummary,
    CompanyMatchCandidate,
    CompanyMatchCheckResponse,
    CompanyResponse,
    CompanyUpdate,
    WorkspaceStatus,
    WorkspaceSubdirStatus,
)
from app.schemas.search import PaginatedResponse
from app.services.vault import (
    COMPANY_SUBDIRS,
    WorkspaceVaultManager,
    sanitize_filename,
    slugify_company_name,
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


def normalize_company_lookup_key(name: str) -> str:
    """Normalize case, whitespace, and punctuation for company deduplication."""
    return _NON_ALNUM_RE.sub(" ", name.strip().lower()).strip()


def _validate_safe_company_input(name: str) -> str:
    stripped = name.strip()
    if ".." in stripped or stripped.startswith(("/", "\\")) or "\x00" in stripped:
        raise PathSecurityError("Company name contains unsafe path traversal sequences.")
    if re.match(r"^[A-Za-z]:[\\/]", stripped):
        raise PathSecurityError("Company name cannot look like a filesystem drive path.")
    return slugify_company_name(stripped)


def _decode_company_row(row: sqlite3.Row) -> CompanyResponse:
    linked_count = int(row["linked_job_count"]) if "linked_job_count" in row.keys() else 0
    return CompanyResponse(
        id=row["id"],
        slug=row["slug"],
        normalized_name=row["normalized_name"],
        name=row["name"],
        website_url=row["website_url"],
        careers_url=row["careers_url"],
        industry=row["industry"],
        company_size=row["company_size"],
        hq_location=row["hq_location"],
        india_locations=decode_json_list(row["india_locations_json"]),
        priority=row["priority"],
        workspace_rel_path=row["workspace_rel_path"],
        workspace_status=row["workspace_status"],
        workspace_error=row["workspace_error"],
        notes=row["notes"],
        linked_job_count=linked_count,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _company_metadata_payload(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    return {
        "company_id": row["id"],
        "website_url": row["website_url"],
        "careers_url": row["careers_url"],
        "industry": row["industry"],
        "company_size": row["company_size"],
        "hq_location": row["hq_location"],
        "priority": row["priority"],
    }


def find_company_matches_in_conn(
    conn: sqlite3.Connection, name: str, *, exclude_company_id: int | None = None
) -> CompanyMatchCheckResponse:
    """Find exact normalized matches and similar token-overlapping companies."""
    norm_query = normalize_company_lookup_key(name)
    rows = conn.execute(
        "SELECT id, slug, normalized_name, name, workspace_rel_path, workspace_status FROM companies ORDER BY id ASC;"
    ).fetchall()

    exact: CompanyMatchCandidate | None = None
    similar: list[CompanyMatchCandidate] = []
    query_tokens = {tok for tok in norm_query.split() if len(tok) >= 2}

    for row in rows:
        if exclude_company_id is not None and row["id"] == exclude_company_id:
            continue
        row_norm = str(row["normalized_name"])
        if row_norm == norm_query and norm_query:
            exact = CompanyMatchCandidate(
                id=row["id"],
                slug=row["slug"],
                name=row["name"],
                workspace_rel_path=row["workspace_rel_path"],
                workspace_status=row["workspace_status"],
                match_type="exact",
            )
            continue

        row_tokens = {tok for tok in row_norm.split() if len(tok) >= 2}
        is_similar = False
        if norm_query and len(norm_query) >= 3:
            if norm_query in row_norm or row_norm in norm_query:
                is_similar = True
            elif query_tokens and row_tokens and (query_tokens & row_tokens):
                overlap = len(query_tokens & row_tokens) / max(len(query_tokens), len(row_tokens))
                if overlap >= 0.5:
                    is_similar = True
        if is_similar:
            similar.append(
                CompanyMatchCandidate(
                    id=row["id"],
                    slug=row["slug"],
                    name=row["name"],
                    workspace_rel_path=row["workspace_rel_path"],
                    workspace_status=row["workspace_status"],
                    match_type="similar",
                )
            )

    return CompanyMatchCheckResponse(
        query_name=name.strip(),
        normalized_name=norm_query,
        exact_match=exact,
        similar_matches=similar,
    )


def check_company_matches(db: DatabaseManager, name: str) -> CompanyMatchCheckResponse:
    """Public check for existing normalized exact or similar companies."""
    with db.connection() as conn:
        return find_company_matches_in_conn(conn, name)


def _inspect_workspace_on_disk(
    vault: WorkspaceVaultManager | None, workspace_rel_path: str
) -> tuple[bool, list[WorkspaceSubdirStatus]]:
    if vault is None:
        return False, []
    company_json_exists = False
    try:
        meta_path = vault.resolve_safe_path(f"{workspace_rel_path}/company.json")
        company_json_exists = meta_path.is_file()
    except JobOSError:
        company_json_exists = False

    subdirs: list[WorkspaceSubdirStatus] = []
    for sub in COMPANY_SUBDIRS:
        rel_sub = f"{workspace_rel_path}/{sub}"
        try:
            dir_path = vault.resolve_safe_path(rel_sub)
            exists = dir_path.is_dir()
            if exists:
                entries = vault.list_directory(rel_sub)
                file_names = [entry.name for entry in entries]
                subdirs.append(
                    WorkspaceSubdirStatus(
                        name=sub,
                        relative_path=rel_sub,
                        exists=True,
                        file_count=len(file_names),
                        files=file_names,
                    )
                )
            else:
                subdirs.append(
                    WorkspaceSubdirStatus(
                        name=sub,
                        relative_path=rel_sub,
                        exists=False,
                        file_count=0,
                        files=[],
                    )
                )
        except JobOSError:
            subdirs.append(
                WorkspaceSubdirStatus(
                    name=sub,
                    relative_path=rel_sub,
                    exists=False,
                    file_count=0,
                    files=[],
                )
            )
    return company_json_exists, subdirs


def _fetch_company_detail_in_conn(
    conn: sqlite3.Connection, vault: WorkspaceVaultManager | None, company_id: int
) -> CompanyDetailResponse:
    row = conn.execute(
        """
        SELECT c.*, COUNT(j.id) AS linked_job_count
        FROM companies c
        LEFT JOIN jobs j ON j.company_id = c.id
        WHERE c.id = ?
        GROUP BY c.id;
        """,
        (company_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Company {company_id} was not found.")

    base = _decode_company_row(row)
    job_rows = conn.execute(
        """
        SELECT id, title, location, work_mode, employment_type, workspace_jd_path, created_at
        FROM jobs
        WHERE company_id = ?
        ORDER BY id DESC;
        """,
        (company_id,),
    ).fetchall()
    linked_jobs = [
        CompanyLinkedJobSummary(
            id=jr["id"],
            title=jr["title"],
            location=jr["location"],
            work_mode=jr["work_mode"],
            employment_type=jr["employment_type"],
            workspace_jd_path=jr["workspace_jd_path"],
            created_at=jr["created_at"],
        )
        for jr in job_rows
    ]
    json_exists, subdirs = _inspect_workspace_on_disk(vault, base.workspace_rel_path)
    return CompanyDetailResponse(
        **base.model_dump(),
        company_json_exists=json_exists,
        workspace_subdirs=subdirs,
        linked_jobs=linked_jobs,
    )


def _provision_workspace_for_company(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, company_id: int
) -> tuple[WorkspaceStatus, str | None, str]:
    """Attempt filesystem workspace creation and honestly record initialized vs failed."""
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM companies WHERE id = ?;", (company_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Company {company_id} was not found.")

    rel_path = row["workspace_rel_path"]
    if vault is None:
        now = utc_now_iso()
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE companies
                SET workspace_status = 'failed', workspace_error = ?, updated_at = ?
                WHERE id = ?;
                """,
                ("Vault manager is unavailable.", now, company_id),
            )
        return "failed", "Vault manager is unavailable.", rel_path

    try:
        ws_info = vault.ensure_company_workspace(
            row["name"], metadata=_company_metadata_payload(row)
        )
        rel_path = str(ws_info["relative_dir"])
        now = utc_now_iso()
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE companies
                SET workspace_rel_path = ?,
                    workspace_status = 'initialized',
                    workspace_error = NULL,
                    updated_at = ?
                WHERE id = ?;
                """,
                (rel_path, now, company_id),
            )
        return "initialized", None, rel_path
    except (OSError, JobOSError) as exc:
        err_msg = str(exc)
        now = utc_now_iso()
        with db.transaction() as conn:
            conn.execute(
                """
                UPDATE companies
                SET workspace_status = 'failed',
                    workspace_error = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (err_msg, now, company_id),
            )
        return "failed", err_msg, rel_path


def create_company(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, payload: CompanyCreate
) -> CompanyDetailResponse:
    """Create a normalized deduplicated company record and provision its disk workspace."""
    slug = _validate_safe_company_input(payload.name)
    norm_name = normalize_company_lookup_key(payload.name)
    if not norm_name:
        raise ConflictError("Company name must contain alphanumeric characters.")

    now = utc_now_iso()
    workspace_rel = f"Companies/{slug}"

    with db.transaction() as conn:
        matches = find_company_matches_in_conn(conn, payload.name)
        if matches.exact_match is not None:
            raise ConflictError(
                f"Company '{matches.exact_match.name}' already exists (workspace: {matches.exact_match.workspace_rel_path}).",
                details={"existing_company": matches.exact_match.model_dump()},
            )
        if matches.similar_matches and not payload.allow_similar_duplicate:
            raise ConflictError(
                f"Similar existing company found ('{matches.similar_matches[0].name}'). Confirm allow_similar_duplicate or select existing company.",
                details={"similar_matches": [m.model_dump() for m in matches.similar_matches]},
            )
        slug_clash = conn.execute(
            "SELECT id, name FROM companies WHERE slug = ?;", (slug,)
        ).fetchone()
        if slug_clash is not None:
            raise ConflictError(
                f"Company workspace slug '{slug}' is already used by '{slug_clash['name']}'.",
                details={"existing_company_id": slug_clash["id"], "slug": slug},
            )

        cursor = conn.execute(
            """
            INSERT INTO companies (
                slug, normalized_name, name, website_url, careers_url,
                industry, company_size, hq_location, india_locations_json,
                priority, workspace_rel_path, workspace_status, workspace_error,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?, ?);
            """,
            (
                slug,
                norm_name,
                payload.name,
                payload.website_url,
                payload.careers_url,
                payload.industry,
                payload.company_size,
                payload.hq_location,
                json.dumps(payload.india_locations),
                payload.priority,
                workspace_rel,
                payload.notes,
                now,
                now,
            ),
        )
        company_id = int(cursor.lastrowid)

    _provision_workspace_for_company(db, vault, company_id)
    return get_company_detail(db, vault, company_id)


def get_or_create_company_for_job(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    *,
    company_name: str,
    explicit_company_id: int | None = None,
    auto_create: bool = True,
) -> CompanyResponse | None:
    """Resolve an existing company by ID/normalized name or create one + its workspace."""
    if explicit_company_id is not None:
        with db.connection() as conn:
            row = conn.execute(
                """
                SELECT c.*, COUNT(j.id) AS linked_job_count
                FROM companies c
                LEFT JOIN jobs j ON j.company_id = c.id
                WHERE c.id = ?
                GROUP BY c.id;
                """,
                (explicit_company_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Company {explicit_company_id} was not found.")
            comp = _decode_company_row(row)
        if comp.workspace_status != "initialized" and vault is not None:
            _provision_workspace_for_company(db, vault, comp.id)
            with db.connection() as conn:
                row2 = conn.execute(
                    "SELECT *, 0 AS linked_job_count FROM companies WHERE id = ?;", (comp.id,)
                ).fetchone()
                return _decode_company_row(row2) if row2 else comp
        return comp

    norm = normalize_company_lookup_key(company_name)
    with db.connection() as conn:
        existing = conn.execute(
            "SELECT *, 0 AS linked_job_count FROM companies WHERE normalized_name = ?;",
            (norm,),
        ).fetchone()
    if existing is not None:
        comp = _decode_company_row(existing)
        if comp.workspace_status != "initialized" and vault is not None:
            _provision_workspace_for_company(db, vault, comp.id)
            with db.connection() as conn:
                refreshed = conn.execute(
                    "SELECT *, 0 AS linked_job_count FROM companies WHERE id = ?;", (comp.id,)
                ).fetchone()
                if refreshed is not None:
                    return _decode_company_row(refreshed)
        return comp

    if not auto_create:
        return None

    created = create_company(
        db,
        vault,
        CompanyCreate(name=company_name, allow_similar_duplicate=True),
    )
    return CompanyResponse(**{k: getattr(created, k) for k in CompanyResponse.model_fields})


def export_job_jd_snapshot(
    vault: WorkspaceVaultManager | None,
    *,
    workspace_rel_path: str,
    job_id: int,
    title: str,
    company_name: str,
    canonical_url: str | None,
    location: str | None,
    work_mode: str,
    employment_type: str,
    jd_raw_text: str,
) -> str | None:
    """Save a Markdown snapshot of the job's raw JD into 01_Job_Description/ via VaultManager."""
    if vault is None:
        return None
    title_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", title).strip("._-")[:60] or "role"
    filename = sanitize_filename(f"job_{job_id}_{title_slug}.md")
    lines = [
        f"# {title}",
        "",
        f"- **Company:** {company_name}",
        f"- **Job ID:** {job_id}",
        f"- **Location:** {location or 'Not specified'}",
        f"- **Work Mode:** {work_mode}",
        f"- **Employment Type:** {employment_type}",
        f"- **Canonical URL:** {canonical_url or 'Not disclosed / manual paste'}",
        "",
        "## Original Job Description (Verbatim)",
        "",
        jd_raw_text,
        "",
    ]
    content = "\n".join(lines).encode("utf-8")
    rel_dir = f"{workspace_rel_path}/01_Job_Description"
    written_path = vault.write_file_bytes(rel_dir, filename, content)
    return written_path.relative_to(vault.root_dir).as_posix()


_COMP_PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2}

_COMP_SORT_KEYS = {
    "priority": lambda c: (_COMP_PRIORITY_RANK.get(c.priority, 9), c.name.lower()),
    "name": lambda c: c.name.lower(),
    "created_at": lambda c: c.created_at,
    "workspace_status": lambda c: c.workspace_status,
    "linked_job_count": lambda c: c.linked_job_count,
    "id": lambda c: c.id,
}


def browse_companies(
    db: DatabaseManager,
    *,
    query: str | None = None,
    priority: str | None = None,
    workspace_status: str | None = None,
    industry: str | None = None,
    location: str | None = None,
    sort_by: str = "priority",
    sort_order: str = "asc",
    limit: int | None = 20,
    offset: int = 0,
) -> PaginatedResponse[CompanyResponse]:
    """Filter, allowlist-sort, and paginate saved company records."""
    with db.connection() as conn:
        rows = conn.execute(
            """
            SELECT c.*, COUNT(j.id) AS linked_job_count
            FROM companies c
            LEFT JOIN jobs j ON j.company_id = c.id
            GROUP BY c.id
            ORDER BY c.id ASC;
            """
        ).fetchall()
    companies = [_decode_company_row(r) for r in rows]
    if priority:
        companies = [c for c in companies if c.priority == priority]
    if workspace_status:
        companies = [c for c in companies if c.workspace_status == workspace_status]
    if industry and industry.strip():
        ind_n = industry.strip().lower()
        companies = [c for c in companies if c.industry and ind_n in c.industry.lower()]
    if location and location.strip():
        loc_n = location.strip().lower()
        companies = [
            c
            for c in companies
            if (c.hq_location and loc_n in c.hq_location.lower())
            or any(loc_n in il.lower() for il in c.india_locations)
        ]
    if query and query.strip():
        needle = query.strip().lower()
        companies = [
            c
            for c in companies
            if needle in c.name.lower()
            or needle in c.slug.lower()
            or (c.industry and needle in c.industry.lower())
            or (c.hq_location and needle in c.hq_location.lower())
            or (c.website_url and needle in c.website_url.lower())
        ]

    sliced, total = sort_and_paginate_items(
        companies,
        sort_by=sort_by,
        sort_order=sort_order,
        key_builders=_COMP_SORT_KEYS,
        limit=limit,
        offset=offset,
    )
    page_size = limit or max(1, total)
    page = (offset // page_size) + 1 if page_size > 0 else 1
    return PaginatedResponse[CompanyResponse](
        items=sliced,
        total=total,
        limit=limit or total,
        offset=offset,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,  # type: ignore[arg-type]
    )


def list_companies(
    db: DatabaseManager,
    *,
    query: str | None = None,
    priority: str | None = None,
    workspace_status: str | None = None,
    industry: str | None = None,
    location: str | None = None,
    sort_by: str = "priority",
    sort_order: str = "asc",
) -> list[CompanyResponse]:
    """List company records ordered by validated allowlisted field."""
    return browse_companies(
        db,
        query=query,
        priority=priority,
        workspace_status=workspace_status,
        industry=industry,
        location=location,
        sort_by=sort_by,
        sort_order=sort_order,
        limit=None,
        offset=0,
    ).items


def get_company_detail(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, company_id: int
) -> CompanyDetailResponse:
    """Retrieve full company metadata, live subfolder inspection, and linked jobs."""
    with db.connection() as conn:
        return _fetch_company_detail_in_conn(conn, vault, company_id)


def update_company(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    company_id: int,
    payload: CompanyUpdate,
) -> CompanyDetailResponse:
    """Update editable company metadata while preserving stable workspace_rel_path."""
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM companies WHERE id = ?;", (company_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Company {company_id} was not found.")

        new_name = updates.get("name", existing["name"])
        new_norm = normalize_company_lookup_key(new_name)
        if not new_norm:
            raise ConflictError("Company name must contain alphanumeric characters.")
        if new_norm != existing["normalized_name"]:
            clash = conn.execute(
                "SELECT id, name FROM companies WHERE normalized_name = ? AND id != ?;",
                (new_norm, company_id),
            ).fetchone()
            if clash is not None:
                raise ConflictError(
                    f"Another company '{clash['name']}' already exists under that normalized name.",
                    details={"existing_company_id": clash["id"]},
                )

        conn.execute(
            """
            UPDATE companies
            SET normalized_name = ?,
                name = ?,
                website_url = ?,
                careers_url = ?,
                industry = ?,
                company_size = ?,
                hq_location = ?,
                india_locations_json = ?,
                priority = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_norm,
                new_name,
                updates["website_url"] if "website_url" in updates else existing["website_url"],
                updates["careers_url"] if "careers_url" in updates else existing["careers_url"],
                updates["industry"] if "industry" in updates else existing["industry"],
                updates["company_size"]
                if "company_size" in updates
                else existing["company_size"],
                updates["hq_location"] if "hq_location" in updates else existing["hq_location"],
                json.dumps(updates["india_locations"])
                if "india_locations" in updates and updates["india_locations"] is not None
                else existing["india_locations_json"],
                updates.get("priority", existing["priority"]),
                updates["notes"] if "notes" in updates else existing["notes"],
                now,
                company_id,
            ),
        )
        updated_row = conn.execute("SELECT * FROM companies WHERE id = ?;", (company_id,)).fetchone()

    # Sync updated metadata into existing company.json without breaking workspace_rel_path
    if vault is not None and updated_row is not None and updated_row["workspace_status"] == "initialized":
        try:
            meta_file = vault.resolve_safe_path(f"{updated_row['workspace_rel_path']}/company.json")
            meta_payload = {
                "name": updated_row["name"],
                "slug": updated_row["slug"],
                "updated_at": now,
                "created_at": updated_row["created_at"],
                **_company_metadata_payload(updated_row),
            }
            vault.write_file_bytes(
                updated_row["workspace_rel_path"],
                "company.json",
                (json.dumps(meta_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            )
        except (OSError, JobOSError):
            pass

    return get_company_detail(db, vault, company_id)


def sync_company_workspace(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, company_id: int
) -> CompanyDetailResponse:
    """Create or repair Companies/<Slug>/ folders and export any unexported linked job JDs."""
    status_val, _, rel_path = _provision_workspace_for_company(db, vault, company_id)
    if status_val == "initialized" and vault is not None:
        with db.connection() as conn:
            jobs = conn.execute(
                """
                SELECT id, title, company_name, canonical_url, location, work_mode, employment_type, jd_raw_text, workspace_jd_path
                FROM jobs
                WHERE company_id = ?;
                """,
                (company_id,),
            ).fetchall()
        for jr in jobs:
            existing_jd = jr["workspace_jd_path"]
            needs_export = not existing_jd
            if existing_jd:
                try:
                    needs_export = not vault.resolve_safe_path(existing_jd).is_file()
                except JobOSError:
                    needs_export = True
            if needs_export:
                try:
                    exported = export_job_jd_snapshot(
                        vault,
                        workspace_rel_path=rel_path,
                        job_id=jr["id"],
                        title=jr["title"],
                        company_name=jr["company_name"],
                        canonical_url=jr["canonical_url"],
                        location=jr["location"],
                        work_mode=jr["work_mode"],
                        employment_type=jr["employment_type"],
                        jd_raw_text=jr["jd_raw_text"],
                    )
                    if exported:
                        with db.transaction() as conn:
                            conn.execute(
                                "UPDATE jobs SET workspace_jd_path = ?, updated_at = ? WHERE id = ?;",
                                (exported, utc_now_iso(), jr["id"]),
                            )
                except (OSError, JobOSError):
                    pass

    return get_company_detail(db, vault, company_id)


def delete_company(db: DatabaseManager, company_id: int) -> None:
    """Delete a company DB record safely (linked jobs retain record with company_id = NULL; disk files untouched)."""
    with db.transaction() as conn:
        cursor = conn.execute("DELETE FROM companies WHERE id = ?;", (company_id,))
        if cursor.rowcount == 0:
            raise NotFoundError(f"Company {company_id} was not found.")
