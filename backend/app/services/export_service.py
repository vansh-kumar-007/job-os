"""P12.03 Portable CSV Bundle & JSON Data Export Service with Strict PII & CSV Injection Protection."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
from typing import Any
import zipfile

from app import __version__
from app.core.exceptions import BadRequestError
from app.core.helpers import decode_json_list, utc_now_iso, validate_iso_date
from app.db import DatabaseManager
from app.schemas.system_hardening import (
    EXPORT_ENTITY_CHOICES,
    ExportPreviewOrResultResponse,
    ExportRequest,
)
from app.services.vault import WorkspaceVaultManager, sanitize_filename

_RISKY_CSV_PREFIX_RE = re.compile(r"^[\s\x00-\x1f]*[=+\-@\t\r]")

_EXCLUDED_EXPORT_SENSITIVE_CATEGORIES: list[str] = [
    "Resume PDF and LaTeX (.tex) binary/template contents",
    "Certification document binaries & proof screenshot files",
    "API keys (GEMINI_API_KEY, GITHUB_TOKEN, feed keys) and secrets",
    "Browser profiles, cookies, auth headers, and one-time approval tokens",
    "Unrelated local environment paths outside Vault relative references",
]


def sanitize_csv_cell(value: Any) -> str:
    """Safely format scalar cell value and neutralize Excel/LibreOffice CSV formula injection."""
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        text = json.dumps(value, ensure_ascii=False)
    else:
        text = str(value)
    if text and _RISKY_CSV_PREFIX_RE.match(text):
        return f"'{text}"
    return text


def _filter_date_clause(col: str, date_from: str | None, date_to: str | None) -> tuple[str, list[str]]:
    clauses: list[str] = []
    params: list[str] = []
    if date_from:
        clauses.append(f"substr({col}, 1, 10) >= ?")
        params.append(date_from)
    if date_to:
        clauses.append(f"substr({col}, 1, 10) <= ?")
        params.append(date_to)
    if not clauses:
        return "", []
    return "WHERE " + " AND ".join(clauses), params


def _extract_entity_tables(
    conn: sqlite3.Connection,
    entities: list[str],
    date_from: str | None,
    date_to: str | None,
    include_private_notes: bool,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    tables: dict[str, list[dict[str, Any]]] = {}
    counts: dict[str, int] = {}

    def _rows_dicts(sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def _mask_note(val: Any) -> Any:
        return val if include_private_notes else None

    selected = set(entities)
    if "profile_and_education" in selected:
        prof = _rows_dicts(
            "SELECT id, is_initialized, current_city, relocation_preference, availability, graduation_year, degree, branch, university, cgpa, cgpa_scale, active_backlogs, work_authorization, created_at, updated_at FROM candidate_profile;"
        )
        if include_private_notes:
            full_prof = _rows_dicts("SELECT full_name, email, phone, linkedin_url, github_url, portfolio_url, career_summary FROM candidate_profile;")
            for idx, fp in enumerate(full_prof):
                if idx < len(prof):
                    prof[idx].update(fp)
        edu = _rows_dicts("SELECT id, profile_id, institution, degree, branch, start_year, end_year, status, score_type, score_value, score_scale, notes, created_at, updated_at FROM education_records;")
        for e in edu:
            e["notes"] = _mask_note(e.get("notes"))
        tables["candidate_profile"] = prof
        tables["education_records"] = edu
        counts["profile_and_education"] = len(prof) + len(edu)

    if "skills_and_evidence" in selected:
        skills = _rows_dicts("SELECT id, canonical_name, display_name, category, proficiency_level, experience_months, last_practiced_at, is_core_target_skill, notes, created_at, updated_at FROM skills ORDER BY id;")
        for s in skills:
            s["notes"] = _mask_note(s.get("notes"))
        ev = _rows_dicts("SELECT id, skill_id, evidence_type, title, reference_url_or_path, verification_status, evidence_date, verified_at, created_at FROM skill_evidence ORDER BY id;")
        tables["skills"] = skills
        tables["skill_evidence"] = ev
        counts["skills_and_evidence"] = len(skills) + len(ev)

    if "companies_and_jobs" in selected:
        comps = _rows_dicts("SELECT id, name, normalized_name, website_url, industry, hq_location, workspace_rel_path, notes, created_at, updated_at FROM companies ORDER BY id;")
        for c in comps:
            c["notes"] = _mask_note(c.get("notes"))
        w, p = _filter_date_clause("created_at", date_from, date_to)
        jobs = _rows_dicts(
            f"SELECT id, company_id, title, company_name, canonical_url, location, work_mode, employment_type, yoe_min, yoe_max, import_method, posted_at, deadline_at, is_active, created_at, updated_at FROM jobs {w} ORDER BY id;",
            tuple(p),
        )
        tables["companies"] = comps
        tables["jobs"] = jobs
        counts["companies_and_jobs"] = len(comps) + len(jobs)

    if "applications_and_history" in selected:
        w, p = _filter_date_clause("created_at", date_from, date_to)
        apps = _rows_dicts(
            f"SELECT id, job_id, company_id, attempt_number, job_title_snapshot, company_name_snapshot, application_date, applied_at, application_url, current_status, outcome_disposition, resume_version_ref, cover_letter_ref, application_source, last_activity_at, next_action, notes, created_at, updated_at FROM applications {w} ORDER BY id;",
            tuple(p),
        )
        for a in apps:
            a["notes"] = _mask_note(a.get("notes"))
        aids = {a["id"] for a in apps}
        evs = [
            ev
            for ev in _rows_dicts("SELECT id, application_id, previous_state, new_state, event_type, occurred_at, actor, notes FROM application_events ORDER BY id;")
            if (not date_from and not date_to) or ev["application_id"] in aids
        ]
        for ev in evs:
            ev["notes"] = _mask_note(ev.get("notes"))
        tables["applications"] = apps
        tables["application_events"] = evs
        counts["applications_and_history"] = len(apps) + len(evs)

    if "follow_ups" in selected:
        w, p = _filter_date_clause("due_date", date_from, date_to)
        fus = _rows_dicts(
            f"SELECT id, application_id, company_id, contact_id, title, due_date, due_time, reminder_type, priority, base_status, snoozed_until, stale_flag, completed_at, created_at FROM follow_ups {w} ORDER BY id;",
            tuple(p),
        )
        tables["follow_ups"] = fus
        counts["follow_ups"] = len(fus)

    if "contacts_and_interactions" in selected:
        contacts = _rows_dicts("SELECT id, full_name, current_title, organization_name, primary_company_id, category, email, linkedin_url, phone, preferred_channel, relationship_status, do_not_contact, last_interaction_at, next_follow_up_date, private_notes, created_at FROM contacts WHERE merged_into_contact_id IS NULL ORDER BY id;")
        for ct in contacts:
            if not include_private_notes:
                ct["email"] = None
                ct["phone"] = None
                ct["private_notes"] = None
        w, p = _filter_date_clause("interaction_at", date_from, date_to)
        ints = _rows_dicts(
            f"SELECT id, contact_id, company_id, job_id, application_id, interaction_at, channel, direction, interaction_type, summary, private_notes, outcome, created_at FROM contact_interactions {w} ORDER BY id;",
            tuple(p),
        )
        for it in ints:
            it["private_notes"] = _mask_note(it.get("private_notes"))
        tables["contacts"] = contacts
        tables["contact_interactions"] = ints
        counts["contacts_and_interactions"] = len(contacts) + len(ints)

    if "resume_metadata" in selected:
        rdocs = _rows_dicts("SELECT id, version_number, version_label, file_kind, original_filename, stored_rel_path, sha256_checksum, extraction_status, page_count, uploaded_at FROM resume_documents ORDER BY id;")
        rvers = _rows_dicts("SELECT id, job_id, company_id, version_number, version_status, compile_status, compiled_pdf_sha256, latest_qa_status, approved_at, released_at, linked_application_id, created_at FROM resume_tailored_versions ORDER BY id;")
        tables["resume_documents_meta"] = rdocs
        tables["resume_tailored_versions_meta"] = rvers
        counts["resume_metadata"] = len(rdocs) + len(rvers)

    if "learning_and_assessments" in selected:
        tracks = _rows_dicts("SELECT id, canonical_key, skill_id, title, target_level, status, estimated_hours, started_at, completed_at, created_at FROM learning_tracks ORDER BY id;")
        attempts = _rows_dicts("SELECT id, assessment_id, track_id, skill_id, canonical_key, target_level, status, objective_score_pct, passed_threshold, recommended_level, started_at, completed_at FROM skill_assessment_attempts ORDER BY id;")
        tables["learning_tracks"] = tracks
        tables["skill_assessment_attempts"] = attempts
        counts["learning_and_assessments"] = len(tracks) + len(attempts)

    if "mock_interviews" in selected:
        ms = _rows_dicts("SELECT id, mode, difficulty, status, job_id, requested_question_count, actual_question_count, style, started_at, completed_at FROM mock_interview_sessions ORDER BY id;")
        wtopics = _rows_dicts("SELECT id, topic_key, category, display_topic, user_status, linked_track_id, updated_at FROM interview_weak_topic_status ORDER BY id;")
        tables["mock_interview_sessions"] = ms
        tables["interview_weak_topic_status"] = wtopics
        counts["mock_interviews"] = len(ms) + len(wtopics)

    if "project_deep_dives" in selected:
        dds = _rows_dicts("SELECT id, repository_id, job_id, version_number, status, generation_mode, approved_at, created_at FROM project_deep_dives ORDER BY id;")
        tables["project_deep_dives"] = dds
        counts["project_deep_dives"] = len(dds)

    if "outreach_drafts" in selected:
        ods = _rows_dicts("SELECT id, contact_id, company_id, job_id, application_id, purpose, channel, status, confirmed_sent_at, confirmed_interaction_id, created_at FROM outreach_drafts ORDER BY id;")
        tables["outreach_drafts"] = ods
        counts["outreach_drafts"] = len(ods)

    if "submission_verifications" in selected:
        svs = _rows_dicts("SELECT id, application_id, job_id, platform, confirmation_url_redacted, verification_state, user_confirmed_submitted, submission_observed_flag, employer_confirmation_detected, user_manually_verified, confirmation_id, confirmation_id_status, created_at, updated_at FROM submission_verifications ORDER BY id;")
        tables["submission_verifications"] = svs
        counts["submission_verifications"] = len(svs)

    return tables, counts


def run_data_export(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: ExportRequest,
) -> ExportPreviewOrResultResponse:
    valid_entities = [e for e in payload.entities if e in EXPORT_ENTITY_CHOICES]
    if not valid_entities:
        raise BadRequestError("Select at least one valid export entity.")

    date_from = validate_iso_date(payload.date_from, "date_from") if payload.date_from else None
    date_to = validate_iso_date(payload.date_to, "date_to") if payload.date_to else None
    if date_from and date_to and date_from > date_to:
        raise BadRequestError("date_from cannot be later than date_to.")

    if not payload.preview_only and payload.include_private_notes and not payload.confirm_pii_export:
        raise BadRequestError(
            "Explicit confirm_pii_export=true is required to include personal notes and contact PII in exported files."
        )
    if not payload.preview_only and not payload.confirm_pii_export:
        raise BadRequestError(
            "Explicit export confirmation (confirm_pii_export=true) is required after reviewing the PII warning."
        )

    pii_warning = (
        "Data exports contain candidate career history and (when selected) contact info/personal notes. "
        "Private resume binaries, .tex templates, API tokens, and cookies are NEVER exported."
    )
    non_rec_notice = (
        "DATA EXPORT ONLY — CSV/JSON exports are human-portable inspection files and CANNOT restore a complete JOB OS vault. "
        "Use Backups & Restore Drills for full system recovery."
    )

    with db.connection() as conn:
        tables, counts = _extract_entity_tables(
            conn,
            valid_entities,
            date_from,
            date_to,
            payload.include_private_notes,
        )

    warnings: list[str] = []
    if not payload.include_private_notes:
        warnings.append("Private notes and contact email/phone PII fields excluded cleanly by default.")

    if payload.preview_only:
        return ExportPreviewOrResultResponse(
            id=None,
            preview_only=True,
            export_format=payload.export_format,
            selected_entities=valid_entities,
            date_from=date_from,
            date_to=date_to,
            include_private_notes=payload.include_private_notes,
            pii_confirmed=payload.confirm_pii_export,
            pii_warning=pii_warning,
            non_recoverable_notice=non_rec_notice,
            excluded_sensitive_categories=_EXCLUDED_EXPORT_SENSITIVE_CATEGORIES,
            record_counts=counts,
            warnings=warnings,
        )

    now_iso = utc_now_iso()
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    prefix = re.sub(r"[^A-Za-z0-9_-]+", "_", (payload.output_filename_prefix or "jobos_export")).strip("_") or "jobos_export"
    ext = ".zip" if payload.export_format == "csv_bundle" else ".json"
    safe_name = sanitize_filename(f"{prefix}_{ts_slug}{ext}", allowed_extensions=frozenset({".zip", ".json"}))
    rel_out = f"Applications/Exports/{safe_name}"
    out_path = vault.resolve_safe_path(rel_out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if payload.export_format == "csv_bundle":
        buf = io.BytesIO()
        table_hashes: dict[str, str] = {}
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for tname, rows in tables.items():
                sio = io.StringIO()
                if rows:
                    headers = list(rows[0].keys())
                    writer = csv.writer(sio, lineterminator="\n")
                    writer.writerow(headers)
                    for row in rows:
                        writer.writerow([sanitize_csv_cell(row.get(h)) for h in headers])
                else:
                    sio.write("empty_table\n")
                csv_bytes = sio.getvalue().encode("utf-8")
                table_hashes[f"{tname}.csv"] = hashlib.sha256(csv_bytes).hexdigest()
                zf.writestr(f"{tname}.csv", csv_bytes)
            manifest_bytes = json.dumps(
                {
                    "schema_version": "1.0",
                    "app_version": __version__,
                    "exported_at": now_iso,
                    "export_kind": "non_recoverable_csv_bundle",
                    "include_private_notes": payload.include_private_notes,
                    "table_hashes": table_hashes,
                },
                indent=2,
            ).encode("utf-8")
            zf.writestr("export_manifest.json", manifest_bytes)
        out_bytes = buf.getvalue()
        out_path.write_bytes(out_bytes)
        bundle_sha = hashlib.sha256(out_bytes).hexdigest()
    else:
        entity_hashes = {
            k: hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode("utf-8")).hexdigest()
            for k, v in tables.items()
        }
        doc = {
            "schema_version": "1.0",
            "app_version": __version__,
            "exported_at": now_iso,
            "export_kind": "non_recoverable_json_export",
            "non_recoverable_notice": non_rec_notice,
            "filters": {
                "entities": valid_entities,
                "date_from": date_from,
                "date_to": date_to,
                "include_private_notes": payload.include_private_notes,
            },
            "excluded_sensitive_categories": _EXCLUDED_EXPORT_SENSITIVE_CATEGORIES,
            "data": tables,
            "integrity_manifest": {
                "record_counts": counts,
                "entity_sha256": entity_hashes,
            },
        }
        out_bytes = json.dumps(doc, indent=2, ensure_ascii=False, default=str).encode("utf-8")
        out_path.write_bytes(out_bytes)
        bundle_sha = hashlib.sha256(out_bytes).hexdigest()

    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO export_history (
                export_format, selected_entities_json, date_from, date_to,
                include_private_notes, pii_confirmed, output_rel_path,
                bundle_sha256, record_counts_json, warnings_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.export_format,
                json.dumps(valid_entities),
                date_from,
                date_to,
                int(payload.include_private_notes),
                int(payload.confirm_pii_export),
                rel_out,
                bundle_sha,
                json.dumps(counts),
                json.dumps(warnings),
                now_iso,
            ),
        )
        eid = int(conn.execute("SELECT last_insert_rowid();").fetchone()[0])

    return ExportPreviewOrResultResponse(
        id=eid,
        preview_only=False,
        export_format=payload.export_format,
        selected_entities=valid_entities,
        date_from=date_from,
        date_to=date_to,
        include_private_notes=payload.include_private_notes,
        pii_confirmed=payload.confirm_pii_export,
        pii_warning=pii_warning,
        non_recoverable_notice=non_rec_notice,
        excluded_sensitive_categories=_EXCLUDED_EXPORT_SENSITIVE_CATEGORIES,
        record_counts=counts,
        output_rel_path=rel_out,
        bundle_sha256=bundle_sha,
        warnings=warnings,
        created_at=now_iso,
    )


def list_exports(db: DatabaseManager) -> list[ExportPreviewOrResultResponse]:
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM export_history ORDER BY id DESC LIMIT 30;").fetchall()
    out: list[ExportPreviewOrResultResponse] = []
    for r in rows:
        try:
            rc = json.loads(r["record_counts_json"] or "{}")
        except json.JSONDecodeError:
            rc = {}
        out.append(
            ExportPreviewOrResultResponse(
                id=int(r["id"]),
                preview_only=False,
                export_format=r["export_format"],  # type: ignore[arg-type]
                selected_entities=decode_json_list(r["selected_entities_json"]),
                date_from=r["date_from"],
                date_to=r["date_to"],
                include_private_notes=bool(r["include_private_notes"]),
                pii_confirmed=bool(r["pii_confirmed"]),
                pii_warning="Data export record.",
                non_recoverable_notice="Non-recoverable inspection export.",
                excluded_sensitive_categories=_EXCLUDED_EXPORT_SENSITIVE_CATEGORIES,
                record_counts=rc if isinstance(rc, dict) else {},
                output_rel_path=str(r["output_rel_path"]),
                bundle_sha256=str(r["bundle_sha256"]),
                warnings=decode_json_list(r["warnings_json"]),
                created_at=str(r["created_at"]),
            )
        )
    return out
