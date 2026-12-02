"""Service layer for P6.04 Global Resource Manager, Safe File Vault & Controlled Company Workspace Sync."""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app.core.config import Settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, clean_str_list, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.resources import (
    ConflictPolicy,
    CostClassification,
    ImportLocalWorkspaceFileRequest,
    ResourceCompanyLinkInfo,
    ResourceCreateRequest,
    ResourceFileInfo,
    ResourceFileUploadRequest,
    ResourceLinkRequest,
    ResourceResponse,
    ResourceSuggestionResponse,
    ResourceSuggestionReviewRequest,
    ResourceType,
    ResourceUpdateRequest,
    SyncAllWorkspacesResponse,
    SyncMode,
    WorkspaceSyncItemStatus,
    WorkspaceSyncPlanAction,
    WorkspaceSyncReportResponse,
)
from app.services.job_parser import canonicalize_url, validate_public_url
from app.services.vault import WorkspaceVaultManager, sanitize_filename

ALLOWED_RESOURCE_EXTENSIONS: frozenset[str] = frozenset(
    {".pdf", ".md", ".txt", ".csv", ".json", ".png", ".jpg", ".jpeg", ".webp", ".tex"}
)

RESOURCE_SUBFOLDERS: dict[str, str] = {
    "docs": "Documentation",
    "course": "Courses",
    "article": "Articles",
    "video": "Videos",
    "practice": "Practice",
    "interview_exp": "Interview_Experiences",
    "note": "Notes",
    "file": "Files",
}

_COST_BADGES: dict[str, str] = {
    "free": "FREE",
    "free_course_paid_certificate": "FREE COURSE / PAID CERT",
    "freemium": "FREEMIUM",
    "paid": "PAID",
    "unknown": "COST UNKNOWN",
}


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_slug(raw: str, max_len: int = 50) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", raw.strip()).strip("_").lower()
    return (cleaned or "resource")[:max_len]


def _normalize_resource_url(raw_url: str | None) -> str | None:
    cleaned = clean_optional_str(raw_url)
    if not cleaned:
        return None
    canon = canonicalize_url(cleaned)
    if not canon:
        raise BadRequestError("Resource URL must use a valid http:// or https:// web address.")
    parsed = urlparse(canon)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise BadRequestError("Resource URL must use http:// or https:// with a valid host.")
    # Guard against private SSRF / local link-local targets cleanly (without failing offline unit domains)
    host = (parsed.hostname or "").lower()
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "169.254.169.254"}:
        raise BadRequestError("Private/loopback resource URLs are disallowed.")
    try:
        ip_obj = ipaddress.ip_address(host.strip("[]"))
        if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_reserved:
            raise BadRequestError("Private/internal IP resource URLs are disallowed.")
    except ValueError:
        pass
    return canon


