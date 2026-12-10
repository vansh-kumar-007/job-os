"""P7.05A Formal Resume Version Traceability, Human-Readable Diff Summary & Approval State Machine."""

from __future__ import annotations

import difflib
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import clean_optional_str, decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.resume_tailoring import (
    DiffSummaryChangeItem,
    ResumeTailoredVersionResponse,
    ResumeVersionApprovalEventResponse,
    ResumeVersionComparisonResponse,
    ResumeVersionDetailResponse,
    ResumeVersionDiffSummary,
    ResumeVersionStatus,
    ResumeVersionTransitionRequest,
)
from app.services.vault import WorkspaceVaultManager


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _strip_tex_tokens(tex_text: str) -> list[str]:
    plain = re.sub(r"\\textbf\{([^{}]*)\}", r"\1", tex_text)
    plain = re.sub(r"\\textit\{([^{}]*)\}", r"\1", plain)
    plain = re.sub(r"\\[a-zA-Z]+\s*", " ", plain)
    plain = re.sub(r"[{}]", "", plain)
    return [tok.strip() for tok in plain.split(",") if tok.strip()]


def _live_hashes_for_version(
    vault: WorkspaceVaultManager | None, row: sqlite3.Row
) -> tuple[str | None, str | None]:
    if vault is None:
        return None, None
    pdf_sha: str | None = None
    tex_sha: str | None = None
    if row["compiled_pdf_rel_path"]:
        try:
            pdf_path = vault.resolve_safe_path(str(row["compiled_pdf_rel_path"]))
            if pdf_path.is_file():
                pdf_sha = _sha256_file(pdf_path)
        except Exception:
            pdf_sha = None
    if row["tailored_tex_rel_path"]:
        try:
            tex_path = vault.resolve_safe_path(str(row["tailored_tex_rel_path"]))
            if tex_path.is_file():
                tex_sha = _sha256_file(tex_path)
        except Exception:
            tex_sha = None
    return pdf_sha, tex_sha


def _row_to_event(row: sqlite3.Row) -> ResumeVersionApprovalEventResponse:
    try:
        details = json.loads(row["details_json"] or "{}")
    except json.JSONDecodeError:
        details = {}
    return ResumeVersionApprovalEventResponse(
        id=int(row["id"]),
        version_id=int(row["version_id"]),
        job_id=int(row["job_id"]),
        event_type=row["event_type"],
        from_status=row["from_status"],
        to_status=row["to_status"],
        actor=row["actor"],
        qa_run_id=row["qa_run_id"],
        pdf_sha256=row["pdf_sha256"],
        acknowledged_warnings=decode_json_list(row["acknowledged_warnings_json"]),
        reason=row["reason"],
        details=details if isinstance(details, dict) else {},
        created_at=row["created_at"],
    )


