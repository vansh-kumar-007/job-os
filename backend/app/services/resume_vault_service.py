"""Original Resume Vault manager: immutable storage, extraction, pairing & fact promotion."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.helpers import decode_json_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.resumes import (
    ResumeAssociateRequest,
    ResumeDocumentResponse,
    ResumeExtractedFactResponse,
    ResumeFactReviewRequest,
    ResumePairDetailResponse,
    ResumePairResponse,
    ResumeUploadRequest,
)
from app.services.resume_parser import (
    compare_pdf_and_tex,
    extract_candidate_facts,
    inspect_pdf_bytes,
    inspect_tex_bytes,
    render_pdf_previews,
)
from app.services.vault import WorkspaceVaultManager, sanitize_filename

MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_TEX_BYTES = 2 * 1024 * 1024


def _decode_b64_bytes(raw_b64: str) -> bytes:
    cleaned = raw_b64.split(",", 1)[-1].strip()
    try:
        return base64.b64decode(cleaned, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise BadRequestError("Invalid base64 upload payload.") from exc


def _row_to_doc(
    row: sqlite3.Row, vault: WorkspaceVaultManager | None = None
) -> ResumeDocumentResponse:
    preview_paths = decode_json_list(row["preview_rel_paths_json"])
    doc_id = int(row["id"])
    preview_urls = [
        f"/api/v1/resumes/documents/{doc_id}/preview/{idx + 1}"
        for idx in range(len(preview_paths))
    ]
    text_preview = ""
    if vault is not None and row["extracted_text_rel_path"]:
        try:
            text_preview = vault.read_text_file(row["extracted_text_rel_path"])[:3000]
        except Exception:  # noqa: BLE001
            text_preview = ""
    return ResumeDocumentResponse(
        id=doc_id,
        version_number=row["version_number"],
        version_label=row["version_label"],
        file_kind=row["file_kind"],
        original_filename=row["original_filename"],
        stored_rel_path=row["stored_rel_path"],
        mime_type=row["mime_type"],
        file_size_bytes=row["file_size_bytes"],
        sha256_checksum=row["sha256_checksum"],
        extraction_status=row["extraction_status"],
        extraction_error=row["extraction_error"],
        extracted_text_rel_path=row["extracted_text_rel_path"],
        extracted_meta_rel_path=row["extracted_meta_rel_path"],
        preview_rel_paths=preview_paths,
        preview_urls=preview_urls,
        download_url=f"/api/v1/resumes/documents/{doc_id}/download",
        page_count=row["page_count"],
        is_scanned_suspect=bool(row["is_scanned_suspect"]),
        parsed_metadata=json.loads(row["parsed_metadata_json"] or "{}"),
        security_warnings=decode_json_list(row["security_warnings_json"]),
        extracted_text_preview=text_preview,
        uploaded_at=row["uploaded_at"],
        created_at=row["created_at"],
    )


def _row_to_fact(row: sqlite3.Row) -> ResumeExtractedFactResponse:
    return ResumeExtractedFactResponse(
        id=row["id"],
        pair_id=row["pair_id"],
        document_id=row["document_id"],
        fact_type=row["fact_type"],
        source_kind=row["source_kind"],
        page_number=row["page_number"],
        section_name=row["section_name"],
        label=row["label"],
        fact_payload=json.loads(row["fact_payload_json"] or "{}"),
        source_excerpt=row["source_excerpt"],
        confidence=row["confidence"],
        review_status=row["review_status"],
        promoted_entity_type=row["promoted_entity_type"],
        promoted_entity_id=row["promoted_entity_id"],
        reviewer_notes=row["reviewer_notes"],
        reviewed_at=row["reviewed_at"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _pair_facts_summary(conn: sqlite3.Connection, pair_id: int) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT review_status, COUNT(*) AS cnt
        FROM resume_extracted_facts
        WHERE pair_id = ?
        GROUP BY review_status;
        """,
        (pair_id,),
    ).fetchall()
    summary = {"pending_review": 0, "approved": 0, "edited_approved": 0, "rejected": 0, "total": 0}
    for r in rows:
        cnt = int(r["cnt"])
        summary[str(r["review_status"])] = cnt
        summary["total"] += cnt
    return summary


