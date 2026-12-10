"""P10.01 Contact Manager, Deduplication, Chronological Interaction Log & Follow-Up Integration."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
import sqlite3
from typing import Any
from urllib.parse import urlparse

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import (
    clean_optional_str,
    decode_json_list,
    sort_and_paginate_items,
    today_in_timezone,
    utc_now_iso,
)
from app.db import DatabaseManager
from app.schemas.contacts import (
    ContactCreate,
    ContactDedupDecisionResponse,
    ContactDetailResponse,
    ContactDuplicateCandidate,
    ContactFollowUpScheduleRequest,
    ContactInteractionAuditLogResponse,
    ContactInteractionCreate,
    ContactInteractionNotesUpdate,
    ContactInteractionResponse,
    ContactMarkDistinctRequest,
    ContactMergeRequest,
    ContactOpportunityLinkCreate,
    ContactOpportunityLinkResponse,
    ContactStatusHistoryResponse,
    ContactStatusUpdateRequest,
    ContactSummaryResponse,
    ContactUpdate,
)
from app.schemas.followups import FollowUpCreate, FollowUpResponse
from app.schemas.search import PaginatedResponse
from app.services import followups_service
from app.services.settings_service import load_preferences

_MERGEABLE_FIELDS = frozenset(
    {
        "current_title",
        "organization_name",
        "primary_company_id",
        "email",
        "linkedin_url",
        "other_url",
        "phone",
        "location_or_timezone",
        "discovery_source",
        "preferred_channel",
    }
)


def normalize_email(email: str | None) -> str | None:
    cleaned = clean_optional_str(email)
    return cleaned.lower() if cleaned else None


def normalize_linkedin_slug(url: str | None) -> str | None:
    cleaned = clean_optional_str(url)
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/+", "/", parsed.path.strip("/")).lower()
    if "linkedin.com" in host and path:
        return path
    return f"{host}/{path}".strip("/") if path else host


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _sync_last_interaction_in_conn(conn: sqlite3.Connection, contact_id: int) -> None:
    row = conn.execute(
        """
        SELECT interaction_at, channel
        FROM contact_interactions
        WHERE contact_id = ?
        ORDER BY interaction_at DESC, id DESC LIMIT 1;
        """,
        (contact_id,),
    ).fetchone()
    conn.execute(
        """
        UPDATE contacts
        SET last_interaction_at = ?, last_interaction_channel = ?, updated_at = ?
        WHERE id = ?;
        """,
        (
            row["interaction_at"] if row else None,
            row["channel"] if row else None,
            utc_now_iso(),
            contact_id,
        ),
    )


def _find_duplicates_for_contact_row(
    conn: sqlite3.Connection, target: sqlite3.Row
) -> list[ContactDuplicateCandidate]:
    cid = int(target["id"])
    t_email = target["normalized_email"]
    t_li = target["normalized_linkedin_slug"]
    t_name = re.sub(r"\s+", " ", str(target["full_name"]).strip().lower())
    t_org = re.sub(
        r"\s+", " ", str(target["organization_name"] or "").strip().lower()
    )
    t_comp_id = target["primary_company_id"]

    dismissed_rows = conn.execute(
        """
        SELECT survivor_contact_id, merged_contact_id
        FROM contact_dedup_decisions
        WHERE decision = 'marked_distinct'
          AND (survivor_contact_id = ? OR merged_contact_id = ?);
        """,
        (cid, cid),
    ).fetchall()
    dismissed_ids = {
        int(r["merged_contact_id"] if int(r["survivor_contact_id"]) == cid else r["survivor_contact_id"])
        for r in dismissed_rows
    }

    others = conn.execute(
        """
        SELECT * FROM contacts
        WHERE id != ? AND merged_into_contact_id IS NULL
        ORDER BY id ASC;
        """,
        (cid,),
    ).fetchall()

    candidates: list[ContactDuplicateCandidate] = []
    for o in others:
        oid = int(o["id"])
        if oid in dismissed_ids:
            continue
        reasons: list[str] = []
        conf: str = "medium"
        if t_email and o["normalized_email"] and t_email == o["normalized_email"]:
            reasons.append("Exact normalized email match")
            conf = "high"
        if t_li and o["normalized_linkedin_slug"] and t_li == o["normalized_linkedin_slug"]:
            reasons.append("Exact normalized LinkedIn profile URL match")
            conf = "high"

        o_name = re.sub(r"\s+", " ", str(o["full_name"]).strip().lower())
        o_org = re.sub(r"\s+", " ", str(o["organization_name"] or "").strip().lower())
        same_org = bool(
            (t_comp_id is not None and o["primary_company_id"] == t_comp_id)
            or (t_org and o_org and t_org == o_org)
        )
        if t_name and o_name and t_name == o_name and (same_org or (not t_org and not o_org)):
            reasons.append("Same full name and company/organization context")

        if reasons:
            candidates.append(
                ContactDuplicateCandidate(
                    contact_id=oid,
                    full_name=o["full_name"],
                    organization_name=o["organization_name"],
                    current_title=o["current_title"],
                    email=o["email"],
                    linkedin_url=o["linkedin_url"],
                    relationship_status=o["relationship_status"],
                    match_reasons=reasons,
                    confidence="high" if conf == "high" else "medium",
                )
            )
    return candidates


def _compute_recent_contact_warning(interactions: list[ContactInteractionResponse]) -> str | None:
    if not interactions:
        return None
    now_utc = datetime.now(timezone.utc)
    recent_outgoing = [
        it
        for it in interactions
        if it.direction == "outgoing"
        and (_parse_iso_dt(it.interaction_at) or now_utc) >= now_utc - timedelta(days=14)
    ]
    if not recent_outgoing:
        return None
    latest_out = recent_outgoing[0]
    latest_dt = _parse_iso_dt(latest_out.interaction_at)
    if latest_dt and latest_dt >= now_utc - timedelta(days=3):
        return (
            f"Recent outgoing interaction logged on {latest_out.interaction_at[:10]} "
            f"({latest_out.channel}); review history carefully before following up too soon."
        )
    consecutive_unanswered = 0
    for it in interactions:
        if it.direction == "incoming":
            break
        if it.direction == "outgoing":
            consecutive_unanswered += 1
    if consecutive_unanswered >= 2:
        return (
            f"{consecutive_unanswered} recent outgoing touchpoints without an incoming reply yet; "
            "avoid repetitive follow-ups."
        )
    return None


def _hydrate_opportunity_links(
    conn: sqlite3.Connection, contact_id: int
) -> list[ContactOpportunityLinkResponse]:
    rows = conn.execute(
        """
        SELECT l.*, c.name AS comp_name, j.title AS job_title, a.current_status AS app_status
        FROM contact_opportunity_links l
        LEFT JOIN companies c ON c.id = l.company_id
        LEFT JOIN jobs j ON j.id = l.job_id
        LEFT JOIN applications a ON a.id = l.application_id
        WHERE l.contact_id = ? AND l.is_active = 1
        ORDER BY l.id DESC;
        """,
        (contact_id,),
    ).fetchall()
    return [
        ContactOpportunityLinkResponse(
            id=int(r["id"]),
            contact_id=int(r["contact_id"]),
            company_id=r["company_id"],
            company_name=r["comp_name"],
            job_id=r["job_id"],
            job_title=r["job_title"],
            application_id=r["application_id"],
            application_status=r["app_status"],
            relationship_role=r["relationship_role"],
            context_note=r["context_note"],
            is_active=bool(r["is_active"]),
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        for r in rows
    ]


def _hydrate_interactions(
    conn: sqlite3.Connection, contact_id: int
) -> list[ContactInteractionResponse]:
    rows = conn.execute(
        """
        SELECT i.*, c.name AS comp_name, j.title AS job_title
        FROM contact_interactions i
        LEFT JOIN companies c ON c.id = i.company_id
        LEFT JOIN jobs j ON j.id = i.job_id
        WHERE i.contact_id = ?
        ORDER BY i.interaction_at DESC, i.id DESC;
        """,
        (contact_id,),
    ).fetchall()
    out: list[ContactInteractionResponse] = []
    for r in rows:
        audits = conn.execute(
            """
            SELECT * FROM contact_interaction_audit_logs
            WHERE interaction_id = ?
            ORDER BY id DESC;
            """,
            (int(r["id"]),),
        ).fetchall()
        out.append(
            ContactInteractionResponse(
                id=int(r["id"]),
                contact_id=int(r["contact_id"]),
                company_id=r["company_id"],
                company_name=r["comp_name"],
                job_id=r["job_id"],
                job_title=r["job_title"],
                application_id=r["application_id"],
                outreach_draft_id=r["outreach_draft_id"],
                interaction_at=r["interaction_at"],
                channel=r["channel"],
                direction=r["direction"],
                interaction_type=r["interaction_type"],
                summary=r["summary"],
                private_notes=r["private_notes"],
                outcome=r["outcome"],
                follow_up_required=bool(r["follow_up_required"]),
                follow_up_id=r["follow_up_id"],
                is_edited=bool(r["is_edited"]),
                audit_logs=[
                    ContactInteractionAuditLogResponse(
                        id=int(a["id"]),
                        interaction_id=int(a["interaction_id"]),
                        action=a["action"],
                        previous_snapshot=json.loads(a["previous_snapshot_json"] or "{}"),
                        new_snapshot=json.loads(a["new_snapshot_json"] or "{}"),
                        reason=a["reason"],
                        created_at=a["created_at"],
                    )
                    for a in audits
                ],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
        )
    return out


def _hydrate_summary(conn: sqlite3.Connection, row: sqlite3.Row) -> ContactSummaryResponse:
    cid = int(row["id"])
    comp_name = None
    if row["primary_company_id"] is not None:
        crow = conn.execute(
            "SELECT name FROM companies WHERE id = ?;", (int(row["primary_company_id"]),)
        ).fetchone()
        comp_name = crow["name"] if crow else None

    counts = conn.execute(
        """
        SELECT
            (SELECT COUNT(DISTINCT job_id) FROM contact_opportunity_links WHERE contact_id = ? AND is_active = 1 AND job_id IS NOT NULL) AS jobs_cnt,
            (SELECT COUNT(*) FROM contact_interactions WHERE contact_id = ?) AS int_cnt,
            (SELECT COUNT(*) FROM follow_ups WHERE contact_id = ? AND base_status IN ('open', 'snoozed')) AS fu_cnt;
        """,
        (cid, cid, cid),
    ).fetchone()
    dups = _find_duplicates_for_contact_row(conn, row)
    return ContactSummaryResponse(
        id=cid,
        full_name=row["full_name"],
        current_title=row["current_title"],
        organization_name=row["organization_name"] or comp_name,
        primary_company_id=row["primary_company_id"],
        primary_company_name=comp_name,
        category=row["category"],
        email=row["email"],
        linkedin_url=row["linkedin_url"],
        phone=row["phone"],
        preferred_channel=row["preferred_channel"],
        relationship_status=row["relationship_status"],
        do_not_contact=bool(row["do_not_contact"]),
        do_not_contact_reason=row["do_not_contact_reason"],
        last_interaction_at=row["last_interaction_at"],
        last_interaction_channel=row["last_interaction_channel"],
        next_follow_up_date=row["next_follow_up_date"],
        linked_jobs_count=int(counts["jobs_cnt"] or 0) if counts else 0,
        interactions_count=int(counts["int_cnt"] or 0) if counts else 0,
        open_follow_ups_count=int(counts["fu_cnt"] or 0) if counts else 0,
        duplicate_candidates_count=len(dups),
        is_archived=bool(row["is_archived"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _hydrate_detail(
    db: DatabaseManager, conn: sqlite3.Connection, contact_id: int
) -> ContactDetailResponse:
    row = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
    if row is None:
        raise NotFoundError(f"Contact {contact_id} was not found.")
    summary = _hydrate_summary(conn, row)
    links = _hydrate_opportunity_links(conn, contact_id)
    interactions = _hydrate_interactions(conn, contact_id)
    hist_rows = conn.execute(
        "SELECT * FROM contact_status_history WHERE contact_id = ? ORDER BY id DESC;",
        (contact_id,),
    ).fetchall()
    dups = _find_duplicates_for_contact_row(conn, row)

    prefs = load_preferences(db)
    today_local = today_in_timezone(prefs.timezone)
    fu_rows = conn.execute(
        f"""
        {followups_service._BASE_SELECT}
        WHERE f.contact_id = ?
        ORDER BY COALESCE(f.snoozed_until, f.due_date) ASC, f.id DESC;
        """,
        (contact_id,),
    ).fetchall()
    fu_items: list[FollowUpResponse] = [
        followups_service._row_to_followup(fr, today_local) for fr in fu_rows
    ]

    return ContactDetailResponse(
        **summary.model_dump(),
        other_url=row["other_url"],
        location_or_timezone=row["location_or_timezone"],
        discovery_source=row["discovery_source"],
        relationship_context=row["relationship_context"],
        private_notes=row["private_notes"],
        merged_into_contact_id=row["merged_into_contact_id"],
        recent_contact_warning=_compute_recent_contact_warning(interactions),
        opportunity_links=links,
        interactions=interactions,
        status_history=[
            ContactStatusHistoryResponse(
                id=int(h["id"]),
                contact_id=int(h["contact_id"]),
                from_status=h["from_status"],
                to_status=h["to_status"],
                reason=h["reason"],
                actor=h["actor"],
                changed_at=h["changed_at"],
            )
            for h in hist_rows
        ],
        follow_ups=fu_items,
        duplicate_candidates=dups,
    )


def _insert_opportunity_link_in_conn(
    conn: sqlite3.Connection,
    *,
    contact_id: int,
    link: ContactOpportunityLinkCreate,
    now: str,
) -> None:
    if link.company_id is None and link.job_id is None and link.application_id is None:
        raise BadRequestError("Specify at least company_id, job_id, or application_id to link.")

    comp_id = link.company_id
    job_id = link.job_id
    app_id = link.application_id

    if app_id is not None:
        ar = conn.execute(
            "SELECT id, job_id, company_id FROM applications WHERE id = ?;", (app_id,)
        ).fetchone()
        if ar is None:
            raise NotFoundError(f"Application {app_id} was not found.")
        if job_id is None:
            job_id = ar["job_id"]
        if comp_id is None:
            comp_id = ar["company_id"]

    if job_id is not None:
        jr = conn.execute("SELECT id, company_id FROM jobs WHERE id = ?;", (job_id,)).fetchone()
        if jr is None:
            raise NotFoundError(f"Job {job_id} was not found.")
        if comp_id is None:
            comp_id = jr["company_id"]

    if comp_id is not None:
        cr = conn.execute("SELECT id FROM companies WHERE id = ?;", (comp_id,)).fetchone()
        if cr is None:
            raise NotFoundError(f"Company {comp_id} was not found.")

    dup = conn.execute(
        """
        SELECT id FROM contact_opportunity_links
        WHERE contact_id = ?
          AND COALESCE(company_id, -1) = COALESCE(?, -1)
          AND COALESCE(job_id, -1) = COALESCE(?, -1)
          AND COALESCE(application_id, -1) = COALESCE(?, -1)
          AND is_active = 1;
        """,
        (contact_id, comp_id, job_id, app_id),
    ).fetchone()
    if dup is not None:
        return

    conn.execute(
        """
        INSERT INTO contact_opportunity_links (
            contact_id, company_id, job_id, application_id, relationship_role, context_note,
            is_active, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?);
        """,
        (
            contact_id,
            comp_id,
            job_id,
            app_id,
            clean_optional_str(link.relationship_role),
            clean_optional_str(link.context_note),
            now,
            now,
        ),
    )


def create_contact(db: DatabaseManager, payload: ContactCreate) -> ContactDetailResponse:
    """Create a contact record (flags duplicates transparently rather than merging silently)."""
    now = utc_now_iso()
    norm_email = normalize_email(payload.email)
    norm_li = normalize_linkedin_slug(payload.linkedin_url)
    dnc_flag = 1 if (payload.do_not_contact or payload.relationship_status == "do_not_contact") else 0
    eff_status = "do_not_contact" if dnc_flag and payload.relationship_status == "new" else payload.relationship_status
    if payload.relationship_status == "do_not_contact":
        dnc_flag = 1
    is_arch = 1 if eff_status == "archived" else 0

    with db.transaction() as conn:
        org_name = clean_optional_str(payload.organization_name)
        if payload.primary_company_id is not None:
            comp = conn.execute(
                "SELECT id, name FROM companies WHERE id = ?;", (payload.primary_company_id,)
            ).fetchone()
            if comp is None:
                raise NotFoundError(f"Company {payload.primary_company_id} was not found.")
            if not org_name:
                org_name = comp["name"]

        cur = conn.execute(
            """
            INSERT INTO contacts (
                full_name, current_title, organization_name, primary_company_id, category,
                email, normalized_email, linkedin_url, normalized_linkedin_slug, other_url,
                phone, location_or_timezone, discovery_source, relationship_context, private_notes,
                preferred_channel, relationship_status, do_not_contact, do_not_contact_reason,
                is_archived, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.full_name.strip(),
                clean_optional_str(payload.current_title),
                org_name,
                payload.primary_company_id,
                payload.category,
                clean_optional_str(payload.email),
                norm_email,
                clean_optional_str(payload.linkedin_url),
                norm_li,
                clean_optional_str(payload.other_url),
                clean_optional_str(payload.phone),
                clean_optional_str(payload.location_or_timezone),
                clean_optional_str(payload.discovery_source),
                clean_optional_str(payload.relationship_context),
                clean_optional_str(payload.private_notes),
                payload.preferred_channel,
                eff_status,
                dnc_flag,
                clean_optional_str(payload.do_not_contact_reason),
                is_arch,
                now,
                now,
            ),
        )
        cid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO contact_status_history (
                contact_id, from_status, to_status, reason, actor, changed_at
            ) VALUES (?, NULL, ?, 'contact_created', 'user', ?);
            """,
            (cid, eff_status, now),
        )
        for opp in payload.initial_opportunities:
            _insert_opportunity_link_in_conn(conn, contact_id=cid, link=opp, now=now)

        if payload.primary_company_id is not None and not payload.initial_opportunities:
            _insert_opportunity_link_in_conn(
                conn,
                contact_id=cid,
                link=ContactOpportunityLinkCreate(
                    company_id=payload.primary_company_id,
                    relationship_role=payload.category,
                ),
                now=now,
            )

        return _hydrate_detail(db, conn, cid)


def get_contact_detail(db: DatabaseManager, contact_id: int) -> ContactDetailResponse:
    with db.connection() as conn:
        return _hydrate_detail(db, conn, contact_id)


def update_contact(
    db: DatabaseManager, contact_id: int, payload: ContactUpdate
) -> ContactDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")

        updates: dict[str, Any] = {"updated_at": now}
        patch = payload.model_dump(exclude_unset=True)
        for fld in (
            "full_name",
            "current_title",
            "organization_name",
            "category",
            "other_url",
            "phone",
            "location_or_timezone",
            "discovery_source",
            "relationship_context",
            "private_notes",
            "preferred_channel",
            "do_not_contact_reason",
        ):
            if fld in patch:
                val = patch[fld]
                updates[fld] = val.strip() if isinstance(val, str) and val.strip() else None

        if "primary_company_id" in patch:
            pcid = patch["primary_company_id"]
            if pcid is not None:
                comp = conn.execute("SELECT id, name FROM companies WHERE id = ?;", (pcid,)).fetchone()
                if comp is None:
                    raise NotFoundError(f"Company {pcid} was not found.")
                if "organization_name" not in updates and not row["organization_name"]:
                    updates["organization_name"] = comp["name"]
            updates["primary_company_id"] = pcid

        if "email" in patch:
            updates["email"] = clean_optional_str(patch["email"])
            updates["normalized_email"] = normalize_email(patch["email"])

        if "linkedin_url" in patch:
            updates["linkedin_url"] = clean_optional_str(patch["linkedin_url"])
            updates["normalized_linkedin_slug"] = normalize_linkedin_slug(patch["linkedin_url"])

        if "do_not_contact" in patch and patch["do_not_contact"] is not None:
            dnc = bool(patch["do_not_contact"])
            updates["do_not_contact"] = 1 if dnc else 0
            if dnc and row["relationship_status"] != "do_not_contact":
                updates["relationship_status"] = "do_not_contact"
                conn.execute(
                    """
                    INSERT INTO contact_status_history (
                        contact_id, from_status, to_status, reason, actor, changed_at
                    ) VALUES (?, ?, 'do_not_contact', ?, 'user', ?);
                    """,
                    (
                        contact_id,
                        row["relationship_status"],
                        updates.get("do_not_contact_reason") or "Marked Do Not Contact",
                        now,
                    ),
                )
            elif not dnc and row["relationship_status"] == "do_not_contact":
                updates["relationship_status"] = "not_contacted"
                conn.execute(
                    """
                    INSERT INTO contact_status_history (
                        contact_id, from_status, to_status, reason, actor, changed_at
                    ) VALUES (?, 'do_not_contact', 'not_contacted', 'Do Not Contact flag cleared', 'user', ?);
                    """,
                    (contact_id, now),
                )

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE contacts SET {set_sql} WHERE id = ?;",
            (*updates.values(), contact_id),
        )
        return _hydrate_detail(db, conn, contact_id)


def update_relationship_status(
    db: DatabaseManager,
    contact_id: int,
    payload: ContactStatusUpdateRequest,
) -> ContactDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        row = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")
        prev_status = str(row["relationship_status"])
        new_status = payload.to_status
        dnc_flag = 1 if new_status == "do_not_contact" else (0 if prev_status == "do_not_contact" else int(row["do_not_contact"]))
        arch_flag = 1 if new_status == "archived" else (0 if prev_status == "archived" and row["merged_into_contact_id"] is None else int(row["is_archived"]))
        dnc_reason = (
            clean_optional_str(payload.do_not_contact_reason) or clean_optional_str(payload.reason)
            if new_status == "do_not_contact"
            else row["do_not_contact_reason"]
        )
        conn.execute(
            """
            UPDATE contacts
            SET relationship_status = ?,
                do_not_contact = ?,
                do_not_contact_reason = ?,
                is_archived = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (new_status, dnc_flag, dnc_reason, arch_flag, now, contact_id),
        )
        conn.execute(
            """
            INSERT INTO contact_status_history (
                contact_id, from_status, to_status, reason, actor, changed_at
            ) VALUES (?, ?, ?, ?, 'user', ?);
            """,
            (contact_id, prev_status, new_status, clean_optional_str(payload.reason), now),
        )
        return _hydrate_detail(db, conn, contact_id)