def append_approval_event_in_conn(
    conn: sqlite3.Connection,
    *,
    version_id: int,
    job_id: int,
    event_type: str,
    from_status: str | None,
    to_status: str,
    actor: str = "user",
    qa_run_id: int | None = None,
    pdf_sha256: str | None = None,
    acknowledged_warnings: list[str] | None = None,
    reason: str | None = None,
    details: dict[str, Any] | None = None,
    created_at: str | None = None,
) -> int:
    ts = created_at or utc_now_iso()
    cur = conn.execute(
        """
        INSERT INTO resume_version_approval_events (
            version_id, job_id, event_type, from_status, to_status, actor,
            qa_run_id, pdf_sha256, acknowledged_warnings_json, reason, details_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            version_id,
            job_id,
            event_type,
            from_status,
            to_status,
            actor,
            qa_run_id,
            pdf_sha256,
            json.dumps(acknowledged_warnings or []),
            clean_optional_str(reason),
            json.dumps(details or {}),
            ts,
        ),
    )
    return int(cur.lastrowid)


def build_diff_summary_in_conn(
    conn: sqlite3.Connection, version_id: int
) -> ResumeVersionDiffSummary:
    """Compute structured, human-readable diff & traceability summary from SQLite records."""
    ver = conn.execute(
        "SELECT * FROM resume_tailored_versions WHERE id = ?;", (version_id,)
    ).fetchone()
    if ver is None:
        raise NotFoundError(f"Tailored resume version {version_id} was not found.")

    run = conn.execute(
        "SELECT * FROM resume_tailor_runs WHERE id = ?;", (ver["tailor_run_id"],)
    ).fetchone()
    changes = conn.execute(
        """
        SELECT c.*, m.source_title AS map_source_title
        FROM resume_tailor_changes c
        LEFT JOIN jd_requirement_evidence_maps m ON m.id = c.evidence_map_id
        WHERE c.tailor_run_id = ?
        ORDER BY c.change_order ASC, c.id ASC;
        """,
        (ver["tailor_run_id"],),
    ).fetchall()

    parent_ver_num: int | None = None
    if ver["parent_version_id"] is not None:
        p_row = conn.execute(
            "SELECT version_number FROM resume_tailored_versions WHERE id = ?;",
            (ver["parent_version_id"],),
        ).fetchone()
        if p_row is not None:
            parent_ver_num = int(p_row["version_number"])

    sections_modified: list[str] = []
    seen_secs: set[str] = set()
    bullets_changed: list[DiffSummaryChangeItem] = []
    skills_added: list[str] = []
    skills_removed: list[str] = []
    evidence_links: list[dict[str, Any]] = []
    counts = {
        "total": len(changes),
        "approved": 0,
        "edited_approved": 0,
        "rejected": 0,
        "pending": 0,
        "manual_review_required": 0,
    }

    for ch in changes:
        st = str(ch["change_status"])
        if st in counts:
            counts[st] += 1
        applied = (
            str(ch["user_edited_text"])
            if (st == "edited_approved" and ch["user_edited_text"])
            else str(ch["proposed_text"])
        )
        if st in {"approved", "edited_approved"}:
            sec = str(ch["section_name"])
            if sec not in seen_secs:
                seen_secs.add(sec)
                sections_modified.append(sec)

            if str(ch["span_kind"]) == "skill_list":
                orig_toks = _strip_tex_tokens(str(ch["original_text"]))
                new_toks = _strip_tex_tokens(applied)
                orig_low = {t.lower() for t in orig_toks}
                new_low = {t.lower() for t in new_toks}
                for tok in new_toks:
                    if tok.lower() not in orig_low and tok not in skills_added:
                        skills_added.append(tok)
                for tok in orig_toks:
                    if tok.lower() not in new_low and tok not in skills_removed:
                        skills_removed.append(tok)

            bullets_changed.append(
                DiffSummaryChangeItem(
                    change_id=int(ch["id"]),
                    section_name=sec,
                    span_kind=ch["span_kind"],
                    change_status=ch["change_status"],
                    original_text=str(ch["original_text"]),
                    applied_text=applied,
                    jd_requirement_id=ch["jd_requirement_id"],
                    evidence_map_id=ch["evidence_map_id"],
                    evidence_source_type=str(ch["evidence_source_type"]),
                    evidence_source_ref_id=ch["evidence_source_ref_id"],
                    evidence_summary=str(ch["evidence_summary"]),
                    rationale=str(ch["rationale"]),
                )
            )
            evidence_links.append(
                {
                    "change_id": int(ch["id"]),
                    "jd_requirement_id": ch["jd_requirement_id"],
                    "evidence_map_id": ch["evidence_map_id"],
                    "source_type": ch["evidence_source_type"],
                    "source_ref_id": ch["evidence_source_ref_id"],
                    "source_title": ch["map_source_title"] or "",
                    "summary": ch["evidence_summary"],
                }
            )

    b_pages = ver["baseline_page_count"]
    t_pages = ver["tailored_page_count"]
    page_delta = (int(t_pages) - int(b_pages)) if (b_pages is not None and t_pages is not None) else None

    warnings = decode_json_list(ver["qa_warnings_json"])
    qa_status = ver["latest_qa_status"]
    qa_run_id = ver["latest_qa_run_id"]
    now = utc_now_iso()

    parent_label = (
        f"v{parent_ver_num} (id:{ver['parent_version_id']})"
        if ver["parent_version_id"]
        else "Baseline Master Resume"
    )
    md_lines = [
        f"# Tailored Resume v{ver['version_number']} — Human-Readable Change & Traceability Summary",
        "",
        f"- **Job ID:** {ver['job_id']} | **Tailor Run ID:** {ver['tailor_run_id']} | **JD Extraction Run ID:** {ver['jd_extraction_run_id'] or 'N/A'}",
        f"- **Baseline .tex SHA-256:** `{ver['baseline_tex_sha256']}` (Unmodified: Yes)",
        f"- **Parent Version:** {parent_label}",
        f"- **Version Status:** `{ver['version_status']}` | **PDF QA:** `{qa_status or 'not_run'}` (Run ID: {qa_run_id or 'N/A'})",
        f"- **Page Count:** Baseline `{b_pages if b_pages is not None else '?'}` -> Tailored `{t_pages if t_pages is not None else '?'}` (Delta: `{page_delta if page_delta is not None else 'unknown'}`)",
        f"- **Changes:** {counts['approved']} approved, {counts['edited_approved']} edited+approved, {counts['rejected']} rejected, {counts['pending'] + counts['manual_review_required']} unreviewed",
        f"- **Sections Modified:** {', '.join(sections_modified) if sections_modified else 'None (baseline unchanged)'}",
        f"- **Skills Added:** {', '.join(skills_added) if skills_added else 'None'} | **Skills Removed:** {', '.join(skills_removed) if skills_removed else 'None'}",
        "",
        "## Approved Changes & Evidence Traceability",
    ]
    if not bullets_changed:
        md_lines.append("- No applied wording/skill changes recorded in this version.")
    else:
        for idx, item in enumerate(bullets_changed, start=1):
            md_lines.extend(
                [
                    f"### {idx}. [{item.section_name}] (`{item.span_kind}`, `{item.change_status}`)",
                    f"- **Before:** {item.original_text}",
                    f"- **After:** {item.applied_text}",
                    f"- **Evidence:** `{item.evidence_source_type}` — {item.evidence_summary}",
                    f"- **Rationale:** {item.rationale}",
                    "",
                ]
            )

    summary = ResumeVersionDiffSummary(
        version_id=int(ver["id"]),
        version_number=int(ver["version_number"]),
        job_id=int(ver["job_id"]),
        tailor_run_id=int(ver["tailor_run_id"]),
        baseline_tex_doc_id=int(run["baseline_tex_doc_id"]) if (run is not None and run["baseline_tex_doc_id"] is not None) else None,
        baseline_pdf_doc_id=int(run["baseline_pdf_doc_id"]) if (run is not None and run["baseline_pdf_doc_id"] is not None) else None,
        baseline_tex_sha256=str(ver["baseline_tex_sha256"]),
        parent_version_id=ver["parent_version_id"],
        parent_version_number=parent_ver_num,
        jd_extraction_run_id=ver["jd_extraction_run_id"],
        sections_modified=sections_modified,
        bullets_changed=bullets_changed,
        skills_added=skills_added,
        skills_removed=skills_removed,
        proposed_vs_rejected=counts,
        evidence_links=evidence_links,
        baseline_page_count=b_pages,
        tailored_page_count=t_pages,
        page_count_delta=page_delta,
        qa_status=qa_status,
        qa_run_id=qa_run_id,
        warnings=warnings,
        markdown_summary="\n".join(md_lines).strip() + "\n",
        generated_at=now,
    )
    return summary


def write_diff_summary_files(
    vault: WorkspaceVaultManager, ver_folder_rel: str, summary: ResumeVersionDiffSummary
) -> None:
    vault.write_file_bytes(
        ver_folder_rel,
        "diff_summary.json",
        (json.dumps(summary.model_dump(), indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )
    vault.write_file_bytes(
        ver_folder_rel,
        "diff_summary.md",
        summary.markdown_summary.encode("utf-8"),
        allowed_extensions=frozenset({".md"}),
    )


def enforce_hash_integrity_for_job(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, job_id: int
) -> None:
    """Detect tampered or replaced PDF/TEX files on approved/released versions and automatically invalidate approval."""
    if vault is None:
        return
    with db.connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM resume_tailored_versions
            WHERE job_id = ? AND version_status IN ('approved', 'released');
            """,
            (job_id,),
        ).fetchall()

    tampered: list[tuple[sqlite3.Row, str | None, str | None]] = []
    for row in rows:
        live_pdf_sha, live_tex_sha = _live_hashes_for_version(vault, row)
        expected_pdf_sha = row["approved_pdf_sha256"]
        expected_tex_sha = row["tailored_tex_sha256"]
        pdf_mismatch = (not expected_pdf_sha) or (live_pdf_sha != expected_pdf_sha)
        tex_mismatch = bool(expected_tex_sha) and (live_tex_sha != expected_tex_sha)
        if pdf_mismatch or tex_mismatch:
            tampered.append((row, live_pdf_sha, live_tex_sha))

    if not tampered:
        return

    now = utc_now_iso()
    with db.transaction() as conn:
        for row, live_pdf_sha, live_tex_sha in tampered:
            fresh = conn.execute(
                "SELECT * FROM resume_tailored_versions WHERE id = ?;", (row["id"],)
            ).fetchone()
            if fresh is None or fresh["version_status"] not in {"approved", "released"}:
                continue
            prev_status = str(fresh["version_status"])
            reason = (
                "Automatic invalidation: approved compiled PDF or tailored .tex hash no longer matches stored approved SHA-256."
            )
            conn.execute(
                """
                UPDATE resume_tailored_versions
                SET version_status = 'needs_revision',
                    approved_by_user = 0,
                    decision_reason = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (reason, now, fresh["id"]),
            )
            append_approval_event_in_conn(
                conn,
                version_id=int(fresh["id"]),
                job_id=int(fresh["job_id"]),
                event_type="approval_invalidated_hash_mismatch",
                from_status=prev_status,
                to_status="needs_revision",
                actor="system",
                qa_run_id=fresh["latest_qa_run_id"],
                pdf_sha256=live_pdf_sha,
                reason=reason,
                details={
                    "expected_approved_pdf_sha256": fresh["approved_pdf_sha256"],
                    "actual_live_pdf_sha256": live_pdf_sha,
                    "expected_tex_sha256": fresh["tailored_tex_sha256"],
                    "actual_live_tex_sha256": live_tex_sha,
                },
                created_at=now,
            )


def enrich_version_row(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    *,
    vault: WorkspaceVaultManager | None = None,
) -> ResumeTailoredVersionResponse:
    """Hydrate a resume_tailored_versions row with live hash checks, QA status, and diff summary."""
    live_pdf_sha, _ = _live_hashes_for_version(vault, row)
    if live_pdf_sha is None and vault is None:
        live_pdf_sha = row["compiled_pdf_sha256"]

    ver_status: ResumeVersionStatus = row["version_status"] or "draft"
    approved_pdf_sha = row["approved_pdf_sha256"]
    hash_matches = bool(
        approved_pdf_sha
        and live_pdf_sha
        and approved_pdf_sha == live_pdf_sha
        and ver_status in {"approved", "released"}
    )

    qa_run_id = row["latest_qa_run_id"]
    qa_status = row["latest_qa_status"]
    qa_stale = False
    if qa_run_id is not None:
        qa_row = conn.execute(
            "SELECT id, pdf_sha256, overall_status FROM pdf_qa_runs WHERE id = ?;", (qa_run_id,)
        ).fetchone()
        if qa_row is not None:
            qa_status = qa_row["overall_status"]
            if live_pdf_sha and qa_row["pdf_sha256"] != live_pdf_sha:
                qa_stale = True
    else:
        qa_row = conn.execute(
            "SELECT id, pdf_sha256, overall_status FROM pdf_qa_runs WHERE tailored_version_id = ? ORDER BY id DESC LIMIT 1;",
            (row["id"],),
        ).fetchone()
        if qa_row is not None:
            qa_run_id = int(qa_row["id"])
            qa_status = qa_row["overall_status"]
            if live_pdf_sha and qa_row["pdf_sha256"] != live_pdf_sha:
                qa_stale = True

    diff_summary_obj: ResumeVersionDiffSummary | None = None
    if row["diff_summary_json"]:
        try:
            diff_summary_obj = ResumeVersionDiffSummary(**json.loads(row["diff_summary_json"]))
        except Exception:
            diff_summary_obj = None
    if diff_summary_obj is None:
        try:
            diff_summary_obj = build_diff_summary_in_conn(conn, int(row["id"]))
        except Exception:
            diff_summary_obj = None

    return ResumeTailoredVersionResponse(
        id=int(row["id"]),
        job_id=int(row["job_id"]),
        tailor_run_id=int(row["tailor_run_id"]),
        company_id=row["company_id"],
        version_number=int(row["version_number"]),
        version_folder_rel_path=row["version_folder_rel_path"],
        tailored_tex_rel_path=row["tailored_tex_rel_path"],
        tailored_tex_sha256=row["tailored_tex_sha256"],
        baseline_tex_sha256=row["baseline_tex_sha256"],
        baseline_tex_unmodified=bool(row["baseline_tex_unmodified"]),
        preamble_preserved=bool(row["preamble_preserved"]),
        compiled_pdf_rel_path=row["compiled_pdf_rel_path"],
        compiled_pdf_sha256=row["compiled_pdf_sha256"],
        compiler_run_id=row["compiler_run_id"],
        compile_status=row["compile_status"],
        baseline_page_count=row["baseline_page_count"],
        tailored_page_count=row["tailored_page_count"],
        page_overflow_warning=bool(row["page_overflow_warning"]),
        paper_size=row["paper_size"],
        page_dimensions=row["page_dimensions"],
        preview_rel_paths=decode_json_list(row["preview_rel_paths_json"]),
        diff_patch_rel_path=row["diff_patch_rel_path"],
        change_plan_rel_path=row["change_plan_rel_path"],
        evidence_manifest_rel_path=row["evidence_manifest_rel_path"],
        build_metadata_rel_path=row["build_metadata_rel_path"],
        qa_warnings=decode_json_list(row["qa_warnings_json"]),
        approved_by_user=bool(row["approved_by_user"]),
        parent_version_id=row["parent_version_id"],
        jd_extraction_run_id=row["jd_extraction_run_id"],
        latest_qa_run_id=qa_run_id,
        latest_qa_status=qa_status,
        version_status=ver_status,
        approved_pdf_sha256=approved_pdf_sha,
        live_pdf_sha256=live_pdf_sha,
        pdf_hash_matches_approval=hash_matches,
        qa_stale_due_to_hash=qa_stale,
        approved_by=row["approved_by"],
        approved_at=row["approved_at"],
        released_at=row["released_at"],
        linked_application_id=row["linked_application_id"],
        acknowledged_warnings=decode_json_list(row["acknowledged_warnings_json"]),
        decision_reason=row["decision_reason"],
        superseded_by_version_id=row["superseded_by_version_id"],
        diff_summary=diff_summary_obj,
        updated_at=row["updated_at"],
        created_at=row["created_at"],
    )


def record_qa_result_for_version_in_conn(
    conn: sqlite3.Connection,
    version_id: int,
    qa_run_id: int,
    overall_status: str,
    qa_pdf_sha256: str,
    *,
    now: str | None = None,
) -> None:
    """Bind a PDF QA execution result to its tailored resume version and update workflow status cleanly."""
    ts = now or utc_now_iso()
    ver = conn.execute(
        "SELECT * FROM resume_tailored_versions WHERE id = ?;", (version_id,)
    ).fetchone()
    if ver is None:
        return

    unresolved_row = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM resume_tailor_changes
        WHERE tailor_run_id = ? AND change_status IN ('pending', 'manual_review_required');
        """,
        (ver["tailor_run_id"],),
    ).fetchone()
    unresolved_count = int(unresolved_row["cnt"]) if unresolved_row else 0

    prev_status = str(ver["version_status"] or "draft")
    new_status = prev_status
    approved_flag = int(ver["approved_by_user"])
    approved_sha = ver["approved_pdf_sha256"]

    if overall_status in {"failed", "blocked"}:
        if prev_status in {"approved", "released", "qa_passed", "qa_warning", "ready_for_qa", "changes_reviewed", "draft"}:
            new_status = "needs_revision"
        approved_flag = 0
        approved_sha = None
    elif prev_status in {"approved", "released"} and approved_sha and approved_sha != qa_pdf_sha256:
        new_status = "needs_revision"
        approved_flag = 0
    elif overall_status == "passed":
        if unresolved_count == 0 and prev_status in {"draft", "changes_reviewed", "ready_for_qa", "qa_warning", "needs_revision"}:
            new_status = "qa_passed"
    elif overall_status == "passed_with_warnings":
        if unresolved_count == 0 and prev_status in {"draft", "changes_reviewed", "ready_for_qa", "qa_passed", "needs_revision"}:
            new_status = "qa_warning"

    conn.execute(
        """
        UPDATE resume_tailored_versions
        SET latest_qa_run_id = ?,
            latest_qa_status = ?,
            version_status = ?,
            approved_by_user = ?,
            approved_pdf_sha256 = ?,
            updated_at = ?
        WHERE id = ?;
        """,
        (qa_run_id, overall_status, new_status, approved_flag, approved_sha, ts, version_id),
    )

    append_approval_event_in_conn(
        conn,
        version_id=version_id,
        job_id=int(ver["job_id"]),
        event_type="qa_recorded",
        from_status=prev_status,
        to_status=new_status,
        actor="system",
        qa_run_id=qa_run_id,
        pdf_sha256=qa_pdf_sha256,
        details={
            "qa_overall_status": overall_status,
            "unresolved_tailor_changes": unresolved_count,
        },
        created_at=ts,
    )

    summary = build_diff_summary_in_conn(conn, version_id)
    conn.execute(
        "UPDATE resume_tailored_versions SET diff_summary_json = ? WHERE id = ?;",
        (json.dumps(summary.model_dump()), version_id),
    )


