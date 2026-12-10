"""Safe SQLite FTS5 + parameterized multi-entity global search service (P3.03)."""

from __future__ import annotations

import re
import sqlite3

from app.core.exceptions import BadRequestError
from app.core.helpers import today_in_timezone
from app.db import DatabaseManager
from app.schemas.search import (
    GlobalSearchGroup,
    GlobalSearchHit,
    GlobalSearchResponse,
    SearchEntityType,
)
from app.services.application_states import STATE_MAP
from app.services.settings_service import load_preferences

_ALL_ENTITIES: tuple[SearchEntityType, ...] = (
    "jobs",
    "companies",
    "applications",
    "skills",
    "follow_ups",
    "contacts",
)
_ALNUM_TOKEN_RE = re.compile(r"[A-Za-z0-9]+")


def _extract_safe_tokens(query: str) -> list[str]:
    """Split user query into clean lowercase whitespace tokens (max 8 tokens)."""
    parts = [p.strip() for p in query.strip().split() if p.strip()]
    return parts[:8]


def _build_fts_match_expression(query: str) -> str | None:
    """Build an injection-proof SQLite FTS5 prefix MATCH expression from alphanumeric subtokens."""
    alnum_tokens = [m.group(0).lower() for m in _ALNUM_TOKEN_RE.finditer(query)]
    seen: list[str] = []
    for tok in alnum_tokens:
        if tok not in seen:
            seen.append(tok)
    if not seen:
        return None
    # Quoting + prefix * protects against FTS5 operators (OR, AND, NOT, NEAR, :, -, +, quotes)
    return " AND ".join(f'"{tok}"*' for tok in seen[:8])


def _extract_snippet(text: str | None, tokens: list[str], *, max_len: int = 130) -> str | None:
    if not text or not text.strip():
        return None
    collapsed = " ".join(text.split())
    lowered = collapsed.lower()
    pos = -1
    for tok in tokens:
        idx = lowered.find(tok.lower())
        if idx != -1:
            pos = idx
            break
    if pos == -1:
        return collapsed[:max_len] + ("..." if len(collapsed) > max_len else "")
    start = max(0, pos - 40)
    end = min(len(collapsed), pos + max_len - 40)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(collapsed) else ""
    return f"{prefix}{collapsed[start:end]}{suffix}"


def _like_clauses(columns: list[str], tokens: list[str]) -> tuple[str, list[str]]:
    """Construct safe parameterized AND-of-OR LIKE predicates with explicit ESCAPE '\\'."""
    parts: list[str] = []
    params: list[str] = []
    for tok in tokens:
        escaped = tok.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_").lower()
        pattern = f"%{escaped}%"
        or_group = " OR ".join(f"LOWER(COALESCE({col}, '')) LIKE ? ESCAPE '\\'" for col in columns)
        parts.append(f"({or_group})")
        params.extend([pattern] * len(columns))
    return " AND ".join(parts), params


def _search_jobs(
    conn: sqlite3.Connection, query: str, tokens: list[str], limit: int
) -> tuple[int, list[GlobalSearchHit]]:
    fts_expr = _build_fts_match_expression(query)
    matched_ids: list[int] = []
    fts_total = 0

    # Use FTS5 whenever query contains alphanumeric tokens, verified against LIKE for punctuation-heavy terms (e.g. C++)
    has_special_punct = any(not tok.isalnum() for tok in tokens)
    if fts_expr and not has_special_punct:
        try:
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM jobs_fts WHERE jobs_fts MATCH ?;",
                (fts_expr,),
            ).fetchone()
            fts_total = int(count_row["cnt"]) if count_row else 0
            rows = conn.execute(
                """
                SELECT
                    j.id, j.title, j.company_name, j.location, j.work_mode,
                    j.extracted_skills_json, j.jd_raw_text, j.is_active
                FROM jobs_fts f
                INNER JOIN jobs j ON j.id = f.job_id
                WHERE jobs_fts MATCH ?
                ORDER BY bm25(jobs_fts), j.id DESC
                LIMIT ?;
                """,
                (fts_expr, limit),
            ).fetchall()
            matched_ids = [int(r["id"]) for r in rows]
        except sqlite3.OperationalError:
            matched_ids = []
            fts_total = 0

    if not fts_expr or has_special_punct or fts_total == 0:
        where_sql, params = _like_clauses(
            ["j.title", "j.company_name", "j.location", "j.extracted_skills_json", "j.jd_raw_text"],
            tokens,
        )
        total_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM jobs j WHERE {where_sql};",
            params,
        ).fetchone()
        fts_total = int(total_row["cnt"]) if total_row else 0
        rows = conn.execute(
            f"""
            SELECT j.id, j.title, j.company_name, j.location, j.work_mode,
                   j.extracted_skills_json, j.jd_raw_text, j.is_active
            FROM jobs j
            WHERE {where_sql}
            ORDER BY j.id DESC
            LIMIT ?;
            """,
            [*params, limit],
        ).fetchall()
        matched_ids = [int(r["id"]) for r in rows]

    hits: list[GlobalSearchHit] = []
    if matched_ids:
        for r in rows:
            snippet = _extract_snippet(r["jd_raw_text"], tokens)
            hits.append(
                GlobalSearchHit(
                    entity_type="jobs",
                    id=int(r["id"]),
                    title=r["title"],
                    subtitle=f"{r['company_name']}{f' · {r['location']}' if r['location'] else ''} · {r['work_mode']}",
                    snippet=snippet,
                    matched_field="job",
                    badge_label="Active" if r["is_active"] else "Archived",
                    route_path=f"/jobs/{r['id']}",
                    metadata={"work_mode": r["work_mode"], "is_active": bool(r["is_active"])},
                )
            )
    return fts_total, hits