def link_opportunity(
    db: DatabaseManager, contact_id: int, payload: ContactOpportunityLinkCreate
) -> ContactDetailResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        if conn.execute("SELECT id FROM contacts WHERE id = ?;", (contact_id,)).fetchone() is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")
        _insert_opportunity_link_in_conn(conn, contact_id=contact_id, link=payload, now=now)
        conn.execute("UPDATE contacts SET updated_at = ? WHERE id = ?;", (now, contact_id))
        return _hydrate_detail(db, conn, contact_id)


def unlink_opportunity(
    db: DatabaseManager, contact_id: int, link_id: int
) -> ContactDetailResponse:
    """Deactivate opportunity link cleanly without deleting historical interactions."""
    now = utc_now_iso()
    with db.transaction() as conn:
        lrow = conn.execute(
            "SELECT id FROM contact_opportunity_links WHERE id = ? AND contact_id = ?;",
            (link_id, contact_id),
        ).fetchone()
        if lrow is None:
            raise NotFoundError(f"Opportunity link {link_id} was not found for contact {contact_id}.")
        conn.execute(
            "UPDATE contact_opportunity_links SET is_active = 0, updated_at = ? WHERE id = ?;",
            (now, link_id),
        )
        return _hydrate_detail(db, conn, contact_id)


