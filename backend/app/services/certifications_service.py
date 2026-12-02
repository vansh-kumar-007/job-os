"""Certifications Manager with honest proof-gated verification & skill_evidence linking."""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import sqlite3
from pathlib import Path

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_optional_str, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.certifications import (
    CertificationCreate,
    CertificationDocumentUploadRequest,
    CertificationLinkedSkillResponse,
    CertificationResponse,
    CertificationSkillLinkCreate,
    CertificationUpdate,
    CertificationVerificationStatus,
)
from app.services.vault import WorkspaceVaultManager, sanitize_filename

ALLOWED_CERT_EXTENSIONS = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".webp"})
MAX_CERT_BYTES = 10 * 1024 * 1024


def _load_linked_skills(
    conn: sqlite3.Connection, cert_id: int
) -> list[CertificationLinkedSkillResponse]:
    rows = conn.execute(
        """
        SELECT
            cs.*,
            s.display_name AS skill_name,
            s.proficiency_level AS proficiency_level,
            c.verification_status AS cert_verif
        FROM certification_skills cs
        JOIN skills s ON s.id = cs.skill_id
        JOIN certifications c ON c.id = cs.certification_id
        WHERE cs.certification_id = ?
        ORDER BY s.display_name ASC;
        """,
        (cert_id,),
    ).fetchall()
    return [
        CertificationLinkedSkillResponse(
            id=r["id"],
            skill_id=r["skill_id"],
            skill_name=r["skill_name"],
            proficiency_level=r["proficiency_level"],
            skill_evidence_id=r["skill_evidence_id"],
            verification_status=r["cert_verif"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


def _row_to_cert(conn: sqlite3.Connection, row: sqlite3.Row) -> CertificationResponse:
    rel_path = row["certificate_rel_path"]
    return CertificationResponse(
        id=row["id"],
        name=row["name"],
        issuing_organization=row["issuing_organization"],
        category=row["category"],
        credential_id=row["credential_id"],
        credential_url=row["credential_url"],
        issue_date=row["issue_date"],
        expiry_date=row["expiry_date"],
        description=row["description"],
        cost_type=row["cost_type"],
        cost_inr=float(row["cost_inr"] or 0.0),
        is_free=bool(row["is_free"]),
        status=row["status"],
        verification_status=row["verification_status"],
        verified_at=row["verified_at"],
        certificate_rel_path=rel_path,
        certificate_original_filename=row["certificate_original_filename"],
        certificate_mime_type=row["certificate_mime_type"],
        certificate_size_bytes=row["certificate_size_bytes"],
        certificate_sha256=row["certificate_sha256"],
        certificate_download_url=(
            f"/api/v1/certifications/{row['id']}/document" if rel_path else None
        ),
        notes=row["notes"],
        linked_skills=_load_linked_skills(conn, int(row["id"])),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _derive_evidence_status(verif: CertificationVerificationStatus) -> str:
    if verif == "verified":
        return "verified"
    if verif == "user_declared":
        return "user_declared"
    return "unverified"


def _sync_skill_evidence_for_cert(conn: sqlite3.Connection, cert_id: int) -> None:
    cert = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
    if cert is None:
        return
    now = utc_now_iso()
    ev_status = _derive_evidence_status(cert["verification_status"])
    ref_val = cert["credential_url"] or cert["certificate_rel_path"]
    title = f"{cert['name']} ({cert['issuing_organization']})"
    links = conn.execute(
        "SELECT * FROM certification_skills WHERE certification_id = ?;", (cert_id,)
    ).fetchall()
    for link in links:
        if link["skill_evidence_id"] is not None:
            conn.execute(
                """
                UPDATE skill_evidence
                SET title = ?, reference_url_or_path = ?, verification_status = ?,
                    evidence_date = ?, verified_at = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    title,
                    ref_val,
                    ev_status,
                    cert["issue_date"],
                    cert["verified_at"] if ev_status == "verified" else None,
                    now,
                    link["skill_evidence_id"],
                ),
            )


def _link_skill_in_conn(
    conn: sqlite3.Connection,
    *,
    cert_row: sqlite3.Row,
    skill_id: int | None,
    skill_name: str | None,
) -> None:
    now = utc_now_iso()
    cert_id = int(cert_row["id"])
    target_skill_id = skill_id
    if target_skill_id is None and skill_name:
        canon = normalize_canonical_name(skill_name)
        existing_skill = conn.execute(
            "SELECT id FROM skills WHERE canonical_name = ?;", (canon,)
        ).fetchone()
        if existing_skill is not None:
            target_skill_id = int(existing_skill["id"])
        else:
            # Never auto-promote proficiency above L1 when declaring a new skill from certification!
            cur = conn.execute(
                """
                INSERT INTO skills (
                    canonical_name, display_name, category, proficiency_level,
                    experience_months, is_core_target_skill, created_at, updated_at
                ) VALUES (?, ?, 'tool', 'L1', NULL, 0, ?, ?);
                """,
                (canon, skill_name.strip(), now, now),
            )
            target_skill_id = int(cur.lastrowid)
    elif target_skill_id is not None:
        sk = conn.execute("SELECT id FROM skills WHERE id = ?;", (target_skill_id,)).fetchone()
        if sk is None:
            raise NotFoundError(f"Skill {target_skill_id} was not found.")

    assert target_skill_id is not None
    existing_link = conn.execute(
        "SELECT id FROM certification_skills WHERE certification_id = ? AND skill_id = ?;",
        (cert_id, target_skill_id),
    ).fetchone()
    if existing_link is not None:
        return

    ev_status = _derive_evidence_status(cert_row["verification_status"])
    ref_val = cert_row["credential_url"] or cert_row["certificate_rel_path"]
    if ev_status == "verified" and not ref_val:
        ev_status = "user_declared"

    ev_cur = conn.execute(
        """
        INSERT INTO skill_evidence (
            skill_id, evidence_type, title, reference_url_or_path, source_excerpt,
            verification_status, evidence_date, verified_at, created_at, updated_at
        ) VALUES (?, 'certification', ?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            target_skill_id,
            f"{cert_row['name']} ({cert_row['issuing_organization']})",
            ref_val,
            clean_optional_str(cert_row["description"]),
            ev_status,
            cert_row["issue_date"],
            cert_row["verified_at"] if ev_status == "verified" else None,
            now,
            now,
        ),
    )
    ev_id = int(ev_cur.lastrowid)
    conn.execute(
        """
        INSERT INTO certification_skills (certification_id, skill_id, skill_evidence_id, created_at)
        VALUES (?, ?, ?, ?);
        """,
        (cert_id, target_skill_id, ev_id, now),
    )


def list_certifications(
    db: DatabaseManager, *, status: str | None = None
) -> list[CertificationResponse]:
    with db.connection() as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM certifications WHERE status = ? ORDER BY created_at DESC, id DESC;",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM certifications ORDER BY created_at DESC, id DESC;"
            ).fetchall()
        return [_row_to_cert(conn, r) for r in rows]


def get_certification(db: DatabaseManager, cert_id: int) -> CertificationResponse:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")
        return _row_to_cert(conn, row)


def create_certification(db: DatabaseManager, payload: CertificationCreate) -> CertificationResponse:
    now = utc_now_iso()
    is_free = 1 if (payload.cost_type == "free" and payload.cost_inr == 0.0) else 0
    if payload.confirm_verified:
        verif: CertificationVerificationStatus = "verified"
        status_val = "verified"
        verified_at = now
    else:
        verif = "user_declared" if (payload.credential_id or payload.credential_url or payload.status == "completed") else "unverified"
        status_val = payload.status
        verified_at = None

    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO certifications (
                name, issuing_organization, category, credential_id, credential_url,
                issue_date, expiry_date, description, cost_type, cost_inr, is_free,
                status, verification_status, verified_at, notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                payload.name,
                payload.issuing_organization,
                payload.category,
                payload.credential_id,
                payload.credential_url,
                payload.issue_date,
                payload.expiry_date,
                payload.description,
                payload.cost_type,
                payload.cost_inr,
                is_free,
                status_val,
                verif,
                verified_at,
                payload.notes,
                now,
                now,
            ),
        )
        cert_id = int(cur.lastrowid)
        cert_row = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert cert_row is not None
        for sid in payload.skill_ids:
            _link_skill_in_conn(conn, cert_row=cert_row, skill_id=sid, skill_name=None)
        for sname in payload.skill_names:
            _link_skill_in_conn(conn, cert_row=cert_row, skill_id=None, skill_name=sname)
        return _row_to_cert(conn, cert_row)


def update_certification(
    db: DatabaseManager, cert_id: int, payload: CertificationUpdate
) -> CertificationResponse:
    updates = payload.model_dump(exclude_unset=True)
    now = utc_now_iso()
    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")

        new_cred_id = updates.get("credential_id", existing["credential_id"])
        new_cred_url = updates.get("credential_url", existing["credential_url"])
        new_cost_type = updates.get("cost_type", existing["cost_type"])
        new_cost_inr = float(updates.get("cost_inr", existing["cost_inr"]))
        new_is_free = 1 if (new_cost_type == "free" and new_cost_inr == 0.0) else 0
        new_issue = updates.get("issue_date", existing["issue_date"])
        new_expiry = updates.get("expiry_date", existing["expiry_date"])
        if new_issue and new_expiry and new_expiry < new_issue:
            raise BadRequestError("expiry_date cannot be earlier than issue_date.")

        has_proof = bool(new_cred_id or new_cred_url or existing["certificate_rel_path"])
        confirm_flag = updates.get("confirm_verified")
        new_status = updates.get("status", existing["status"])

        if confirm_flag is True:
            if not has_proof:
                raise BadRequestError(
                    "Cannot mark certification verified without a credential URL, credential ID, or uploaded certificate file."
                )
            new_verif = "verified"
            new_status = "verified"
            new_verified_at = existing["verified_at"] or now
        elif confirm_flag is False:
            new_verif = "user_declared" if has_proof else "unverified"
            if new_status == "verified":
                new_status = "completed"
            new_verified_at = None
        else:
            if new_status == "verified" and existing["verification_status"] != "verified":
                raise BadRequestError(
                    "Pass confirm_verified=true with proof to transition certification to verified."
                )
            new_verif = existing["verification_status"]
            new_verified_at = existing["verified_at"]

        conn.execute(
            """
            UPDATE certifications
            SET name = ?, issuing_organization = ?, category = ?,
                credential_id = ?, credential_url = ?, issue_date = ?, expiry_date = ?,
                description = ?, cost_type = ?, cost_inr = ?, is_free = ?,
                status = ?, verification_status = ?, verified_at = ?,
                notes = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                updates.get("name", existing["name"]),
                updates.get("issuing_organization", existing["issuing_organization"]),
                updates.get("category", existing["category"]),
                new_cred_id,
                new_cred_url,
                new_issue,
                new_expiry,
                updates.get("description", existing["description"]),
                new_cost_type,
                new_cost_inr,
                new_is_free,
                new_status,
                new_verif,
                new_verified_at,
                updates.get("notes", existing["notes"]),
                now,
                cert_id,
            ),
        )
        _sync_skill_evidence_for_cert(conn, cert_id)
        updated = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert updated is not None
        return _row_to_cert(conn, updated)


def upload_certification_document(
    db: DatabaseManager,
    vault: WorkspaceVaultManager,
    cert_id: int,
    payload: CertificationDocumentUploadRequest,
) -> CertificationResponse:
    """Validate and save certificate proof into Career_Vault/Certificates without auto-verifying."""
    safe_name = sanitize_filename(payload.filename, allowed_extensions=ALLOWED_CERT_EXTENSIONS)
    raw_b64 = payload.content_base64.split(",", 1)[-1].strip()
    try:
        file_bytes = base64.b64decode(raw_b64, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise BadRequestError("Invalid base64 certificate payload.") from exc

    if not file_bytes or len(file_bytes) > MAX_CERT_BYTES:
        raise BadRequestError("Certificate file size must be between 1 byte and 10 MiB.")

    ext = Path(safe_name).suffix.lower()
    if ext == ".pdf" and not file_bytes.lstrip()[:16].startswith(b"%PDF-"):
        raise BadRequestError("Certificate PDF missing %PDF- header.")
    if ext == ".png" and not file_bytes.startswith(b"\x89PNG"):
        raise BadRequestError("Certificate PNG signature mismatch.")
    if ext in {".jpg", ".jpeg"} and not file_bytes.startswith(b"\xff\xd8\xff"):
        raise BadRequestError("Certificate JPEG signature mismatch.")

    sha256 = hashlib.sha256(file_bytes).hexdigest()
    mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"

    with db.connection() as conn:
        existing = conn.execute("SELECT id FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")

    stored_name = f"cert_{cert_id}_{sha256[:10]}_{safe_name}"
    stored_path = vault.write_file_bytes(
        Path("Career_Vault") / "Certificates",
        stored_name,
        file_bytes,
        allowed_extensions=ALLOWED_CERT_EXTENSIONS,
    )
    rel_path = stored_path.relative_to(vault.root_dir).as_posix()
    now = utc_now_iso()

    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert existing is not None
        # Uploading a document records proof -> user_declared (NEVER auto-promotes to verified!)
        new_verif = existing["verification_status"]
        if new_verif == "unverified":
            new_verif = "user_declared"
        conn.execute(
            """
            UPDATE certifications
            SET certificate_rel_path = ?, certificate_original_filename = ?,
                certificate_mime_type = ?, certificate_size_bytes = ?,
                certificate_sha256 = ?, verification_status = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                rel_path,
                safe_name,
                mime_type,
                len(file_bytes),
                sha256,
                new_verif,
                now,
                cert_id,
            ),
        )
        _sync_skill_evidence_for_cert(conn, cert_id)
        updated = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert updated is not None
        return _row_to_cert(conn, updated)


def get_certification_document_file(
    db: DatabaseManager, vault: WorkspaceVaultManager, cert_id: int
) -> tuple[Path, str, str]:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if row is None or not row["certificate_rel_path"]:
            raise NotFoundError(f"Certificate document for certification {cert_id} not found.")
        resolved = vault.resolve_safe_path(row["certificate_rel_path"])
        if not resolved.is_file():
            raise NotFoundError("Certificate file missing on disk.")
        return (
            resolved,
            row["certificate_original_filename"] or resolved.name,
            row["certificate_mime_type"] or "application/octet-stream",
        )


def link_certification_skill(
    db: DatabaseManager, cert_id: int, payload: CertificationSkillLinkCreate
) -> CertificationResponse:
    with db.transaction() as conn:
        cert_row = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if cert_row is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")
        _link_skill_in_conn(
            conn,
            cert_row=cert_row,
            skill_id=payload.skill_id,
            skill_name=payload.skill_name,
        )
        updated = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert updated is not None
        return _row_to_cert(conn, updated)


def unlink_certification_skill(
    db: DatabaseManager, cert_id: int, skill_id: int
) -> CertificationResponse:
    with db.transaction() as conn:
        link = conn.execute(
            "SELECT * FROM certification_skills WHERE certification_id = ? AND skill_id = ?;",
            (cert_id, skill_id),
        ).fetchone()
        if link is None:
            raise NotFoundError(f"Skill {skill_id} is not linked to certification {cert_id}.")
        ev_id = link["skill_evidence_id"]
        conn.execute("DELETE FROM certification_skills WHERE id = ?;", (link["id"],))
        if ev_id is not None:
            conn.execute("DELETE FROM skill_evidence WHERE id = ?;", (ev_id,))
        updated = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        assert updated is not None
        return _row_to_cert(conn, updated)


def delete_certification(
    db: DatabaseManager, vault: WorkspaceVaultManager | None, cert_id: int
) -> None:
    with db.transaction() as conn:
        existing = conn.execute("SELECT * FROM certifications WHERE id = ?;", (cert_id,)).fetchone()
        if existing is None:
            raise NotFoundError(f"Certification {cert_id} was not found.")
        ev_ids = [
            int(r["skill_evidence_id"])
            for r in conn.execute(
                "SELECT skill_evidence_id FROM certification_skills WHERE certification_id = ? AND skill_evidence_id IS NOT NULL;",
                (cert_id,),
            ).fetchall()
        ]
        rel_path = existing["certificate_rel_path"]
        conn.execute("DELETE FROM certifications WHERE id = ?;", (cert_id,))
        for eid in ev_ids:
            conn.execute("DELETE FROM skill_evidence WHERE id = ?;", (eid,))

    if vault is not None and rel_path:
        try:
            vault.delete_file(rel_path)
        except Exception:  # noqa: BLE001
            pass