def _row_to_pair(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    vault: WorkspaceVaultManager | None = None,
) -> ResumePairResponse:
    pdf_doc = None
    tex_doc = None
    if row["pdf_doc_id"] is not None:
        pr = conn.execute(
            "SELECT * FROM resume_documents WHERE id = ?;", (row["pdf_doc_id"],)
        ).fetchone()
        if pr is not None:
            pdf_doc = _row_to_doc(pr, vault)
    if row["tex_doc_id"] is not None:
        tr = conn.execute(
            "SELECT * FROM resume_documents WHERE id = ?;", (row["tex_doc_id"],)
        ).fetchone()
        if tr is not None:
            tex_doc = _row_to_doc(tr, vault)
    return ResumePairResponse(
        id=row["id"],
        version_number=row["version_number"],
        version_label=row["version_label"],
        title=row["title"],
        is_active=bool(row["is_active"]),
        consistency_status=row["consistency_status"],
        consistency_report=json.loads(row["consistency_report_json"] or "{}"),
        notes=row["notes"],
        pdf_document=pdf_doc,
        tex_document=tex_doc,
        facts_summary=_pair_facts_summary(conn, int(row["id"])),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _mirror_latest_master_files(
    vault: WorkspaceVaultManager,
    *,
    pdf_bytes: bytes | None = None,
    tex_bytes: bytes | None = None,
    metadata: dict[str, Any] | None = None,
    extracted_text: str | None = None,
    extracted_meta: dict[str, Any] | None = None,
    rendered_preview_paths: list[Path] | None = None,
) -> None:
    """Refresh canonical top-level Master_Resume pointers without touching older version archives."""
    base_rel = Path("Career_Vault") / "Master_Resume"
    if pdf_bytes is not None:
        vault.write_file_bytes(
            base_rel / "Original",
            "Original_Resume.pdf",
            pdf_bytes,
            allowed_extensions=frozenset({".pdf"}),
        )
    if tex_bytes is not None:
        vault.write_file_bytes(
            base_rel / "Original",
            "Original_Resume.tex",
            tex_bytes,
            allowed_extensions=frozenset({".tex"}),
        )
    if metadata is not None:
        vault.write_file_bytes(
            base_rel / "Original",
            "metadata.json",
            (json.dumps(metadata, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            allowed_extensions=frozenset({".json"}),
        )
    if extracted_text is not None:
        vault.write_file_bytes(
            base_rel / "Extracted",
            "resume_text.txt",
            extracted_text.encode("utf-8"),
            allowed_extensions=frozenset({".txt"}),
        )
    if extracted_meta is not None:
        vault.write_file_bytes(
            base_rel / "Extracted",
            "extracted_metadata.json",
            (json.dumps(extracted_meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            allowed_extensions=frozenset({".json"}),
        )
    if rendered_preview_paths:
        preview_root = vault.ensure_dir(base_rel / "Preview")
        for old in preview_root.glob("page_*.png"):
            old.unlink(missing_ok=True)
        for p in rendered_preview_paths:
            vault.write_file_bytes(
                base_rel / "Preview",
                p.name,
                p.read_bytes(),
                allowed_extensions=frozenset({".png"}),
            )


def _refresh_pair_consistency_in_conn(
    conn: sqlite3.Connection,
    vault: WorkspaceVaultManager,
    pair_id: int,
) -> None:
    pair = conn.execute("SELECT * FROM resume_document_pairs WHERE id = ?;", (pair_id,)).fetchone()
    if pair is None:
        return
    now = utc_now_iso()
    if pair["pdf_doc_id"] is None or pair["tex_doc_id"] is None:
        conn.execute(
            """
            UPDATE resume_document_pairs
            SET consistency_status = 'single_file_only', consistency_report_json = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                json.dumps(
                    {"note": "Only PDF or .tex attached; upload the companion file to compare."}
                ),
                now,
                pair_id,
            ),
        )
        return

    pdf_doc = conn.execute(
        "SELECT * FROM resume_documents WHERE id = ?;", (pair["pdf_doc_id"],)
    ).fetchone()
    tex_doc = conn.execute(
        "SELECT * FROM resume_documents WHERE id = ?;", (pair["tex_doc_id"],)
    ).fetchone()
    if pdf_doc is None or tex_doc is None:
        return

    pdf_text = ""
    if pdf_doc["extracted_text_rel_path"]:
        try:
            pdf_text = vault.read_text_file(pdf_doc["extracted_text_rel_path"])
        except Exception:  # noqa: BLE001
            pdf_text = ""
    tex_raw = vault.resolve_safe_path(tex_doc["stored_rel_path"]).read_bytes()
    tex_res = inspect_tex_bytes(tex_raw)
    pdf_meta = json.loads(pdf_doc["parsed_metadata_json"] or "{}")

    status, report = compare_pdf_and_tex(
        pdf_text,
        pdf_meta.get("detected_sections") or [],
        pdf_meta.get("hyperlinks") or [],
        tex_res,
    )
    conn.execute(
        """
        UPDATE resume_document_pairs
        SET consistency_status = ?, consistency_report_json = ?, updated_at = ?
        WHERE id = ?;
        """,
        (status, json.dumps(report, ensure_ascii=False), now, pair_id),
    )


def upload_original_resume(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: ResumeUploadRequest,
    *,
    poppler_bin_dir: Path | None = None,
) -> ResumePairDetailResponse:
    """Validate and store an immutable original PDF or .tex resume, inspect statically, and extract facts."""
    inferred_ext = Path(payload.filename.strip()).suffix.lower()
    file_kind = payload.file_kind or (
        "pdf" if inferred_ext == ".pdf" else "tex" if inferred_ext == ".tex" else None
    )
    if file_kind not in {"pdf", "tex"}:
        raise BadRequestError("Only .pdf and .tex original resume files are supported.")
    expected_ext = f".{file_kind}"
    safe_name = sanitize_filename(payload.filename, allowed_extensions=frozenset({expected_ext}))

    file_bytes = _decode_b64_bytes(payload.content_base64)
    if not file_bytes:
        raise BadRequestError("Uploaded file is empty.")
    limit = MAX_PDF_BYTES if file_kind == "pdf" else MAX_TEX_BYTES
    if len(file_bytes) > limit:
        raise BadRequestError(
            f"{file_kind.upper()} exceeds maximum allowed size of {limit // (1024 * 1024)} MiB."
        )

    sha256 = hashlib.sha256(file_bytes).hexdigest()
    now = utc_now_iso()

    # Determine version / pair attachment BEFORE writing disk files
    with db.connection() as conn:
        target_pair_id: int | None = None
        if payload.pair_id is not None:
            pair_row = conn.execute(
                "SELECT * FROM resume_document_pairs WHERE id = ?;", (payload.pair_id,)
            ).fetchone()
            if pair_row is None:
                raise NotFoundError(f"Resume pair {payload.pair_id} was not found.")
            slot_col = "pdf_doc_id" if file_kind == "pdf" else "tex_doc_id"
            if pair_row[slot_col] is None:
                target_pair_id = int(pair_row["id"])
                version_number = int(pair_row["version_number"])
            else:
                max_ver = conn.execute(
                    "SELECT COALESCE(MAX(version_number), 0) FROM resume_document_pairs;"
                ).fetchone()[0]
                version_number = int(max_ver) + 1
        else:
            max_ver = conn.execute(
                "SELECT COALESCE(MAX(version_number), 0) FROM resume_document_pairs;"
            ).fetchone()[0]
            version_number = int(max_ver) + 1

    version_label = f"v{version_number}"
    ver_dir_rel = Path("Career_Vault") / "Master_Resume" / "Original" / version_label
    canonical_file = f"Original_Resume{expected_ext}"
    stored_path = vault.write_file_bytes(
        ver_dir_rel,
        canonical_file,
        file_bytes,
        allowed_extensions=frozenset({expected_ext}),
    )
    stored_rel_path = stored_path.relative_to(vault.root_dir).as_posix()

    extracted_dir_rel = Path("Career_Vault") / "Master_Resume" / "Extracted" / version_label
    extracted_text_rel: str | None = None
    extracted_meta_rel: str | None = None
    preview_rel_paths: list[str] = []
    rendered_paths: list[Path] = []
    extracted_text = ""
    extracted_meta: dict[str, Any] = {}
    parsed_meta: dict[str, Any] = {}
    security_warnings: list[str] = []
    page_count: int | None = None
    is_scanned = False
    extraction_status = "completed"
    extraction_error: str | None = None
    facts_drafts = []

    if file_kind == "pdf":
        try:
            pdf_res = inspect_pdf_bytes(
                file_bytes, saved_pdf_path=stored_path, poppler_bin_dir=poppler_bin_dir
            )
        except ValueError as exc:
            vault.delete_file(stored_rel_path)
            raise BadRequestError(str(exc)) from exc

        page_count = pdf_res.page_count
        is_scanned = pdf_res.is_scanned_suspect
        extraction_status = pdf_res.extraction_status
        extraction_error = pdf_res.extraction_error
        security_warnings = list(pdf_res.warnings)

        preview_dir = vault.ensure_dir(
            Path("Career_Vault") / "Master_Resume" / "Preview" / version_label
        )
        rendered_paths, preview_status = render_pdf_previews(
            stored_path, preview_dir, poppler_bin_dir=poppler_bin_dir
        )
        preview_rel_paths = [p.relative_to(vault.root_dir).as_posix() for p in rendered_paths]

        extracted_text = pdf_res.full_text
        parsed_meta = {
            "pdf_metadata": pdf_res.pdf_metadata,
            "detected_sections": pdf_res.detected_sections,
            "hyperlinks": pdf_res.hyperlinks,
            "preview_status": preview_status,
        }
        extracted_meta = {
            "version_label": version_label,
            "file_kind": "pdf",
            "original_filename": safe_name,
            "sha256": sha256,
            "extraction_status": extraction_status,
            "is_scanned_suspect": is_scanned,
            **parsed_meta,
        }
        if not is_scanned and pdf_res.pages_text:
            facts_drafts = extract_candidate_facts(
                source_kind="pdf",
                pages_text=pdf_res.pages_text,
                hyperlinks=pdf_res.hyperlinks,
            )
    else:
        try:
            tex_res = inspect_tex_bytes(file_bytes)
        except ValueError as exc:
            vault.delete_file(stored_rel_path)
            raise BadRequestError(str(exc)) from exc

        security_warnings = list(tex_res.security_warnings)
        extracted_text = tex_res.plain_text
        parsed_meta = {
            "document_class": tex_res.document_class,
            "document_class_options": tex_res.document_class_options,
            "packages": tex_res.packages,
            "layout_configs": tex_res.layout_configs,
            "custom_commands": tex_res.custom_commands,
            "sections": tex_res.sections,
            "hyperlinks": tex_res.hyperlinks,
            "line_count": tex_res.line_count,
        }
        extracted_meta = {
            "version_label": version_label,
            "file_kind": "tex",
            "original_filename": safe_name,
            "sha256": sha256,
            "security_warnings": security_warnings,
            **parsed_meta,
        }
        facts_drafts = extract_candidate_facts(
            source_kind="tex",
            pages_text=[tex_res.plain_text],
            hyperlinks=tex_res.hyperlinks,
        )

    txt_path = vault.write_file_bytes(
        extracted_dir_rel,
        f"{file_kind}_resume_text.txt",
        extracted_text.encode("utf-8"),
        allowed_extensions=frozenset({".txt"}),
    )
    meta_path = vault.write_file_bytes(
        extracted_dir_rel,
        f"{file_kind}_extracted_metadata.json",
        (json.dumps(extracted_meta, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )
    extracted_text_rel = txt_path.relative_to(vault.root_dir).as_posix()
    extracted_meta_rel = meta_path.relative_to(vault.root_dir).as_posix()

    # Write versioned original metadata & canonical top-level Master_Resume mirrors cleanly
    orig_meta_payload = {
        "version_number": version_number,
        "version_label": version_label,
        "file_kind": file_kind,
        "original_filename": safe_name,
        "sha256_checksum": sha256,
        "file_size_bytes": len(file_bytes),
        "uploaded_at": now,
    }
    vault.write_file_bytes(
        ver_dir_rel,
        f"{file_kind}_metadata.json",
        (json.dumps(orig_meta_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        allowed_extensions=frozenset({".json"}),
    )
    _mirror_latest_master_files(
        vault,
        pdf_bytes=file_bytes if file_kind == "pdf" else None,
        tex_bytes=file_bytes if file_kind == "tex" else None,
        metadata=orig_meta_payload,
        extracted_text=extracted_text,
        extracted_meta=extracted_meta,
        rendered_preview_paths=rendered_paths if file_kind == "pdf" else None,
    )

    mime_type = "application/pdf" if file_kind == "pdf" else "application/x-tex"

    with db.transaction() as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO resume_documents (
                version_number, version_label, file_kind, original_filename, stored_rel_path,
                mime_type, file_size_bytes, sha256_checksum,
                extraction_status, extraction_error, extracted_text_rel_path, extracted_meta_rel_path,
                preview_rel_paths_json, page_count, is_scanned_suspect,
                parsed_metadata_json, security_warnings_json, uploaded_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                version_number,
                version_label,
                file_kind,
                safe_name,
                stored_rel_path,
                mime_type,
                len(file_bytes),
                sha256,
                extraction_status,
                extraction_error,
                extracted_text_rel,
                extracted_meta_rel,
                json.dumps(preview_rel_paths),
                page_count,
                int(is_scanned),
                json.dumps(parsed_meta, ensure_ascii=False),
                json.dumps(security_warnings, ensure_ascii=False),
                now,
                now,
            ),
        )
        doc_id = int(doc_cur.lastrowid)

        if target_pair_id is not None:
            col = "pdf_doc_id" if file_kind == "pdf" else "tex_doc_id"
            conn.execute(
                f"UPDATE resume_document_pairs SET {col} = ?, updated_at = ? WHERE id = ?;",
                (doc_id, now, target_pair_id),
            )
            pair_id = target_pair_id
        else:
            conn.execute("UPDATE resume_document_pairs SET is_active = 0, updated_at = ?;", (now,))
            title = payload.title or f"Master Resume {version_label}"
            pair_cur = conn.execute(
                """
                INSERT INTO resume_document_pairs (
                    version_number, version_label, title, pdf_doc_id, tex_doc_id,
                    is_active, consistency_status, consistency_report_json,
                    notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 1, 'single_file_only', '{}', ?, ?, ?);
                """,
                (
                    version_number,
                    version_label,
                    title,
                    doc_id if file_kind == "pdf" else None,
                    doc_id if file_kind == "tex" else None,
                    payload.notes,
                    now,
                    now,
                ),
            )
            pair_id = int(pair_cur.lastrowid)

        for fact in facts_drafts:
            conn.execute(
                """
                INSERT INTO resume_extracted_facts (
                    pair_id, document_id, fact_type, source_kind, page_number, section_name,
                    label, fact_payload_json, source_excerpt, confidence, review_status,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', ?, ?);
                """,
                (
                    pair_id,
                    doc_id,
                    fact.fact_type,
                    fact.source_kind,
                    fact.page_number,
                    fact.section_name,
                    fact.label,
                    json.dumps(fact.fact_payload, ensure_ascii=False),
                    fact.source_excerpt,
                    fact.confidence,
                    now,
                    now,
                ),
            )

        _refresh_pair_consistency_in_conn(conn, vault, pair_id)

    return get_resume_pair_detail(db, vault, pair_id)


def list_resume_pairs(
    db: DatabaseManager, vault: WorkspaceVaultManager
) -> list[ResumePairResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM resume_document_pairs ORDER BY version_number DESC, id DESC;"
        ).fetchall()
        return [_row_to_pair(conn, r, vault) for r in rows]


def _build_profile_comparison_in_conn(
    conn: sqlite3.Connection, pair_id: int
) -> dict[str, Any]:
    prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
    existing_skills = {
        str(r["canonical_name"])
        for r in conn.execute("SELECT canonical_name FROM skills;").fetchall()
    }
    facts = conn.execute(
        "SELECT * FROM resume_extracted_facts WHERE pair_id = ?;", (pair_id,)
    ).fetchall()
    new_skills: list[str] = []
    matched_skills: list[str] = []
    links: list[str] = []
    for f in facts:
        if f["fact_type"] == "skill":
            canon = normalize_canonical_name(f["label"])
            if canon in existing_skills:
                matched_skills.append(f["label"])
            else:
                new_skills.append(f["label"])
        elif f["fact_type"] == "portfolio_link":
            links.append(f["label"])

    return {
        "profile_initialized": bool(prof and prof["is_initialized"]),
        "existing_skills_count": len(existing_skills),
        "matched_skills": matched_skills[:30],
        "new_untracked_skills": new_skills[:30],
        "extracted_links": links[:15],
        "existing_github_url": prof["github_url"] if prof else None,
        "existing_linkedin_url": prof["linkedin_url"] if prof else None,
        "existing_portfolio_url": prof["portfolio_url"] if prof else None,
    }


def get_resume_pair_detail(
    db: DatabaseManager, vault: WorkspaceVaultManager, pair_id: int
) -> ResumePairDetailResponse:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT * FROM resume_document_pairs WHERE id = ?;", (pair_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError(f"Resume version pair {pair_id} was not found.")
        base = _row_to_pair(conn, row, vault)
        fact_rows = conn.execute(
            "SELECT * FROM resume_extracted_facts WHERE pair_id = ? ORDER BY id ASC;",
            (pair_id,),
        ).fetchall()
        comparison = _build_profile_comparison_in_conn(conn, pair_id)
        return ResumePairDetailResponse(
            **base.model_dump(),
            extracted_facts=[_row_to_fact(fr) for fr in fact_rows],
            profile_comparison=comparison,
        )


def associate_resume_documents(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    payload: ResumeAssociateRequest,
) -> ResumePairDetailResponse:
    """Create or update an active pair associating independent PDF and .tex documents."""
    if payload.pdf_doc_id is None and payload.tex_doc_id is None:
        raise BadRequestError("Provide pdf_doc_id and/or tex_doc_id.")
    now = utc_now_iso()
    with db.transaction() as conn:
        if payload.pdf_doc_id is not None:
            pr = conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (payload.pdf_doc_id,)
            ).fetchone()
            if pr is None or pr["file_kind"] != "pdf":
                raise NotFoundError(f"PDF document {payload.pdf_doc_id} was not found.")
        if payload.tex_doc_id is not None:
            tr = conn.execute(
                "SELECT * FROM resume_documents WHERE id = ?;", (payload.tex_doc_id,)
            ).fetchone()
            if tr is None or tr["file_kind"] != "tex":
                raise NotFoundError(f"LaTeX document {payload.tex_doc_id} was not found.")

        conn.execute("UPDATE resume_document_pairs SET is_active = 0, updated_at = ?;", (now,))
        max_ver = conn.execute(
            "SELECT COALESCE(MAX(version_number), 0) FROM resume_document_pairs;"
        ).fetchone()[0]
        ver = int(max_ver) + 1
        cur = conn.execute(
            """
            INSERT INTO resume_document_pairs (
                version_number, version_label, title, pdf_doc_id, tex_doc_id,
                is_active, consistency_status, consistency_report_json,
                notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, 1, 'single_file_only', '{}', ?, ?, ?);
            """,
            (
                ver,
                f"v{ver}",
                payload.title or f"Associated Resume v{ver}",
                payload.pdf_doc_id,
                payload.tex_doc_id,
                payload.notes,
                now,
                now,
            ),
        )
        new_pair_id = int(cur.lastrowid)
        # Re-link existing facts cleanly via copied pointers or keep original documents linked
        for doc_id_opt in (payload.pdf_doc_id, payload.tex_doc_id):
            if doc_id_opt is not None:
                doc_facts = conn.execute(
                    "SELECT * FROM resume_extracted_facts WHERE document_id = ?;", (doc_id_opt,)
                ).fetchall()
                for df in doc_facts:
                    conn.execute(
                        """
                        INSERT INTO resume_extracted_facts (
                            pair_id, document_id, fact_type, source_kind, page_number, section_name,
                            label, fact_payload_json, source_excerpt, confidence, review_status,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            new_pair_id,
                            doc_id_opt,
                            df["fact_type"],
                            df["source_kind"],
                            df["page_number"],
                            df["section_name"],
                            df["label"],
                            df["fact_payload_json"],
                            df["source_excerpt"],
                            df["confidence"],
                            df["review_status"],
                            now,
                            now,
                        ),
                    )
        _refresh_pair_consistency_in_conn(conn, vault, new_pair_id)
    return get_resume_pair_detail(db, vault, new_pair_id)


def review_extracted_fact(
    db: DatabaseManager,
    fact_id: int,
    payload: ResumeFactReviewRequest,
) -> ResumeExtractedFactResponse:
    """Explicitly approve, edit+approve, or reject one extracted resume fact without overwriting verified claims."""
    now = utc_now_iso()
    with db.transaction() as conn:
        fact = conn.execute(
            "SELECT * FROM resume_extracted_facts WHERE id = ?;", (fact_id,)
        ).fetchone()
        if fact is None:
            raise NotFoundError(f"Extracted resume fact {fact_id} was not found.")

        if payload.decision == "reject":
            conn.execute(
                """
                UPDATE resume_extracted_facts
                SET review_status = 'rejected', reviewer_notes = ?, reviewed_at = ?, updated_at = ?
                WHERE id = ?;
                """,
                (payload.reviewer_notes, now, now, fact_id),
            )
            updated = conn.execute(
                "SELECT * FROM resume_extracted_facts WHERE id = ?;", (fact_id,)
            ).fetchone()
            assert updated is not None
            return _row_to_fact(updated)

        final_label = payload.edited_label or fact["label"]
        raw_payload = json.loads(fact["fact_payload_json"] or "{}")
        if payload.edited_payload:
            raw_payload.update(payload.edited_payload)

        promoted_type: str | None = None
        promoted_id: int | None = None
        ftype = str(fact["fact_type"])

        if ftype == "skill":
            canon = normalize_canonical_name(final_label)
            existing_sk = conn.execute(
                "SELECT id FROM skills WHERE canonical_name = ?;", (canon,)
            ).fetchone()
            if existing_sk is None:
                sk_cur = conn.execute(
                    """
                    INSERT INTO skills (
                        canonical_name, display_name, category, proficiency_level,
                        experience_months, is_core_target_skill, created_at, updated_at
                    ) VALUES (?, ?, 'tool', 'L1', NULL, 0, ?, ?);
                    """,
                    (canon, final_label.strip(), now, now),
                )
                skill_id = int(sk_cur.lastrowid)
            else:
                skill_id = int(existing_sk["id"])

            # Attach strictly as user_declared 'resume_claim' (never auto-promoted to verified!)
            conn.execute(
                """
                INSERT INTO skill_evidence (
                    skill_id, evidence_type, title, reference_url_or_path,
                    source_excerpt, verification_status, created_at, updated_at
                ) VALUES (?, 'resume_claim', ?, ?, ?, 'user_declared', ?, ?);
                """,
                (
                    skill_id,
                    f"Resume ({fact['source_kind'].upper()}) p.{fact['page_number'] or 1}",
                    f"resume_doc:{fact['document_id']}",
                    fact["source_excerpt"],
                    now,
                    now,
                ),
            )
            promoted_type = "skill"
            promoted_id = skill_id

        elif ftype == "portfolio_link":
            url_val = str(raw_payload.get("url") or final_label).strip()
            prof = conn.execute("SELECT * FROM candidate_profile WHERE id = 1;").fetchone()
            if prof is not None:
                low = url_val.lower()
                col = (
                    "github_url"
                    if "github.com/" in low
                    else "linkedin_url"
                    if "linkedin.com/" in low
                    else "portfolio_url"
                )
                # Preserve existing non-empty profile fields unless empty!
                if not prof[col]:
                    conn.execute(
                        f"UPDATE candidate_profile SET {col} = ?, updated_at = ? WHERE id = 1;",
                        (url_val, now),
                    )
                    promoted_type = "candidate_profile"
                    promoted_id = 1

        elif ftype == "certification":
            existing_cert = conn.execute(
                "SELECT id FROM certifications WHERE lower(name) = lower(?);", (final_label,)
            ).fetchone()
            if existing_cert is None:
                ccur = conn.execute(
                    """
                    INSERT INTO certifications (
                        name, issuing_organization, category, description,
                        cost_type, cost_inr, is_free, status, verification_status,
                        notes, created_at, updated_at
                    ) VALUES (?, ?, 'course_completion', ?, 'free', 0, 1, 'completed', 'user_declared', ?, ?, ?);
                    """,
                    (
                        final_label,
                        str(raw_payload.get("issuer") or "From Resume (Confirm Provider)"),
                        fact["source_excerpt"],
                        f"Promoted from resume fact #{fact_id}",
                        now,
                        now,
                    ),
                )
                promoted_type = "certification"
                promoted_id = int(ccur.lastrowid)
            else:
                promoted_type = "certification"
                promoted_id = int(existing_cert["id"])

        new_status = (
            "edited_approved"
            if (payload.edited_label is not None or payload.edited_payload is not None)
            else "approved"
        )
        conn.execute(
            """
            UPDATE resume_extracted_facts
            SET label = ?, fact_payload_json = ?, review_status = ?,
                promoted_entity_type = ?, promoted_entity_id = ?,
                reviewer_notes = ?, reviewed_at = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                final_label,
                json.dumps(raw_payload, ensure_ascii=False),
                new_status,
                promoted_type,
                promoted_id,
                payload.reviewer_notes,
                now,
                now,
                fact_id,
            ),
        )
        updated = conn.execute(
            "SELECT * FROM resume_extracted_facts WHERE id = ?;", (fact_id,)
        ).fetchone()
        assert updated is not None
        return _row_to_fact(updated)


def get_resume_document_file(
    db: DatabaseManager, vault: WorkspaceVaultManager, doc_id: int
) -> tuple[Path, str, str]:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM resume_documents WHERE id = ?;", (doc_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Resume document {doc_id} was not found.")
        resolved = vault.resolve_safe_path(row["stored_rel_path"])
        if not resolved.is_file():
            raise NotFoundError("Original resume file missing on disk.")
        return resolved, row["original_filename"], row["mime_type"]


def get_resume_preview_image(
    db: DatabaseManager, vault: WorkspaceVaultManager, doc_id: int, page_number: int
) -> Path:
    if page_number < 1:
        raise BadRequestError("page_number must be >= 1.")
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM resume_documents WHERE id = ?;", (doc_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Resume document {doc_id} was not found.")
        previews = decode_json_list(row["preview_rel_paths_json"])
        if page_number > len(previews):
            raise NotFoundError(f"Preview image page {page_number} is not available.")
        resolved = vault.resolve_safe_path(previews[page_number - 1])
        if not resolved.is_file():
            raise NotFoundError("Preview PNG image missing on disk.")
        return resolved