def create_interaction(
    db: DatabaseManager, contact_id: int, payload: ContactInteractionCreate
) -> ContactDetailResponse:
    """Record a confirmed interaction (never auto-created from drafts; enforces DNC guard on outgoing)."""
    now = utc_now_iso()
    int_at = clean_optional_str(payload.interaction_at) or now
    with db.transaction() as conn:
        crow = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        if crow is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")
        if payload.direction == "outgoing" and (crow["do_not_contact"] or crow["relationship_status"] == "do_not_contact"):
            raise ConflictError(
                f"Contact '{crow['full_name']}' is marked Do Not Contact; outgoing outreach interactions cannot be logged until DNC is cleared."
            )

        comp_id = payload.company_id or crow["primary_company_id"]
        if comp_id is not None:
            if conn.execute("SELECT id FROM companies WHERE id = ?;", (comp_id,)).fetchone() is None:
                raise NotFoundError(f"Company {comp_id} was not found.")
        if payload.job_id is not None:
            if conn.execute("SELECT id FROM jobs WHERE id = ?;", (payload.job_id,)).fetchone() is None:
                raise NotFoundError(f"Job {payload.job_id} was not found.")
        if payload.application_id is not None:
            if conn.execute("SELECT id FROM applications WHERE id = ?;", (payload.application_id,)).fetchone() is None:
                raise NotFoundError(f"Application {payload.application_id} was not found.")

        cur = conn.execute(
            """
            INSERT INTO contact_interactions (
                contact_id, company_id, job_id, application_id, outreach_draft_id,
                interaction_at, channel, direction, interaction_type,
                summary, private_notes, outcome, follow_up_required, follow_up_id,
                is_edited, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?);
            """,
            (
                contact_id,
                comp_id,
                payload.job_id,
                payload.application_id,
                payload.outreach_draft_id,
                int_at,
                payload.channel,
                payload.direction,
                payload.interaction_type,
                payload.summary.strip(),
                clean_optional_str(payload.private_notes),
                clean_optional_str(payload.outcome),
                1 if payload.follow_up_required else 0,
                payload.complete_follow_up_id,
                now,
                now,
            ),
        )
        iid = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO contact_interaction_audit_logs (
                interaction_id, contact_id, action, previous_snapshot_json, new_snapshot_json, reason, created_at
            ) VALUES (?, ?, 'created', '{}', ?, 'confirmed_interaction_logged', ?);
            """,
            (
                iid,
                contact_id,
                json.dumps(
                    {
                        "summary": payload.summary.strip(),
                        "private_notes": clean_optional_str(payload.private_notes),
                        "outcome": clean_optional_str(payload.outcome),
                    },
                    ensure_ascii=False,
                ),
                now,
            ),
        )
        _sync_last_interaction_in_conn(conn, contact_id)

        if payload.complete_follow_up_id is not None:
            frow = conn.execute(
                "SELECT id, contact_id FROM follow_ups WHERE id = ?;",
                (payload.complete_follow_up_id,),
            ).fetchone()
            if frow is not None and frow["contact_id"] in {None, contact_id}:
                conn.execute(
                    """
                    UPDATE follow_ups
                    SET base_status = 'completed', snoozed_until = NULL, completed_at = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (now, now, int(frow["id"])),
                )
                followups_service.sync_contact_next_followup_in_conn(conn, contact_id)

        # Conservative status update: ONLY update if user explicitly chose a new status or safe initial outgoing contact
        prev_status = str(crow["relationship_status"])
        target_status = payload.new_relationship_status
        if target_status is None and payload.direction == "outgoing" and prev_status in {"new", "not_contacted"}:
            target_status = "contacted"
        elif target_status is None and payload.direction == "incoming" and prev_status in {"new", "not_contacted", "contacted"}:
            # Note: NEVER automatically infer 'referral_discussed'! Only mark 'responded'.
            target_status = "responded"

        if target_status and target_status != prev_status:
            conn.execute(
                "UPDATE contacts SET relationship_status = ?, updated_at = ? WHERE id = ?;",
                (target_status, now, contact_id),
            )
            conn.execute(
                """
                INSERT INTO contact_status_history (
                    contact_id, from_status, to_status, reason, actor, changed_at
                ) VALUES (?, ?, ?, ?, 'user', ?);
                """,
                (contact_id, prev_status, target_status, f"Interaction #{iid}: {payload.interaction_type}", now),
            )

        return _hydrate_detail(db, conn, contact_id)