def _hydrate_resource(conn: sqlite3.Connection, row: sqlite3.Row, *, dedup: bool = False) -> ResourceResponse:
    rid = int(row["id"])
    comp_rows = conn.execute(
        """
        SELECT l.company_id, c.name AS company_name, c.slug AS company_slug,
               l.relevance_note, l.is_pinned, l.sync_to_workspace
        FROM resource_company_links l
        JOIN companies c ON c.id = l.company_id
        WHERE l.resource_id = ?
        ORDER BY c.name ASC;
        """,
        (rid,),
    ).fetchall()
    job_rows = conn.execute(
        "SELECT job_id FROM resource_job_links WHERE resource_id = ? ORDER BY job_id ASC;", (rid,)
    ).fetchall()
    skill_rows = conn.execute(
        "SELECT skill_id FROM resource_skill_links WHERE resource_id = ? ORDER BY skill_id ASC;", (rid,)
    ).fetchall()
    cert_rows = conn.execute(
        "SELECT certification_id FROM resource_certification_links WHERE resource_id = ? ORDER BY certification_id ASC;",
        (rid,),
    ).fetchall()
    file_rows = conn.execute(
        "SELECT * FROM resource_file_records WHERE resource_id = ? ORDER BY id DESC;", (rid,)
    ).fetchall()

    return ResourceResponse(
        id=rid,
        title=row["title"],
        resource_type=row["resource_type"],
        url=row["url"],
        canonical_url=row["canonical_url"],
        local_rel_path=row["local_rel_path"],
        cost_classification=row["cost_classification"],
        source_origin=row["source_origin"],
        summary=row["summary"],
        notes=row["notes"],
        tags=decode_json_list(row["tags_json"]),
        status=row["status"],
        is_archived=bool(row["is_archived"]),
        content_sha256=row["content_sha256"],
        deduplicated_existing=dedup,
        linked_companies=[
            ResourceCompanyLinkInfo(
                company_id=r["company_id"],
                company_name=r["company_name"],
                company_slug=r["company_slug"],
                relevance_note=r["relevance_note"],
                is_pinned=bool(r["is_pinned"]),
                sync_to_workspace=bool(r["sync_to_workspace"]),
            )
            for r in comp_rows
        ],
        linked_job_ids=[int(r["job_id"]) for r in job_rows],
        linked_skill_ids=[int(r["skill_id"]) for r in skill_rows],
        linked_certification_ids=[int(r["certification_id"]) for r in cert_rows],
        files=[
            ResourceFileInfo(
                id=f["id"],
                original_filename=f["original_filename"],
                safe_filename=f["safe_filename"],
                relative_path=f["relative_path"],
                file_extension=f["file_extension"],
                mime_type=f["mime_type"],
                size_bytes=f["size_bytes"],
                sha256=f["sha256"],
                uploaded_at=f["uploaded_at"],
            )
            for f in file_rows
        ],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _apply_entity_links(
    conn: sqlite3.Connection,
    *,
    resource_id: int,
    company_ids: list[int],
    job_ids: list[int],
    skill_ids: list[int],
    certification_ids: list[int],
    relevance_note: str | None = None,
) -> None:
    now = utc_now_iso()
    for cid in company_ids:
        if conn.execute("SELECT 1 FROM companies WHERE id = ?;", (cid,)).fetchone() is None:
            raise NotFoundError(f"Company {cid} was not found.")
        conn.execute(
            """
            INSERT INTO resource_company_links (resource_id, company_id, relevance_note, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(resource_id, company_id) DO UPDATE SET
                relevance_note = COALESCE(excluded.relevance_note, relevance_note);
            """,
            (resource_id, cid, relevance_note, now),
        )
    for jid in job_ids:
        if conn.execute("SELECT 1 FROM jobs WHERE id = ?;", (jid,)).fetchone() is None:
            raise NotFoundError(f"Job {jid} was not found.")
        conn.execute(
            "INSERT OR IGNORE INTO resource_job_links (resource_id, job_id, created_at) VALUES (?, ?, ?);",
            (resource_id, jid, now),
        )
    for sid in skill_ids:
        if conn.execute("SELECT 1 FROM skills WHERE id = ?;", (sid,)).fetchone() is None:
            raise NotFoundError(f"Skill {sid} was not found.")
        conn.execute(
            "INSERT OR IGNORE INTO resource_skill_links (resource_id, skill_id, created_at) VALUES (?, ?, ?);",
            (resource_id, sid, now),
        )
    for cert_id in certification_ids:
        if conn.execute("SELECT 1 FROM certifications WHERE id = ?;", (cert_id,)).fetchone() is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")
        conn.execute(
            "INSERT OR IGNORE INTO resource_certification_links (resource_id, certification_id, created_at) VALUES (?, ?, ?);",
            (resource_id, cert_id, now),
        )


def create_resource(db: DatabaseManager, payload: ResourceCreateRequest) -> ResourceResponse:
    """Create a globally deduplicated resource or link an existing canonical URL across entities."""
    canon = _normalize_resource_url(payload.url)
    tags = clean_str_list(payload.tags)
    now = utc_now_iso()

    with db.transaction() as conn:
        if canon is not None:
            existing = conn.execute(
                "SELECT * FROM resources WHERE canonical_url = ?;", (canon,)
            ).fetchone()
            if existing is not None:
                rid = int(existing["id"])
                _apply_entity_links(
                    conn,
                    resource_id=rid,
                    company_ids=payload.company_ids,
                    job_ids=payload.job_ids,
                    skill_ids=payload.skill_ids,
                    certification_ids=payload.certification_ids,
                )
                row = conn.execute("SELECT * FROM resources WHERE id = ?;", (rid,)).fetchone()
                return _hydrate_resource(conn, row, dedup=True)

        cur = conn.execute(
            """
            INSERT INTO resources (
                title, resource_type, url, canonical_url, cost_classification, source_origin,
                summary, notes, tags_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.title,
                payload.resource_type,
                payload.url,
                canon,
                payload.cost_classification,
                payload.source_origin,
                payload.summary,
                payload.notes,
                json.dumps(tags),
                payload.status,
                now,
                now,
            ),
        )
        rid = int(cur.lastrowid)
        _apply_entity_links(
            conn,
            resource_id=rid,
            company_ids=payload.company_ids,
            job_ids=payload.job_ids,
            skill_ids=payload.skill_ids,
            certification_ids=payload.certification_ids,
        )
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (rid,)).fetchone()
        return _hydrate_resource(conn, row, dedup=False)


def upload_resource_file(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: ResourceFileUploadRequest,
) -> ResourceResponse:
    """Safely validate extension, size, traversal & SHA-256 and store a local resource file inside JOBOS_DATA_DIR."""
    # Strip data URL prefix cleanly if frontend sends one
    raw_b64 = payload.content_base64.strip()
    if "," in raw_b64 and raw_b64.lower().startswith("data:"):
        raw_b64 = raw_b64.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(raw_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise BadRequestError("Invalid base64 encoded file payload.") from exc

    if len(raw_bytes) == 0:
        raise BadRequestError("Uploaded resource file cannot be empty (0 bytes).")

    safe_name = sanitize_filename(
        payload.filename, allowed_extensions=ALLOWED_RESOURCE_EXTENSIONS
    )
    ext = Path(safe_name).suffix.lower()
    sha256 = _sha256_bytes(raw_bytes)
    short_hash = sha256[:10]
    stored_filename = f"{short_hash}_{safe_name}"

    if payload.company_id is not None:
        with db.connection() as conn:
            comp = conn.execute("SELECT * FROM companies WHERE id = ?;", (payload.company_id,)).fetchone()
            if comp is None:
                raise NotFoundError(f"Company {payload.company_id} was not found.")
            comp_name = str(comp["name"])
            comp_slug = str(comp["slug"])
        vault.ensure_company_workspace(comp_name)
        rel_dir = f"Companies/{comp_slug}/06_Resources/Files"
    else:
        rel_dir = "System/Resource_Vault"

    vault.write_file_bytes(
        rel_dir,
        stored_filename,
        raw_bytes,
        allowed_extensions=ALLOWED_RESOURCE_EXTENSIONS,
    )
    rel_path = f"{rel_dir}/{stored_filename}"
    now = utc_now_iso()

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO resources (
                title, resource_type, local_rel_path, cost_classification, source_origin,
                summary, notes, tags_json, status, content_sha256, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'manual', ?, ?, '[]', 'active', ?, ?, ?);
            """,
            (
                payload.title or safe_name,
                payload.resource_type,
                rel_path,
                payload.cost_classification,
                payload.summary,
                payload.notes,
                sha256,
                now,
                now,
            ),
        )
        rid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO resource_file_records (
                resource_id, original_filename, safe_filename, relative_path,
                file_extension, mime_type, size_bytes, sha256, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                rid,
                payload.filename,
                stored_filename,
                rel_path,
                ext,
                clean_optional_str(payload.mime_type),
                len(raw_bytes),
                sha256,
                now,
            ),
        )
        _apply_entity_links(
            conn,
            resource_id=rid,
            company_ids=[payload.company_id] if payload.company_id else [],
            job_ids=[payload.job_id] if payload.job_id else [],
            skill_ids=[payload.skill_id] if payload.skill_id else [],
            certification_ids=[],
        )
        if payload.company_id is not None:
            conn.execute(
                """
                INSERT INTO workspace_sync_items (
                    company_id, resource_id, relative_path, origin_kind, item_status,
                    written_sha256, disk_sha256, last_synced_at
                ) VALUES (?, ?, ?, 'uploaded_file', 'synced', ?, ?, ?)
                ON CONFLICT(company_id, relative_path) DO UPDATE SET
                    resource_id = excluded.resource_id,
                    origin_kind = 'uploaded_file',
                    item_status = 'synced',
                    written_sha256 = excluded.written_sha256,
                    disk_sha256 = excluded.disk_sha256,
                    last_synced_at = excluded.last_synced_at;
                """,
                (payload.company_id, rid, rel_path, sha256, sha256, now),
            )
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (rid,)).fetchone()
        return _hydrate_resource(conn, row)