def _search_companies(
    conn: sqlite3.Connection, tokens: list[str], limit: int
) -> tuple[int, list[GlobalSearchHit]]:
    where_sql, params = _like_clauses(
        ["name", "industry", "website_url", "hq_location", "notes"], tokens
    )
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM companies WHERE {where_sql};", params).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT id, name, industry, website_url, hq_location, workspace_status
        FROM companies
        WHERE {where_sql}
        ORDER BY id DESC
        LIMIT ?;
        """,
        [*params, limit],
    ).fetchall()
    hits = [
        GlobalSearchHit(
            entity_type="companies",
            id=int(r["id"]),
            title=r["name"],
            subtitle=" · ".join(
                p for p in [r["industry"], r["hq_location"], r["website_url"]] if p
            )
            or "Company Workspace",
            snippet=r["website_url"],
            matched_field="company",
            badge_label=r["workspace_status"],
            route_path=f"/companies?q={r['name']}&highlight={r['id']}",
            metadata={"workspace_status": r["workspace_status"]},
        )
        for r in rows
    ]
    return total, hits


def _search_applications(
    conn: sqlite3.Connection, tokens: list[str], limit: int
) -> tuple[int, list[GlobalSearchHit]]:
    where_sql, params = _like_clauses(
        ["job_title_snapshot", "company_name_snapshot", "current_status", "next_action", "notes"],
        tokens,
    )
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM applications WHERE {where_sql};", params).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT id, job_id, job_title_snapshot, company_name_snapshot, current_status, next_action, notes, attempt_number
        FROM applications
        WHERE {where_sql}
        ORDER BY last_activity_at DESC, id DESC
        LIMIT ?;
        """,
        [*params, limit],
    ).fetchall()
    hits: list[GlobalSearchHit] = []
    for r in rows:
        st = str(r["current_status"])
        st_label = STATE_MAP[st].label if st in STATE_MAP else st  # type: ignore[index]
        hits.append(
            GlobalSearchHit(
                entity_type="applications",
                id=int(r["id"]),
                title=f"{r['job_title_snapshot']} — {r['company_name_snapshot']}",
                subtitle=f"Attempt #{r['attempt_number']} · Status: {st_label}",
                snippet=_extract_snippet(r["notes"] or r["next_action"], tokens),
                matched_field="application",
                badge_label=st_label,
                route_path=f"/applications?status={st}&highlight={r['id']}",
                metadata={"job_id": int(r["job_id"]), "status": st},
            )
        )
    return total, hits


def _search_skills(
    conn: sqlite3.Connection, tokens: list[str], limit: int
) -> tuple[int, list[GlobalSearchHit]]:
    where_sql, params = _like_clauses(["display_name", "category", "notes"], tokens)
    total = int(
        conn.execute(f"SELECT COUNT(*) FROM skills WHERE {where_sql};", params).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT id, display_name, category, proficiency_level, notes
        FROM skills
        WHERE {where_sql}
        ORDER BY proficiency_level DESC, LOWER(display_name) ASC
        LIMIT ?;
        """,
        [*params, limit],
    ).fetchall()
    hits = [
        GlobalSearchHit(
            entity_type="skills",
            id=int(r["id"]),
            title=r["display_name"],
            subtitle=f"{r['category']} · Proficiency {r['proficiency_level']}",
            snippet=_extract_snippet(r["notes"], tokens),
            matched_field="skill",
            badge_label=r["proficiency_level"],
            route_path=f"/skills?q={r['display_name']}&highlight={r['id']}",
            metadata={"proficiency_level": r["proficiency_level"]},
        )
        for r in rows
    ]
    return total, hits


def _search_follow_ups(
    conn: sqlite3.Connection, tokens: list[str], limit: int, today_iso: str
) -> tuple[int, list[GlobalSearchHit]]:
    where_sql, params = _like_clauses(
        [
            "f.title",
            "f.description",
            "f.contact_name",
            "a.company_name_snapshot",
            "a.job_title_snapshot",
            "c.name",
        ],
        tokens,
    )
    base_from = """
    FROM follow_ups f
    LEFT JOIN applications a ON a.id = f.application_id
    LEFT JOIN companies c ON c.id = f.company_id
    """
    total = int(
        conn.execute(f"SELECT COUNT(*) {base_from} WHERE {where_sql};", params).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT
            f.id, f.title, f.description, f.due_date, f.snoozed_until,
            f.base_status, f.priority,
            COALESCE(c.name, a.company_name_snapshot) AS comp_name,
            a.job_title_snapshot
        {base_from}
        WHERE {where_sql}
        ORDER BY COALESCE(f.snoozed_until, f.due_date) ASC, f.id DESC
        LIMIT ?;
        """,
        [*params, limit],
    ).fetchall()
    hits: list[GlobalSearchHit] = []
    for r in rows:
        eff = r["snoozed_until"] if (r["base_status"] == "snoozed" and r["snoozed_until"]) else r["due_date"]
        if r["base_status"] in {"completed", "dismissed"}:
            bucket = r["base_status"]
        elif eff < today_iso:
            bucket = "overdue"
        elif eff == today_iso:
            bucket = "due_today"
        else:
            bucket = "snoozed" if r["base_status"] == "snoozed" else "upcoming"

        hits.append(
            GlobalSearchHit(
                entity_type="follow_ups",
                id=int(r["id"]),
                title=r["title"],
                subtitle=f"Due {eff}{f' · {r['comp_name']}' if r['comp_name'] else ''}",
                snippet=_extract_snippet(r["description"], tokens),
                matched_field="follow_up",
                badge_label=bucket.replace("_", " "),
                route_path=f"/follow-ups?bucket={bucket}&q={r['title']}",
                metadata={"priority": r["priority"], "due_date": eff},
            )
        )
    return total, hits