def update_interaction_notes(
    db: DatabaseManager,
    contact_id: int,
    interaction_id: int,
    payload: ContactInteractionNotesUpdate,
) -> ContactDetailResponse:
    """Correct interaction notes while recording complete before/after audit trail."""
    now = utc_now_iso()
    with db.transaction() as conn:
        irow = conn.execute(
            "SELECT * FROM contact_interactions WHERE id = ? AND contact_id = ?;",
            (interaction_id, contact_id),
        ).fetchone()
        if irow is None:
            raise NotFoundError(f"Interaction {interaction_id} not found for contact {contact_id}.")
        prev_snap = {
            "summary": irow["summary"],
            "private_notes": irow["private_notes"],
            "outcome": irow["outcome"],
        }
        new_summary = payload.summary.strip() if payload.summary is not None else irow["summary"]
        new_notes = (
            clean_optional_str(payload.private_notes)
            if "private_notes" in payload.model_fields_set
            else irow["private_notes"]
        )
        new_outcome = (
            clean_optional_str(payload.outcome)
            if "outcome" in payload.model_fields_set
            else irow["outcome"]
        )
        new_snap = {"summary": new_summary, "private_notes": new_notes, "outcome": new_outcome}

        conn.execute(
            """
            UPDATE contact_interactions
            SET summary = ?, private_notes = ?, outcome = ?, is_edited = 1, updated_at = ?
            WHERE id = ?;
            """,
            (new_summary, new_notes, new_outcome, now, interaction_id),
        )
        conn.execute(
            """
            INSERT INTO contact_interaction_audit_logs (
                interaction_id, contact_id, action, previous_snapshot_json, new_snapshot_json, reason, created_at
            ) VALUES (?, ?, 'notes_edited', ?, ?, ?, ?);
            """,
            (
                interaction_id,
                contact_id,
                json.dumps(prev_snap, ensure_ascii=False),
                json.dumps(new_snap, ensure_ascii=False),
                payload.reason.strip(),
                now,
            ),
        )
        return _hydrate_detail(db, conn, contact_id)