def get_version_detail(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, job_id: int, version_id: int
) -> ResumeVersionDetailResponse:
    """Return enriched version, structured diff summary, and immutable approval event history."""
    enforce_hash_integrity_for_job(db, vault, job_id)
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Tailored resume version {version_id} was not found for job {job_id}.")
        diff_summary = build_diff_summary_in_conn(conn, version_id)
        events = conn.execute(
            "SELECT * FROM resume_version_approval_events WHERE version_id = ? ORDER BY id DESC;",
            (version_id,),
        ).fetchall()
        ver_dto = enrich_version_row(conn, row, vault=vault)
        return ResumeVersionDetailResponse(
            version=ver_dto,
            diff_summary=diff_summary,
            events=[_row_to_event(e) for e in events],
        )


def list_version_events(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, job_id: int, version_id: int
) -> list[ResumeVersionApprovalEventResponse]:
    enforce_hash_integrity_for_job(db, vault, job_id)
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Tailored resume version {version_id} was not found for job {job_id}.")
        events = conn.execute(
            "SELECT * FROM resume_version_approval_events WHERE version_id = ? ORDER BY id DESC;",
            (version_id,),
        ).fetchall()
        return [_row_to_event(e) for e in events]


def regenerate_version_diff_summary(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, job_id: int, version_id: int
) -> ResumeVersionDiffSummary:
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Tailored resume version {version_id} was not found for job {job_id}.")
        summary = build_diff_summary_in_conn(conn, version_id)
        conn.execute(
            "UPDATE resume_tailored_versions SET diff_summary_json = ?, updated_at = ? WHERE id = ?;",
            (json.dumps(summary.model_dump()), utc_now_iso(), version_id),
        )
        write_diff_summary_files(vault, str(row["version_folder_rel_path"]), summary)
        return summary