def _search_contacts(
    conn: sqlite3.Connection, tokens: list[str], limit: int
) -> tuple[int, list[GlobalSearchHit]]:
    where_sql, params = _like_clauses(
        [
            "co.full_name",
            "co.organization_name",
            "co.current_title",
            "co.email",
            "co.private_notes",
        ],
        tokens,
    )
    total = int(
        conn.execute(
            f"SELECT COUNT(*) FROM contacts co WHERE co.merged_into_contact_id IS NULL AND {where_sql};",
            params,
        ).fetchone()[0]
    )
    rows = conn.execute(
        f"""
        SELECT co.id, co.full_name, co.current_title, co.organization_name, co.category,
               co.relationship_status, co.private_notes
        FROM contacts co
        WHERE co.merged_into_contact_id IS NULL AND {where_sql}
        ORDER BY co.updated_at DESC, co.id DESC
        LIMIT ?;
        """,
        [*params, limit],
    ).fetchall()
    hits = [
        GlobalSearchHit(
            entity_type="contacts",
            id=int(r["id"]),
            title=r["full_name"],
            subtitle=f"{r['current_title'] or r['category']}{f' · {r['organization_name']}' if r['organization_name'] else ''}",
            snippet=_extract_snippet(r["private_notes"], tokens),
            matched_field="contact",
            badge_label=str(r["relationship_status"]).replace("_", " "),
            route_path=f"/networking?contact={r['id']}",
            metadata={"category": r["category"]},
        )
        for r in rows
    ]
    return total, hits


def global_search(
    db: DatabaseManager,
    *,
    query: str,
    entity_types: list[SearchEntityType] | None = None,
    limit_per_group: int = 6,
) -> GlobalSearchResponse:
    """Search across all currently implemented JOB OS database domains using safe parameterized queries."""
    tokens = _extract_safe_tokens(query)
    selected_types = entity_types or list(_ALL_ENTITIES)
    for t in selected_types:
        if t not in _ALL_ENTITIES:
            raise BadRequestError(
                f"Unsupported search entity type '{t}'. Supported: {list(_ALL_ENTITIES)}."
            )

    if not tokens:
        return GlobalSearchResponse(
            query=query.strip(),
            tokens=[],
            total_count=0,
            groups=[],
            indexed_entities=selected_types,
        )

    prefs = load_preferences(db)
    today_iso = today_in_timezone(prefs.timezone).isoformat()

    groups: list[GlobalSearchGroup] = []
    total_count = 0
    with db.connection() as conn:
        for et in selected_types:
            if et == "jobs":
                cnt, hits = _search_jobs(conn, query, tokens, limit_per_group)
                label = "Jobs"
            elif et == "companies":
                cnt, hits = _search_companies(conn, tokens, limit_per_group)
                label = "Companies"
            elif et == "applications":
                cnt, hits = _search_applications(conn, tokens, limit_per_group)
                label = "Applications"
            elif et == "skills":
                cnt, hits = _search_skills(conn, tokens, limit_per_group)
                label = "Skills"
            elif et == "contacts":
                cnt, hits = _search_contacts(conn, tokens, limit_per_group)
                label = "Contacts"
            else:
                cnt, hits = _search_follow_ups(conn, tokens, limit_per_group, today_iso)
                label = "Follow-Ups"

            total_count += cnt
            groups.append(
                GlobalSearchGroup(
                    entity_type=et,
                    label=label,
                    total_matches=cnt,
                    results=hits,
                )
            )

    return GlobalSearchResponse(
        query=query.strip(),
        tokens=tokens,
        total_count=total_count,
        groups=groups,
        indexed_entities=selected_types,
    )