def schedule_contact_follow_up(
    db: DatabaseManager,
    contact_id: int,
    payload: ContactFollowUpScheduleRequest,
) -> FollowUpResponse:
    """Create a contact-linked reminder inside the shared P2.09 follow_ups system cleanly."""
    with db.connection() as conn:
        crow = conn.execute(
            "SELECT id, full_name, primary_company_id FROM contacts WHERE id = ?;",
            (contact_id,),
        ).fetchone()
        if crow is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")
    return followups_service.create_follow_up(
        db,
        FollowUpCreate(
            contact_id=contact_id,
            contact_name=crow["full_name"],
            company_id=payload.company_id or crow["primary_company_id"],
            application_id=payload.application_id,
            title=payload.title,
            description=payload.reason,
            due_date=payload.due_date,
            due_time=payload.due_time,
            reminder_type="recruiter_ping",
            priority=payload.priority,
        ),
    )


def list_duplicate_candidates(
    db: DatabaseManager, contact_id: int
) -> list[ContactDuplicateCandidate]:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Contact {contact_id} was not found.")
        return _find_duplicates_for_contact_row(conn, row)


def mark_duplicates_distinct(
    db: DatabaseManager, contact_id: int, payload: ContactMarkDistinctRequest
) -> ContactDedupDecisionResponse:
    if contact_id == payload.other_contact_id:
        raise BadRequestError("Cannot compare a contact to itself.")
    now = utc_now_iso()
    with db.transaction() as conn:
        r1 = conn.execute("SELECT id FROM contacts WHERE id = ?;", (contact_id,)).fetchone()
        r2 = conn.execute("SELECT id FROM contacts WHERE id = ?;", (payload.other_contact_id,)).fetchone()
        if r1 is None or r2 is None:
            raise NotFoundError("Both contact IDs must exist.")
        cur = conn.execute(
            """
            INSERT INTO contact_dedup_decisions (
                survivor_contact_id, merged_contact_id, decision, match_reasons_json, merged_snapshot_json, notes, decided_at
            ) VALUES (?, ?, 'marked_distinct', '[]', '{}', ?, ?);
            """,
            (contact_id, payload.other_contact_id, clean_optional_str(payload.notes), now),
        )
        return ContactDedupDecisionResponse(
            id=int(cur.lastrowid),
            survivor_contact_id=contact_id,
            merged_contact_id=payload.other_contact_id,
            decision="marked_distinct",
            match_reasons=[],
            notes=clean_optional_str(payload.notes),
            decided_at=now,
        )