def transition_version_status(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    job_id: int,
    version_id: int,
    payload: ResumeVersionTransitionRequest,
) -> ResumeVersionDetailResponse:
    """Enforce release-gate rules and transition a tailored version with append-only event audit."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")

    enforce_hash_integrity_for_job(db, vault, job_id)
    now = utc_now_iso()

    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_id, job_id),
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Tailored resume version {version_id} was not found for job {job_id}.")
        unresolved_rows = conn.execute(
            """
            SELECT id, span_id, change_status FROM resume_tailor_changes
            WHERE tailor_run_id = ? AND change_status IN ('pending', 'manual_review_required');
            """,
            (row["tailor_run_id"],),
        ).fetchall()
        qa_row = None
        if row["latest_qa_run_id"] is not None:
            qa_row = conn.execute(
                "SELECT * FROM pdf_qa_runs WHERE id = ?;", (row["latest_qa_run_id"],)
            ).fetchone()
        if qa_row is None:
            qa_row = conn.execute(
                "SELECT * FROM pdf_qa_runs WHERE tailored_version_id = ? ORDER BY id DESC LIMIT 1;",
                (version_id,),
            ).fetchone()
        app_row = None
        if payload.application_id is not None:
            app_row = conn.execute(
                "SELECT id, job_id FROM applications WHERE id = ?;", (payload.application_id,)
            ).fetchone()

    prev_status = str(row["version_status"] or "draft")
    live_pdf_sha, live_tex_sha = _live_hashes_for_version(vault, row)
    action = payload.action
    reason = clean_optional_str(payload.reason)
    unresolved_count = len(unresolved_rows)

    if prev_status == "superseded" and action != "supersede":
        raise BadRequestError(
            f"Version v{row['version_number']} is already 'superseded' and cannot transition to '{action}'."
        )

    event_type: str
    new_status: ResumeVersionStatus
    approved_flag = int(row["approved_by_user"])
    approved_pdf_sha = row["approved_pdf_sha256"]
    approved_by = row["approved_by"]
    approved_at = row["approved_at"]
    released_at = row["released_at"]
    linked_app_id = row["linked_application_id"]
    ack_warnings = decode_json_list(row["acknowledged_warnings_json"])

    if action == "mark_changes_reviewed":
        if unresolved_count > 0:
            raise BadRequestError(
                f"Cannot mark changes reviewed: {unresolved_count} change(s) in tailor run #{row['tailor_run_id']} are still pending or require manual review."
            )
        new_status = "changes_reviewed"
        event_type = "changes_reviewed"

    elif action == "mark_ready_for_qa":
        if unresolved_count > 0:
            raise BadRequestError(
                f"Cannot mark ready for QA: {unresolved_count} change(s) remain unreviewed."
            )
        if str(row["compile_status"]) != "succeeded" or not live_pdf_sha:
            raise BadRequestError(
                f"Cannot mark ready for QA: compiled PDF is required (compile_status={row['compile_status']})."
            )
        new_status = "ready_for_qa"
        event_type = "marked_ready_for_qa"

    elif action == "approve":
        if prev_status == "rejected":
            raise BadRequestError("Rejected versions cannot be approved directly; request revision or compile a new version.")
        if unresolved_count > 0:
            raise BadRequestError(
                f"Release gate blocked approval: {unresolved_count} proposed change(s) remain pending or manual_review_required."
            )
        if str(row["compile_status"]) != "succeeded" or not live_pdf_sha:
            raise BadRequestError(
                f"Release gate blocked approval: version has no valid compiled PDF ({row['compile_status']})."
            )
        if row["tailored_tex_sha256"] and live_tex_sha != row["tailored_tex_sha256"]:
            raise BadRequestError(
                "Release gate blocked approval: tailored_resume.tex on disk does not match stored SHA-256."
            )
        if qa_row is None:
            raise BadRequestError(
                "Release gate blocked approval: run PDF QA on this version's compiled PDF before approving."
            )
        if str(qa_row["pdf_sha256"]) != live_pdf_sha:
            raise BadRequestError(
                "Release gate blocked approval: latest PDF QA run checked a different PDF SHA-256 (stale QA). Re-run PDF QA first."
            )
        qa_overall = str(qa_row["overall_status"])
        if qa_overall not in {"passed", "passed_with_warnings"}:
            raise BadRequestError(
                f"Release gate blocked approval: PDF QA status is '{qa_overall}'. Fix blocking QA errors and re-run QA."
            )

        qa_warnings_list = decode_json_list(qa_row["warnings_json"]) + decode_json_list(row["qa_warnings_json"])
        dedup_warnings = list(dict.fromkeys(w for w in qa_warnings_list if w))
        needs_ack = (qa_overall == "passed_with_warnings") or bool(row["page_overflow_warning"]) or bool(dedup_warnings)
        if needs_ack and not payload.acknowledge_warnings:
            raise BadRequestError(
                "Release gate blocked approval: QA/overflow warnings exist. Explicitly check acknowledge_warnings=true to approve."
            )

        new_status = "approved"
        event_type = "approved"
        approved_flag = 1
        approved_pdf_sha = live_pdf_sha
        approved_by = payload.actor
        approved_at = now
        ack_warnings = list(dict.fromkeys([*payload.acknowledged_warnings, *dedup_warnings])) if needs_ack else []

    elif action == "release":
        if prev_status != "approved":
            raise BadRequestError(
                f"Release gate blocked release: version must be in 'approved' state before release (current='{prev_status}')."
            )
        if not approved_pdf_sha or not live_pdf_sha or live_pdf_sha != approved_pdf_sha:
            # Force immediate invalidation state transition in DB before failing cleanly!
            with db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE resume_tailored_versions
                    SET version_status = 'needs_revision', approved_by_user = 0, decision_reason = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    ("Automatic invalidation during release: PDF hash mismatch.", now, version_id),
                )
                append_approval_event_in_conn(
                    conn,
                    version_id=version_id,
                    job_id=job_id,
                    event_type="approval_invalidated_hash_mismatch",
                    from_status=prev_status,
                    to_status="needs_revision",
                    actor="system",
                    pdf_sha256=live_pdf_sha,
                    reason="PDF hash changed after approval.",
                    created_at=now,
                )
            raise BadRequestError(
                "Release gate blocked release: compiled PDF SHA-256 does not match the approved PDF hash; approval invalidated."
            )
        if qa_row is None or str(qa_row["pdf_sha256"]) != live_pdf_sha or str(qa_row["overall_status"]) not in {"passed", "passed_with_warnings"}:
            raise BadRequestError(
                "Release gate blocked release: valid non-stale PDF QA pass/warning is required for exact compiled PDF hash."
            )
        if payload.application_id is not None:
            if app_row is None or int(app_row["job_id"]) != job_id:
                raise BadRequestError(
                    f"Application {payload.application_id} does not exist for job {job_id}."
                )
            linked_app_id = int(payload.application_id)

        new_status = "released"
        event_type = "released"
        approved_flag = 1
        released_at = now

    elif action == "reject":
        if not reason or len(reason) < 3:
            raise BadRequestError("A brief reason (>= 3 characters) is required when rejecting a resume version.")
        new_status = "rejected"
        event_type = "rejected"
        approved_flag = 0
        approved_pdf_sha = None

    elif action == "request_revision":
        if not reason or len(reason) < 3:
            raise BadRequestError("A brief revision note (>= 3 characters) is required.")
        new_status = "needs_revision"
        event_type = "needs_revision"
        approved_flag = 0
        approved_pdf_sha = None

    elif action == "supersede":
        new_status = "superseded"
        event_type = "superseded"
        approved_flag = 0

    else:  # pragma: no cover - guarded by Pydantic Literal
        raise BadRequestError(f"Unsupported transition action '{action}'.")

    with db.transaction() as conn:
        if action == "approve" and payload.supersede_prior_approved:
            prior_rows = conn.execute(
                """
                SELECT id, version_status, compiled_pdf_sha256
                FROM resume_tailored_versions
                WHERE job_id = ? AND id != ? AND version_status IN ('approved', 'released');
                """,
                (job_id, version_id),
            ).fetchall()
            for pr in prior_rows:
                conn.execute(
                    """
                    UPDATE resume_tailored_versions
                    SET version_status = 'superseded',
                        approved_by_user = 0,
                        superseded_by_version_id = ?,
                        decision_reason = ?,
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (
                        version_id,
                        f"Superseded by newly approved Version v{row['version_number']} (id:{version_id}).",
                        now,
                        pr["id"],
                    ),
                )
                append_approval_event_in_conn(
                    conn,
                    version_id=int(pr["id"]),
                    job_id=job_id,
                    event_type="superseded",
                    from_status=str(pr["version_status"]),
                    to_status="superseded",
                    actor=payload.actor,
                    pdf_sha256=pr["compiled_pdf_sha256"],
                    reason=f"Superseded by Version v{row['version_number']} (id:{version_id}).",
                    created_at=now,
                )

        conn.execute(
            """
            UPDATE resume_tailored_versions
            SET version_status = ?,
                approved_by_user = ?,
                approved_pdf_sha256 = ?,
                approved_by = ?,
                approved_at = ?,
                released_at = ?,
                linked_application_id = ?,
                acknowledged_warnings_json = ?,
                decision_reason = ?,
                superseded_by_version_id = CASE WHEN ? IS NOT NULL THEN ? ELSE superseded_by_version_id END,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                new_status,
                approved_flag,
                approved_pdf_sha,
                approved_by,
                approved_at,
                released_at,
                linked_app_id,
                json.dumps(ack_warnings),
                reason,
                payload.superseded_by_version_id,
                payload.superseded_by_version_id,
                now,
                version_id,
            ),
        )

        if action == "release" and linked_app_id is not None:
            ver_ref = f"v{row['version_number']} (id:{version_id}, sha256:{str(approved_pdf_sha)[:12]})"
            conn.execute(
                "UPDATE applications SET resume_version_ref = ?, updated_at = ? WHERE id = ?;",
                (ver_ref, now, linked_app_id),
            )

        append_approval_event_in_conn(
            conn,
            version_id=version_id,
            job_id=job_id,
            event_type=event_type,
            from_status=prev_status,
            to_status=new_status,
            actor=payload.actor,
            qa_run_id=int(qa_row["id"]) if qa_row is not None else None,
            pdf_sha256=live_pdf_sha,
            acknowledged_warnings=ack_warnings if action == "approve" else [],
            reason=reason,
            details={
                "action": action,
                "linked_application_id": linked_app_id,
                "approved_pdf_sha256": approved_pdf_sha,
            },
            created_at=now,
        )

        conn.execute(
            """
            INSERT INTO resume_tailor_audit_logs (
                job_id, tailor_run_id, version_id, action, actor, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (
                job_id,
                row["tailor_run_id"],
                version_id,
                f"version_{action}",
                payload.actor,
                json.dumps({"from": prev_status, "to": new_status, "pdf_sha256": live_pdf_sha}),
                now,
            ),
        )

        updated_summary = build_diff_summary_in_conn(conn, version_id)
        conn.execute(
            "UPDATE resume_tailored_versions SET diff_summary_json = ? WHERE id = ?;",
            (json.dumps(updated_summary.model_dump()), version_id),
        )

    write_diff_summary_files(vault, str(row["version_folder_rel_path"]), updated_summary)
    if action == "release":
        release_manifest = {
            "version_id": version_id,
            "version_number": int(row["version_number"]),
            "job_id": job_id,
            "approved_pdf_sha256": approved_pdf_sha,
            "baseline_tex_sha256": row["baseline_tex_sha256"],
            "qa_run_id": int(qa_row["id"]) if qa_row is not None else None,
            "qa_status": str(qa_row["overall_status"]) if qa_row is not None else None,
            "approved_by": approved_by,
            "approved_at": approved_at,
            "released_at": released_at,
            "linked_application_id": linked_app_id,
        }
        vault.write_file_bytes(
            str(row["version_folder_rel_path"]),
            "release_manifest.json",
            (json.dumps(release_manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            allowed_extensions=frozenset({".json"}),
        )

    return get_version_detail(db, vault, job_id, version_id)


def compare_tailored_versions(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    job_id: int,
    version_a_id: int,
    version_b_id: int,
) -> ResumeVersionComparisonResponse:
    """Compare two immutable versions of a job's tailored resume side-by-side without modifying either."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required.")
    if version_a_id == version_b_id:
        raise BadRequestError("Select two distinct versions to compare.")

    enforce_hash_integrity_for_job(db, vault, job_id)
    with db.connection() as conn:
        row_a = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_a_id, job_id),
        ).fetchone()
        row_b = conn.execute(
            "SELECT * FROM resume_tailored_versions WHERE id = ? AND job_id = ?;",
            (version_b_id, job_id),
        ).fetchone()
        if row_a is None or row_b is None:
            raise NotFoundError("One or both resume versions were not found for this job.")

        summary_a = build_diff_summary_in_conn(conn, version_a_id)
        summary_b = build_diff_summary_in_conn(conn, version_b_id)

        run_a = conn.execute(
            "SELECT preamble_sha256 FROM resume_tailor_runs WHERE id = ?;", (row_a["tailor_run_id"],)
        ).fetchone()
        run_b = conn.execute(
            "SELECT preamble_sha256 FROM resume_tailor_runs WHERE id = ?;", (row_b["tailor_run_id"],)
        ).fetchone()

    tex_a_p = vault.resolve_safe_path(str(row_a["tailored_tex_rel_path"]))
    tex_b_p = vault.resolve_safe_path(str(row_b["tailored_tex_rel_path"]))
    tex_a = tex_a_p.read_text(encoding="utf-8", errors="replace") if tex_a_p.is_file() else ""
    tex_b = tex_b_p.read_text(encoding="utf-8", errors="replace") if tex_b_p.is_file() else ""

    diff_text = "".join(
        difflib.unified_diff(
            tex_a.splitlines(keepends=True),
            tex_b.splitlines(keepends=True),
            fromfile=f"v{row_a['version_number']}/tailored_resume.tex",
            tofile=f"v{row_b['version_number']}/tailored_resume.tex",
            n=3,
        )
    )

    skills_a = set(summary_a.skills_added)
    skills_b = set(summary_b.skills_added)
    only_a = sorted(skills_a - skills_b)
    only_b = sorted(skills_b - skills_a)

    pa = row_a["tailored_page_count"]
    pb = row_b["tailored_page_count"]
    pdelta = (int(pb) - int(pa)) if (pa is not None and pb is not None) else None
    preamble_same = bool(
        run_a and run_b and run_a["preamble_sha256"] == run_b["preamble_sha256"]
    )

    changes_summary = (
        f"Comparing v{row_a['version_number']} ({row_a['version_status']}, QA: {row_a['latest_qa_status'] or 'not_run'}) "
        f"-> v{row_b['version_number']} ({row_b['version_status']}, QA: {row_b['latest_qa_status'] or 'not_run'}). "
        f"Applied changes: {len(summary_a.bullets_changed)} -> {len(summary_b.bullets_changed)}; "
        f"Page delta: {pdelta if pdelta is not None else 'N/A'}."
    )

    return ResumeVersionComparisonResponse(
        job_id=job_id,
        version_a_id=int(row_a["id"]),
        version_a_number=int(row_a["version_number"]),
        version_b_id=int(row_b["id"]),
        version_b_number=int(row_b["version_number"]),
        preamble_identical=preamble_same,
        page_count_a=pa,
        page_count_b=pb,
        page_count_delta=pdelta,
        qa_status_a=row_a["latest_qa_status"],
        qa_status_b=row_b["latest_qa_status"],
        version_status_a=row_a["version_status"] or "draft",
        version_status_b=row_b["version_status"] or "draft",
        skills_only_in_a=only_a,
        skills_only_in_b=only_b,
        unified_tex_diff=diff_text,
        diff_summary_a=summary_a,
        diff_summary_b=summary_b,
        changes_summary=changes_summary,
    )