def list_resources(
    db: DatabaseManager,
    *,
    company_id: int | None = None,
    job_id: int | None = None,
    skill_id: int | None = None,
    certification_id: int | None = None,
    resource_type: str | None = None,
    cost_classification: str | None = None,
    status: str | None = None,
    q: str | None = None,
    include_archived: bool = False,
) -> list[ResourceResponse]:
    clauses: list[str] = []
    params: list[Any] = []
    if not include_archived:
        clauses.append("r.is_archived = 0")
    if company_id is not None:
        clauses.append("EXISTS (SELECT 1 FROM resource_company_links rc WHERE rc.resource_id = r.id AND rc.company_id = ?)")
        params.append(company_id)
    if job_id is not None:
        clauses.append("EXISTS (SELECT 1 FROM resource_job_links rj WHERE rj.resource_id = r.id AND rj.job_id = ?)")
        params.append(job_id)
    if skill_id is not None:
        clauses.append("EXISTS (SELECT 1 FROM resource_skill_links rs WHERE rs.resource_id = r.id AND rs.skill_id = ?)")
        params.append(skill_id)
    if certification_id is not None:
        clauses.append("EXISTS (SELECT 1 FROM resource_certification_links rce WHERE rce.resource_id = r.id AND rce.certification_id = ?)")
        params.append(certification_id)
    if resource_type:
        clauses.append("r.resource_type = ?")
        params.append(resource_type)
    if cost_classification:
        clauses.append("r.cost_classification = ?")
        params.append(cost_classification)
    if status:
        clauses.append("r.status = ?")
        params.append(status)
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        clauses.append("(LOWER(r.title) LIKE ? OR LOWER(COALESCE(r.url,'')) LIKE ? OR LOWER(COALESCE(r.summary,'')) LIKE ? OR LOWER(COALESCE(r.notes,'')) LIKE ?)")
        params.extend([like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.connection() as conn:
        rows = conn.execute(
            f"SELECT * FROM resources r {where_sql} ORDER BY r.id DESC;", tuple(params)
        ).fetchall()
        return [_hydrate_resource(conn, row) for row in rows]


def update_resource(
    db: DatabaseManager, resource_id: int, patch: ResourceUpdateRequest
) -> ResourceResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (resource_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Resource {resource_id} was not found.")
        conn.execute(
            """
            UPDATE resources
            SET title = ?, resource_type = ?, cost_classification = ?, summary = ?,
                notes = ?, tags_json = ?, status = ?, is_archived = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                patch.title if patch.title is not None else row["title"],
                patch.resource_type if patch.resource_type is not None else row["resource_type"],
                patch.cost_classification if patch.cost_classification is not None else row["cost_classification"],
                patch.summary if patch.summary is not None else row["summary"],
                patch.notes if patch.notes is not None else row["notes"],
                json.dumps(clean_str_list(patch.tags)) if patch.tags is not None else row["tags_json"],
                patch.status if patch.status is not None else row["status"],
                int(patch.is_archived) if patch.is_archived is not None else row["is_archived"],
                now,
                resource_id,
            ),
        )
        updated = conn.execute("SELECT * FROM resources WHERE id = ?;", (resource_id,)).fetchone()
        return _hydrate_resource(conn, updated)


def link_resource_entities(
    db: DatabaseManager, resource_id: int, payload: ResourceLinkRequest
) -> ResourceResponse:
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (resource_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Resource {resource_id} was not found.")
        _apply_entity_links(
            conn,
            resource_id=resource_id,
            company_ids=payload.company_ids,
            job_ids=payload.job_ids,
            skill_ids=payload.skill_ids,
            certification_ids=payload.certification_ids,
            relevance_note=payload.relevance_note,
        )
        updated = conn.execute("SELECT * FROM resources WHERE id = ?;", (resource_id,)).fetchone()
        return _hydrate_resource(conn, updated)


def delete_resource_db_only(db: DatabaseManager, resource_id: int) -> dict[str, Any]:
    """Delete DB record cleanly while NEVER destroying real user or uploaded files on disk."""
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (resource_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Resource {resource_id} was not found.")
        conn.execute(
            """
            UPDATE workspace_sync_items
            SET resource_id = NULL, item_status = 'deleted_db_preserved_disk', last_synced_at = ?
            WHERE resource_id = ?;
            """,
            (now, resource_id),
        )
        conn.execute("DELETE FROM resources WHERE id = ?;", (resource_id,))
    return {
        "deleted_resource_id": resource_id,
        "preserved_disk_file": row["local_rel_path"],
        "message": "Resource removed from SQLite index; local files on disk were safely preserved.",
    }


def collect_resource_suggestions_from_research(
    db: DatabaseManager, company_id: int
) -> list[ResourceSuggestionResponse]:
    """Stage discovered public research links into a review queue (never auto-saved blindly!)."""
    now = utc_now_iso()
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM companies WHERE id = ?;", (company_id,)).fetchone() is None:
            raise NotFoundError(f"Company {company_id} was not found.")
        src_rows = conn.execute(
            """
            SELECT id, domain, discovered_links_json
            FROM company_research_sources
            WHERE company_id = ? AND is_archived = 0;
            """,
            (company_id,),
        ).fetchall()

        for sr in src_rows:
            links_raw = json.loads(sr["discovered_links_json"] or "[]")
            for item in links_raw:
                if not isinstance(item, dict):
                    continue
                url = str(item.get("url") or "").strip()
                canon = canonicalize_url(url)
                if not canon:
                    continue
                title = str(item.get("label") or item.get("domain") or canon)[:200]
                s_type = str(item.get("suggested_type") or "docs")
                if s_type not in RESOURCE_SUBFOLDERS:
                    s_type = "docs"
                # Conservative cost classification unless public official docs / OSS repo
                cost: CostClassification = (
                    "free"
                    if ("github.com" in canon.lower() or s_type == "docs" or s_type == "article")
                    else "unknown"
                )
                conn.execute(
                    """
                    INSERT OR IGNORE INTO resource_suggestions (
                        company_id, research_source_id, title, url, canonical_url,
                        suggested_type, cost_classification, reason, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?);
                    """,
                    (
                        company_id,
                        int(sr["id"]),
                        title,
                        url,
                        canon,
                        s_type,
                        cost,
                        f"Discovered during public company research on {sr['domain']}.",
                        now,
                    ),
                )

    return list_resource_suggestions(db, company_id)


def list_resource_suggestions(
    db: DatabaseManager, company_id: int
) -> list[ResourceSuggestionResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM resource_suggestions WHERE company_id = ? ORDER BY id DESC;",
            (company_id,),
        ).fetchall()
    return [
        ResourceSuggestionResponse(
            id=r["id"],
            company_id=r["company_id"],
            research_source_id=r["research_source_id"],
            title=r["title"],
            url=r["url"],
            canonical_url=r["canonical_url"],
            suggested_type=r["suggested_type"],
            cost_classification=r["cost_classification"],
            reason=r["reason"],
            status=r["status"],
            approved_resource_id=r["approved_resource_id"],
            created_at=r["created_at"],
            reviewed_at=r["reviewed_at"],
        )
        for r in rows
    ]


def review_resource_suggestion(
    db: DatabaseManager,
    suggestion_id: int,
    payload: ResourceSuggestionReviewRequest,
) -> dict[str, Any]:
    now = utc_now_iso()
    with db.transaction() as conn:
        sug = conn.execute(
            "SELECT * FROM resource_suggestions WHERE id = ?;", (suggestion_id,)
        ).fetchone()
        if sug is None:
            raise NotFoundError(f"Resource suggestion {suggestion_id} was not found.")
        if payload.decision == "reject":
            conn.execute(
                "UPDATE resource_suggestions SET status = 'rejected', reviewed_at = ? WHERE id = ?;",
                (now, suggestion_id),
            )
            return {"suggestion_id": suggestion_id, "status": "rejected", "resource": None}

    res_type: ResourceType = (
        payload.resource_type
        if payload.resource_type is not None
        else (sug["suggested_type"] if sug["suggested_type"] in RESOURCE_SUBFOLDERS else "docs")  # type: ignore[assignment]
    )
    created = create_resource(
        db,
        ResourceCreateRequest(
            title=payload.title or str(sug["title"]),
            resource_type=res_type,
            url=str(sug["url"]),
            cost_classification=payload.cost_classification or sug["cost_classification"],
            source_origin="company_research",
            summary=sug["reason"],
            status="active",
            company_ids=[int(sug["company_id"])],
        ),
    )
    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE resource_suggestions
            SET status = 'approved', approved_resource_id = ?, reviewed_at = ?
            WHERE id = ?;
            """,
            (created.id, now, suggestion_id),
        )
    return {"suggestion_id": suggestion_id, "status": "approved", "resource": created}


def _render_resource_card_md(res: ResourceResponse) -> bytes:
    lines = [
        f"# {res.title}",
        "",
        f"- **Type:** `{res.resource_type}`",
        f"- **Cost Classification:** `{_COST_BADGES.get(res.cost_classification, 'COST UNKNOWN')}` (`{res.cost_classification}`)",
        f"- **Status:** `{res.status}`",
        f"- **Origin:** `{res.source_origin}`",
    ]
    if res.url:
        lines.append(f"- **URL:** {res.url}")
    if res.local_rel_path:
        lines.append(f"- **Vault File:** `{res.local_rel_path}`")
    if res.tags:
        lines.append(f"- **Tags:** {', '.join(res.tags)}")
    if res.summary:
        lines.extend(["", "## Summary", res.summary])
    if res.notes:
        lines.extend(["", "## Study Notes", res.notes])
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def _render_resources_index_md(
    company_name: str,
    resources: list[ResourceResponse],
    discovered_files: list[WorkspaceSyncItemStatus],
) -> bytes:
    lines = [
        f"# Resources Index — {company_name}",
        "",
        "> Managed deterministically by JOB OS Resource Manager (`P6.04`). User-created local files are preserved automatically.",
        "",
        "## Linked Resources",
    ]
    if not resources:
        lines.append("- No linked resources yet.")
    else:
        for r in resources:
            badge = _COST_BADGES.get(r.cost_classification, "COST UNKNOWN")
            target = r.url or r.local_rel_path or "(local note)"
            lines.append(
                f"- **[{badge}] ({r.resource_type} | {r.status})** {r.title} — {target}"
            )
    if discovered_files:
        lines.extend(["", "## Discovered Unimported Local Files"])
        for df in discovered_files:
            lines.append(f"- `{df.relative_path}` (`{df.item_status}`)")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def sync_company_workspace(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    company_id: int,
    *,
    mode: SyncMode = "apply",
    conflict_policy: ConflictPolicy = "preserve_local",
    agent_run_id: int | None = None,
) -> WorkspaceSyncReportResponse:
    """Bidirectional SHA-256-guarded sync for Companies/<Slug>/06_Resources/ without destroying manual files."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required for workspace sync.")

    with db.connection() as conn:
        comp = conn.execute("SELECT * FROM companies WHERE id = ?;", (company_id,)).fetchone()
        if comp is None:
            raise NotFoundError(f"Company {company_id} was not found.")
        comp_name = str(comp["name"])
        comp_slug = str(comp["slug"])

    started_at = utc_now_iso()
    res_base_rel = f"Companies/{comp_slug}/06_Resources"
    index_rel = f"{res_base_rel}/Resources_Index.md"
    manifest_rel = f"{res_base_rel}/resource_manifest.json"

    res_root_path = vault.resolve_safe_path(res_base_rel)
    repaired_missing_tree = not res_root_path.exists()
    if mode == "apply":
        vault.ensure_company_workspace(comp_name)
        for sub in RESOURCE_SUBFOLDERS.values():
            vault.ensure_dir(f"{res_base_rel}/{sub}")

    linked_resources = list_resources(db, company_id=company_id, include_archived=False)
    linked_resources_sorted = sorted(
        linked_resources, key=lambda r: (r.resource_type, r.title.lower(), r.id)
    )

    with db.connection() as conn:
        tracked_rows = conn.execute(
            "SELECT * FROM workspace_sync_items WHERE company_id = ?;", (company_id,)
        ).fetchall()
    tracked_by_path: dict[str, sqlite3.Row] = {str(r["relative_path"]): r for r in tracked_rows}

    # Build expected generated resource cards
    desired_files: list[tuple[str, str, int | None, bytes]] = []
    expected_managed_paths: set[str] = {index_rel, manifest_rel}
    for r in linked_resources_sorted:
        sub = RESOURCE_SUBFOLDERS.get(r.resource_type, "Notes")
        card_name = f"res_{r.id}_{_safe_slug(r.title)}.md"
        card_rel = f"{res_base_rel}/{sub}/{card_name}"
        expected_managed_paths.add(card_rel)
        desired_files.append((card_rel, "generated_card", r.id, _render_resource_card_md(r)))
        if r.local_rel_path:
            expected_managed_paths.add(r.local_rel_path)

    # Scan existing disk tree inside 06_Resources/ safely for unknown user files & SHA-256 checks
    discovered_files: list[WorkspaceSyncItemStatus] = []
    disk_hashes: dict[str, str] = {}
    if res_root_path.is_dir():
        for p in sorted(res_root_path.rglob("*"), key=lambda x: str(x).lower()):
            if not p.is_file() or p.name.startswith("."):
                continue
            resolved = p.resolve(strict=False)
            try:
                rel = resolved.relative_to(vault.root_dir).as_posix()
            except ValueError:
                continue
            file_bytes = resolved.read_bytes()
            f_sha = _sha256_bytes(file_bytes)
            disk_hashes[rel] = f_sha

            prev = tracked_by_path.get(rel)
            is_known_file_rec = prev is not None and prev["origin_kind"] in {"uploaded_file", "user_local_file"}
            if rel not in expected_managed_paths and not is_known_file_rec:
                discovered_files.append(
                    WorkspaceSyncItemStatus(
                        id=prev["id"] if prev else None,
                        relative_path=rel,
                        origin_kind="user_local_file",
                        item_status="discovered_untracked",
                        written_sha256=prev["written_sha256"] if prev else None,
                        disk_sha256=f_sha,
                        last_synced_at=started_at,
                    )
                )

    index_bytes = _render_resources_index_md(
        comp_name, linked_resources_sorted, discovered_files
    )
    manifest_payload = {
        "schema_version": "p6.04_v1",
        "company_id": company_id,
        "company_name": comp_name,
        "company_slug": comp_slug,
        "resources": [
            {
                "id": r.id,
                "title": r.title,
                "resource_type": r.resource_type,
                "cost_classification": r.cost_classification,
                "url": r.canonical_url or r.url,
                "local_rel_path": r.local_rel_path,
                "status": r.status,
            }
            for r in linked_resources_sorted
        ],
        "discovered_local_files": [d.relative_path for d in discovered_files],
    }
    manifest_bytes = (json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    desired_files.append((index_rel, "generated_index", None, index_bytes))
    desired_files.append((manifest_rel, "generated_manifest", None, manifest_bytes))

    actions: list[WorkspaceSyncPlanAction] = []
    conflicts: list[WorkspaceSyncItemStatus] = []
    files_created = 0
    files_updated = 0
    conflicts_detected = 0

    now = utc_now_iso()
    db_updates: list[tuple[Any, ...]] = []

    for rel_path, origin_kind, res_id, content_bytes in desired_files:
        new_sha = _sha256_bytes(content_bytes)
        cur_sha = disk_hashes.get(rel_path)
        prev = tracked_by_path.get(rel_path)

        if cur_sha is None:
            actions.append(
                WorkspaceSyncPlanAction(
                    relative_path=rel_path,
                    action="create",
                    reason="Missing on disk; ready to create cleanly.",
                )
            )
            files_created += 1
            if mode == "apply":
                rel_dir = str(Path(rel_path).parent).replace("\\", "/")
                fname = Path(rel_path).name
                vault.write_file_bytes(rel_dir, fname, content_bytes)
                db_updates.append((company_id, res_id, rel_path, origin_kind, "synced", new_sha, new_sha, now))
        elif cur_sha == new_sha:
            actions.append(
                WorkspaceSyncPlanAction(
                    relative_path=rel_path,
                    action="unchanged",
                    reason="Disk checksum matches DB state.",
                )
            )
            if mode == "apply":
                db_updates.append((company_id, res_id, rel_path, origin_kind, "synced", new_sha, cur_sha, now))
        else:
            user_modified = prev is None or prev["written_sha256"] != cur_sha
            if user_modified and conflict_policy == "preserve_local":
                conflicts_detected += 1
                c_item = WorkspaceSyncItemStatus(
                    id=prev["id"] if prev else None,
                    relative_path=rel_path,
                    origin_kind=origin_kind,
                    item_status="conflict_local_modified",
                    written_sha256=prev["written_sha256"] if prev else None,
                    disk_sha256=cur_sha,
                    last_synced_at=now,
                )
                conflicts.append(c_item)
                actions.append(
                    WorkspaceSyncPlanAction(
                        relative_path=rel_path,
                        action="conflict_preserved",
                        reason="File was modified manually on disk; preserved local changes instead of overwriting.",
                    )
                )
                if mode == "apply":
                    db_updates.append(
                        (
                            company_id,
                            res_id,
                            rel_path,
                            origin_kind,
                            "conflict_local_modified",
                            prev["written_sha256"] if prev else None,
                            cur_sha,
                            now,
                        )
                    )
            else:
                files_updated += 1
                actions.append(
                    WorkspaceSyncPlanAction(
                        relative_path=rel_path,
                        action="update",
                        reason="Safe update (no local conflict, or overwrite approved).",
                    )
                )
                if mode == "apply":
                    rel_dir = str(Path(rel_path).parent).replace("\\", "/")
                    fname = Path(rel_path).name
                    vault.write_file_bytes(rel_dir, fname, content_bytes)
                    db_updates.append((company_id, res_id, rel_path, origin_kind, "synced", new_sha, new_sha, now))

    # Preserve tracked deleted-DB files safely in audit actions
    for prev_path, prev_row in tracked_by_path.items():
        if prev_row["item_status"] == "deleted_db_preserved_disk" and prev_path in disk_hashes:
            actions.append(
                WorkspaceSyncPlanAction(
                    relative_path=prev_path,
                    action="preserved_deleted_db",
                    reason="DB resource deleted; disk file safely preserved.",
                )
            )
    for df in discovered_files:
        actions.append(
            WorkspaceSyncPlanAction(
                relative_path=df.relative_path,
                action="discovered_untracked",
                reason="Local file exists in 06_Resources/ and can be imported into DB.",
            )
        )

    final_status = (
        "partial_conflict"
        if conflicts_detected > 0
        else ("repaired" if (mode == "apply" and repaired_missing_tree) else "succeeded")
    )
    completed_at = utc_now_iso()
    idx_sha = _sha256_bytes(index_bytes)
    man_sha = _sha256_bytes(manifest_bytes)

    with db.transaction() as conn:
        for row_vals in db_updates:
            conn.execute(
                """
                INSERT INTO workspace_sync_items (
                    company_id, resource_id, relative_path, origin_kind, item_status,
                    written_sha256, disk_sha256, last_synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(company_id, relative_path) DO UPDATE SET
                    resource_id = excluded.resource_id,
                    origin_kind = excluded.origin_kind,
                    item_status = excluded.item_status,
                    written_sha256 = excluded.written_sha256,
                    disk_sha256 = excluded.disk_sha256,
                    last_synced_at = excluded.last_synced_at;
                """,
                row_vals,
            )
        if mode == "apply":
            for df in discovered_files:
                conn.execute(
                    """
                    INSERT INTO workspace_sync_items (
                        company_id, resource_id, relative_path, origin_kind, item_status,
                        written_sha256, disk_sha256, last_synced_at
                    ) VALUES (?, NULL, ?, 'user_local_file', 'discovered_untracked', NULL, ?, ?)
                    ON CONFLICT(company_id, relative_path) DO UPDATE SET
                        disk_sha256 = excluded.disk_sha256,
                        last_synced_at = excluded.last_synced_at;
                    """,
                    (company_id, df.relative_path, df.disk_sha256, now),
                )

        cur = conn.execute(
            """
            INSERT INTO workspace_sync_runs (
                company_id, agent_run_id, sync_mode, status, manifest_sha256, index_sha256,
                files_created, files_updated, conflicts_detected, orphaned_files_detected,
                errors_count, details_json, started_at, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?);
            """,
            (
                company_id,
                agent_run_id,
                mode,
                final_status,
                man_sha,
                idx_sha,
                files_created,
                files_updated,
                conflicts_detected,
                len(discovered_files),
                json.dumps({"actions": [a.model_dump() for a in actions]}),
                started_at,
                completed_at,
            ),
        )
        run_id = int(cur.lastrowid)

    return WorkspaceSyncReportResponse(
        id=run_id,
        company_id=company_id,
        company_name=comp_name,
        company_slug=comp_slug,
        agent_run_id=agent_run_id,
        sync_mode=mode,
        status=final_status,
        manifest_rel_path=manifest_rel,
        index_rel_path=index_rel,
        manifest_sha256=man_sha,
        index_sha256=idx_sha,
        files_created=files_created,
        files_updated=files_updated,
        conflicts_detected=conflicts_detected,
        orphaned_files_detected=len(discovered_files),
        errors_count=0,
        actions=actions,
        discovered_files=discovered_files,
        conflicts=conflicts,
        started_at=started_at,
        completed_at=completed_at,
    )


def import_local_workspace_file(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    company_id: int,
    payload: ImportLocalWorkspaceFileRequest,
) -> ResourceResponse:
    """Explicitly import a discovered local file inside Companies/<Slug>/06_Resources/ into SQLite."""
    with db.connection() as conn:
        comp = conn.execute("SELECT * FROM companies WHERE id = ?;", (company_id,)).fetchone()
        if comp is None:
            raise NotFoundError(f"Company {company_id} was not found.")
        comp_slug = str(comp["slug"])

    allowed_prefix = f"Companies/{comp_slug}/06_Resources/"
    target_path = vault.resolve_safe_path(payload.relative_path)
    norm_rel = target_path.relative_to(vault.root_dir).as_posix()
    if not norm_rel.startswith(allowed_prefix) or not target_path.is_file():
        raise BadRequestError(
            f"File must exist inside '{allowed_prefix}'."
        )
    ext = target_path.suffix.lower()
    if ext not in ALLOWED_RESOURCE_EXTENSIONS:
        raise BadRequestError(f"File extension '{ext}' is not supported for resource import.")

    raw_bytes = target_path.read_bytes()
    sha256 = _sha256_bytes(raw_bytes)
    now = utc_now_iso()

    with db.transaction() as conn:
        existing_file = conn.execute(
            "SELECT resource_id FROM resource_file_records WHERE relative_path = ?;",
            (norm_rel,),
        ).fetchone()
        if existing_file is not None:
            rid = int(existing_file["resource_id"])
            _apply_entity_links(
                conn,
                resource_id=rid,
                company_ids=[company_id],
                job_ids=[],
                skill_ids=[],
                certification_ids=[],
            )
            row = conn.execute("SELECT * FROM resources WHERE id = ?;", (rid,)).fetchone()
            return _hydrate_resource(conn, row, dedup=True)

        cur = conn.execute(
            """
            INSERT INTO resources (
                title, resource_type, local_rel_path, cost_classification, source_origin,
                notes, tags_json, status, content_sha256, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'workspace_import', ?, '[]', 'active', ?, ?, ?);
            """,
            (
                payload.title or target_path.name,
                payload.resource_type,
                norm_rel,
                payload.cost_classification,
                payload.notes,
                sha256,
                now,
                now,
            ),
        )
        rid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO resource_file_records (
                resource_id, original_filename, safe_filename, relative_path,
                file_extension, size_bytes, sha256, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (rid, target_path.name, target_path.name, norm_rel, ext, len(raw_bytes), sha256, now),
        )
        _apply_entity_links(
            conn,
            resource_id=rid,
            company_ids=[company_id],
            job_ids=[],
            skill_ids=[],
            certification_ids=[],
        )
        conn.execute(
            """
            INSERT INTO workspace_sync_items (
                company_id, resource_id, relative_path, origin_kind, item_status,
                written_sha256, disk_sha256, last_synced_at
            ) VALUES (?, ?, ?, 'user_local_file', 'imported_to_db', ?, ?, ?)
            ON CONFLICT(company_id, relative_path) DO UPDATE SET
                resource_id = excluded.resource_id,
                item_status = 'imported_to_db',
                disk_sha256 = excluded.disk_sha256,
                last_synced_at = excluded.last_synced_at;
            """,
            (company_id, rid, norm_rel, sha256, sha256, now),
        )
        row = conn.execute("SELECT * FROM resources WHERE id = ?;", (rid,)).fetchone()
        return _hydrate_resource(conn, row)


def sync_all_company_workspaces(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    *,
    mode: SyncMode = "apply",
    conflict_policy: ConflictPolicy = "preserve_local",
) -> SyncAllWorkspacesResponse:
    """Run controlled workspace synchronization across every company directory."""
    with db.connection() as conn:
        ids = [int(r["id"]) for r in conn.execute("SELECT id FROM companies ORDER BY id ASC;").fetchall()]
    reports = [
        sync_company_workspace(db, vault, cid, mode=mode, conflict_policy=conflict_policy)
        for cid in ids
    ]
    return SyncAllWorkspacesResponse(
        total_companies=len(reports),
        succeeded=sum(1 for r in reports if r.status in {"succeeded", "repaired"}),
        conflicts_total=sum(r.conflicts_detected for r in reports),
        reports=reports,
    )