def merge_contacts(
    db: DatabaseManager, survivor_id: int, payload: ContactMergeRequest
) -> ContactDetailResponse:
    """Confirm manual merge preserving ALL interactions, opportunity links, follow-ups, and notes."""
    dup_id = payload.duplicate_contact_id
    if survivor_id == dup_id:
        raise BadRequestError("Survivor and duplicate contact IDs must differ.")
    now = utc_now_iso()
    with db.transaction() as conn:
        surv = conn.execute("SELECT * FROM contacts WHERE id = ?;", (survivor_id,)).fetchone()
        dup = conn.execute("SELECT * FROM contacts WHERE id = ?;", (dup_id,)).fetchone()
        if surv is None or dup is None:
            raise NotFoundError("Both survivor and duplicate contact records must exist.")
        if dup["merged_into_contact_id"] is not None:
            raise ConflictError(f"Contact #{dup_id} was already merged earlier.")

        dups_found = _find_duplicates_for_contact_row(conn, surv)
        match_reasons = next(
            (d.match_reasons for d in dups_found if d.contact_id == dup_id),
            ["Manual merge confirmed by user"],
        )

        # Preserve notes and relationship context without discarding anything
        merged_notes_parts = [clean_optional_str(surv["private_notes"])]
        dup_notes = clean_optional_str(dup["private_notes"])
        if dup_notes:
            merged_notes_parts.append(f"[Merged from Contact #{dup_id} ({dup['full_name']})]: {dup_notes}")
        dup_ctx = clean_optional_str(dup["relationship_context"])
        surv_ctx = clean_optional_str(surv["relationship_context"])
        merged_ctx = (
            surv_ctx
            if not dup_ctx or (surv_ctx and dup_ctx in surv_ctx)
            else (f"{surv_ctx} | {dup_ctx}" if surv_ctx else dup_ctx)
        )

        updates: dict[str, Any] = {
            "private_notes": "\n\n".join(p for p in merged_notes_parts if p) or None,
            "relationship_context": merged_ctx,
            "updated_at": now,
        }
        prefer_set = set(payload.prefer_fields_from_duplicate) & _MERGEABLE_FIELDS
        for fld in _MERGEABLE_FIELDS:
            if fld in prefer_set and dup[fld] is not None:
                updates[fld] = dup[fld]
            elif surv[fld] is None and dup[fld] is not None:
                updates[fld] = dup[fld]
        if "email" in updates:
            updates["normalized_email"] = normalize_email(updates["email"])
        if "linkedin_url" in updates:
            updates["normalized_linkedin_slug"] = normalize_linkedin_slug(updates["linkedin_url"])

        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(
            f"UPDATE contacts SET {set_sql} WHERE id = ?;", (*updates.values(), survivor_id)
        )

        # Reassign interactions cleanly (recording audit rows)
        dup_ints = conn.execute(
            "SELECT id, summary, private_notes, outcome FROM contact_interactions WHERE contact_id = ?;",
            (dup_id,),
        ).fetchall()
        for di in dup_ints:
            conn.execute(
                "UPDATE contact_interactions SET contact_id = ?, updated_at = ? WHERE id = ?;",
                (survivor_id, now, int(di["id"])),
            )
            conn.execute(
                """
                INSERT INTO contact_interaction_audit_logs (
                    interaction_id, contact_id, action, previous_snapshot_json, new_snapshot_json, reason, created_at
                ) VALUES (?, ?, 'reassigned_on_merge', ?, ?, ?, ?);
                """,
                (
                    int(di["id"]),
                    survivor_id,
                    json.dumps({"previous_contact_id": dup_id}),
                    json.dumps({"survivor_contact_id": survivor_id}),
                    f"Merged contact #{dup_id} into #{survivor_id}",
                    now,
                ),
            )

        # Move opportunity links without creating duplicate active links
        dup_links = conn.execute(
            "SELECT * FROM contact_opportunity_links WHERE contact_id = ? AND is_active = 1;",
            (dup_id,),
        ).fetchall()
        for dl in dup_links:
            _insert_opportunity_link_in_conn(
                conn,
                contact_id=survivor_id,
                link=ContactOpportunityLinkCreate(
                    company_id=dl["company_id"],
                    job_id=dl["job_id"],
                    application_id=dl["application_id"],
                    relationship_role=dl["relationship_role"],
                    context_note=dl["context_note"],
                ),
                now=now,
            )
            conn.execute(
                "UPDATE contact_opportunity_links SET is_active = 0, updated_at = ? WHERE id = ?;",
                (now, int(dl["id"])),
            )

        # Reassign follow-ups & P10.02 outreach drafts (when table exists)
        conn.execute(
            "UPDATE follow_ups SET contact_id = ?, contact_name = ?, updated_at = ? WHERE contact_id = ?;",
            (survivor_id, surv["full_name"], now, dup_id),
        )
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='outreach_drafts';"
        ).fetchone() is not None:
            conn.execute(
                "UPDATE outreach_drafts SET contact_id = ?, updated_at = ? WHERE contact_id = ?;",
                (survivor_id, now, dup_id),
            )

        conn.execute(
            """
            INSERT INTO contact_dedup_decisions (
                survivor_contact_id, merged_contact_id, decision, match_reasons_json,
                merged_snapshot_json, notes, decided_at
            ) VALUES (?, ?, 'merged', ?, ?, ?, ?);
            """,
            (
                survivor_id,
                dup_id,
                json.dumps(match_reasons),
                json.dumps({k: dup[k] for k in dup.keys()}, default=str, ensure_ascii=False),
                clean_optional_str(payload.notes),
                now,
            ),
        )
        conn.execute(
            """
            UPDATE contacts
            SET merged_into_contact_id = ?,
                is_archived = 1,
                relationship_status = 'archived',
                updated_at = ?
            WHERE id = ?;
            """,
            (survivor_id, now, dup_id),
        )
        conn.execute(
            """
            INSERT INTO contact_status_history (
                contact_id, from_status, to_status, reason, actor, changed_at
            ) VALUES (?, ?, 'archived', ?, 'user', ?);
            """,
            (dup_id, dup["relationship_status"], f"Merged into contact #{survivor_id}", now),
        )

        _sync_last_interaction_in_conn(conn, survivor_id)
        followups_service.sync_contact_next_followup_in_conn(conn, survivor_id)
        return _hydrate_detail(db, conn, survivor_id)


_CONTACT_SORT_KEYS = {
    "updated_at": lambda c: c.updated_at,
    "created_at": lambda c: c.created_at,
    "full_name": lambda c: c.full_name.lower(),
    "last_interaction_at": lambda c: c.last_interaction_at or "",
    "next_follow_up_date": lambda c: c.next_follow_up_date or "9999-12-31",
}


def browse_contacts(
    db: DatabaseManager,
    *,
    category: str | None = None,
    company_id: int | None = None,
    relationship_status: str | None = None,
    follow_up_filter: str | None = None,
    recently_contacted_days: int | None = None,
    do_not_contact: bool | None = None,
    include_archived: bool = False,
    q: str | None = None,
    sort_by: str = "updated_at",
    sort_order: str = "desc",
    limit: int | None = 20,
    offset: int = 0,
) -> PaginatedResponse[ContactSummaryResponse]:
    prefs = load_preferences(db)
    today_iso = today_in_timezone(prefs.timezone).isoformat()

    clauses: list[str] = ["c.merged_into_contact_id IS NULL"]
    params: list[Any] = []
    if not include_archived:
        clauses.append("c.is_archived = 0")
    if category:
        clauses.append("c.category = ?")
        params.append(category)
    if company_id is not None:
        clauses.append(
            "(c.primary_company_id = ? OR EXISTS (SELECT 1 FROM contact_opportunity_links l WHERE l.contact_id = c.id AND l.company_id = ? AND l.is_active = 1))"
        )
        params.extend([company_id, company_id])
    if relationship_status:
        clauses.append("c.relationship_status = ?")
        params.append(relationship_status)
    if do_not_contact is not None:
        clauses.append("c.do_not_contact = ?")
        params.append(1 if do_not_contact else 0)
    if follow_up_filter == "overdue":
        clauses.append("c.next_follow_up_date IS NOT NULL AND c.next_follow_up_date < ?")
        params.append(today_iso)
    elif follow_up_filter == "due_today":
        clauses.append("c.next_follow_up_date = ?")
        params.append(today_iso)
    elif follow_up_filter == "due_or_overdue":
        clauses.append("c.next_follow_up_date IS NOT NULL AND c.next_follow_up_date <= ?")
        params.append(today_iso)
    elif follow_up_filter == "upcoming":
        clauses.append("c.next_follow_up_date IS NOT NULL AND c.next_follow_up_date > ?")
        params.append(today_iso)
    if recently_contacted_days is not None and recently_contacted_days > 0:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=recently_contacted_days)).isoformat()
        clauses.append("c.last_interaction_at IS NOT NULL AND c.last_interaction_at >= ?")
        params.append(cutoff)
    if q and q.strip():
        like = f"%{q.strip()}%"
        clauses.append(
            "(c.full_name LIKE ? OR COALESCE(c.organization_name, '') LIKE ? OR COALESCE(c.current_title, '') LIKE ? OR COALESCE(c.email, '') LIKE ? OR COALESCE(c.private_notes, '') LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(clauses)}"
    with db.connection() as conn:
        rows = conn.execute(
            f"SELECT c.* FROM contacts c {where_sql} ORDER BY c.id DESC;", tuple(params)
        ).fetchall()
        summaries = [_hydrate_summary(conn, r) for r in rows]

    sliced, total = sort_and_paginate_items(
        summaries,
        sort_by=sort_by,
        sort_order=sort_order,
        key_builders=_CONTACT_SORT_KEYS,
        limit=limit,
        offset=offset,
    )
    page_size = limit or max(1, total)
    page = (offset // page_size) + 1 if page_size > 0 else 1
    return PaginatedResponse[ContactSummaryResponse](
        items=sliced,
        total=total,
        limit=limit or total,
        offset=offset,
        page=page,
        page_size=page_size,
        sort_by=sort_by,
        sort_order=sort_order,  # type: ignore[arg-type]
    )
