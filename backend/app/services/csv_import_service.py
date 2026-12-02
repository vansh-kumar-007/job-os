"""Bulk CSV job importer, flexible header mapping, dry-run validation & formula-safe CSV export."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.core.helpers import clean_str_list, normalize_canonical_name, utc_now_iso
from app.db import DatabaseManager
from app.schemas.csv_import import (
    CSV_TARGET_FIELDS,
    CsvBatchPreviewResponse,
    CsvCommitRequest,
    CsvDuplicateRef,
    CsvPreviewRequest,
    CsvPreviewRowItem,
    CsvRemapRequest,
    CsvRowValidationErrorItem,
)
from app.services.ingestion import (
    NormalizedJobCandidate,
    build_normalized_candidate,
    classify_candidate_against_db,
    upsert_normalized_candidate,
)
from app.services.job_parser import canonicalize_url
from app.services.jobs_service import find_duplicate_candidates
from app.services.vault import WorkspaceVaultManager

MAX_CSV_BYTES = 5 * 1024 * 1024  # 5 MiB safety cap
MAX_CSV_ROWS = 1000
_CSV_MAPPING_SETTINGS_KEY = "csv_column_mappings"

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

HEADER_ALIASES: dict[str, str] = {
    # company_name
    "company": "company_name",
    "company_name": "company_name",
    "employer": "company_name",
    "organization": "company_name",
    "org": "company_name",
    # title
    "title": "title",
    "job_title": "title",
    "position": "title",
    "role": "title",
    # location
    "location": "location",
    "city": "location",
    "job_location": "location",
    "office": "location",
    # jd_raw_text
    "description": "jd_raw_text",
    "job_description": "jd_raw_text",
    "jd": "jd_raw_text",
    "jd_raw_text": "jd_raw_text",
    "responsibilities": "jd_raw_text",
    "summary": "jd_raw_text",
    # apply_url
    "apply_url": "apply_url",
    "application_url": "apply_url",
    "job_url": "apply_url",
    "link": "apply_url",
    "url": "apply_url",
    "canonical_url": "apply_url",
    # source_url / source_name
    "source_url": "source_url",
    "listing_url": "source_url",
    "source": "source_name",
    "source_name": "source_name",
    "portal": "source_name",
    "platform": "source_name",
    # metadata
    "work_mode": "work_mode",
    "remote_type": "work_mode",
    "workplace_type": "work_mode",
    "employment_type": "employment_type",
    "job_type": "employment_type",
    "commitment": "employment_type",
    "salary": "salary_raw",
    "salary_raw": "salary_raw",
    "package": "salary_raw",
    "compensation": "salary_raw",
    "ctc": "salary_raw",
    "stipend": "salary_raw",
    "experience": "experience_raw",
    "experience_raw": "experience_raw",
    "experience_required": "experience_raw",
    "years_of_experience": "experience_raw",
    "yoe": "experience_raw",
    "skills": "skills",
    "required_skills": "skills",
    "extracted_skills": "skills",
    "tags": "skills",
    "posted_at": "posted_at",
    "publication_date": "posted_at",
    "date_posted": "posted_at",
    "deadline_at": "deadline_at",
    "deadline": "deadline_at",
    "apply_by": "deadline_at",
    "min_cgpa": "min_cgpa",
    "cgpa": "min_cgpa",
    "eligible_grad_years": "eligible_grad_years",
    "grad_years": "eligible_grad_years",
    "batch": "eligible_grad_years",
    "allowed_degrees": "allowed_degrees",
    "degrees": "allowed_degrees",
    "requisition_id": "requisition_id",
    "req_id": "requisition_id",
    "external_job_id": "external_job_id",
    "external_id": "external_job_id",
}

_SAMPLE_TEMPLATE_ROWS = [
    [
        "company",
        "job_title",
        "location",
        "work_mode",
        "employment_type",
        "experience",
        "salary",
        "apply_url",
        "posted_at",
        "deadline_at",
        "skills",
        "description",
    ],
    [
        "Acme AI Systems",
        "Junior Python Backend Engineer",
        "Bengaluru, India",
        "hybrid",
        "full_time",
        "0-2 years",
        "INR 12-16 LPA",
        "https://careers.example.com/jobs/py-backend-01",
        "2026-12-01",
        "2026-12-30",
        "Python, FastAPI, SQLite, Docker",
        "Build deterministic FastAPI microservices in Python and SQLite for local-first workflows.",
    ],
]


def neutralize_csv_cell(value: Any) -> str:
    """Prevent spreadsheet formula injection (=, +, -, @, tab, CR) on untrusted text exports."""
    if value is None:
        return ""
    text = str(value)
    if not text:
        return ""
    if text.startswith(_FORMULA_PREFIXES) or text.lstrip(" ").startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def render_csv_template() -> str:
    """Generate clean UTF-8 CSV sample template."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in _SAMPLE_TEMPLATE_ROWS:
        writer.writerow([neutralize_csv_cell(cell) for cell in row])
    return buf.getvalue()


def _normalize_header_key(header: str) -> str:
    return re.sub(r"[\s\-]+", "_", header.strip().lower()).strip("_")


def _load_saved_mappings(db: DatabaseManager) -> dict[str, str]:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT value_json FROM settings WHERE key = ?;",
            (_CSV_MAPPING_SETTINGS_KEY,),
        ).fetchone()
    if row is None:
        return {}
    try:
        parsed = json.loads(row["value_json"])
        if isinstance(parsed, dict):
            return {
                str(k): str(v)
                for k, v in parsed.items()
                if isinstance(k, str) and isinstance(v, str) and v in CSV_TARGET_FIELDS
            }
    except json.JSONDecodeError:
        pass
    return {}


def _save_remembered_mappings(db: DatabaseManager, new_mappings: dict[str, str | None]) -> None:
    existing = _load_saved_mappings(db)
    changed = False
    for raw_hdr, target in new_mappings.items():
        if target and target in CSV_TARGET_FIELDS:
            norm_hdr = _normalize_header_key(raw_hdr)
            if norm_hdr and existing.get(norm_hdr) != target:
                existing[norm_hdr] = target
                changed = True
    if not changed:
        return
    now = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at;
            """,
            (_CSV_MAPPING_SETTINGS_KEY, json.dumps(existing, sort_keys=True), now),
        )


def _decode_csv_input(payload: CsvPreviewRequest) -> tuple[str, str]:
    if payload.csv_base64:
        try:
            raw_bytes = base64.b64decode(payload.csv_base64, validate=True)
        except Exception as exc:  # noqa: BLE001
            raise BadRequestError("Invalid base64 CSV payload.") from exc
        if len(raw_bytes) > MAX_CSV_BYTES:
            raise BadRequestError(
                f"CSV file exceeds maximum allowed size ({MAX_CSV_BYTES // (1024 * 1024)} MiB)."
            )
        encoding = "utf-8-sig" if raw_bytes.startswith(b"\xef\xbb\xbf") else "utf-8"
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise BadRequestError(
                "CSV file must be encoded as UTF-8 or UTF-8 with BOM."
            ) from exc
        return text, encoding

    if payload.csv_content is not None:
        raw_bytes = payload.csv_content.encode("utf-8")
        if len(raw_bytes) > MAX_CSV_BYTES:
            raise BadRequestError(
                f"CSV content exceeds maximum allowed size ({MAX_CSV_BYTES // (1024 * 1024)} MiB)."
            )
        has_bom = payload.csv_content.startswith("\ufeff")
        text = payload.csv_content.lstrip("\ufeff")
        return text, ("utf-8-sig" if has_bom else "utf-8")

    raise BadRequestError("Provide either csv_content or csv_base64.")


def _parse_csv_rows(text: str) -> tuple[list[str], list[tuple[int, dict[str, str]]], list[str]]:
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise BadRequestError("CSV file is empty and has no header row.") from exc

    headers = [h.strip() for h in raw_headers]
    if not any(headers):
        raise BadRequestError("CSV header row cannot be blank.")

    warnings: list[str] = []
    seen_hdrs: dict[str, int] = {}
    unique_headers: list[str] = []
    for idx, hdr in enumerate(headers):
        label = hdr or f"column_{idx + 1}"
        if label in seen_hdrs:
            count = seen_hdrs[label] + 1
            seen_hdrs[label] = count
            warnings.append(f"Duplicate header '{label}' detected; secondary column disambiguated.")
            unique_headers.append(f"{label}__dup{count}")
        else:
            seen_hdrs[label] = 1
            unique_headers.append(label)

    rows: list[tuple[int, dict[str, str]]] = []
    for line_idx, raw_cells in enumerate(reader, start=2):
        if len(rows) >= MAX_CSV_ROWS:
            raise BadRequestError(
                f"CSV row count exceeds safety cap of {MAX_CSV_ROWS} data rows per batch."
            )
        if not raw_cells or all(not c.strip() for c in raw_cells):
            continue
        if len(raw_cells) > len(unique_headers):
            warnings.append(
                f"Row {line_idx}: extra unmapped trailing cells beyond header count were preserved under _extra."
            )
        row_dict: dict[str, str] = {}
        for idx, hdr in enumerate(unique_headers):
            row_dict[hdr] = raw_cells[idx] if idx < len(raw_cells) else ""
        rows.append((line_idx, row_dict))

    if not rows:
        raise BadRequestError("CSV contains a header row but 0 non-empty data rows.")
    return unique_headers, rows, warnings


def _resolve_column_mapping(
    headers: list[str],
    *,
    explicit_mapping: dict[str, str | None],
    remembered: dict[str, str],
) -> tuple[dict[str, str | None], list[str]]:
    mapping: dict[str, str | None] = {}
    unknown_headers: list[str] = []
    for hdr in headers:
        norm = _normalize_header_key(hdr)
        if hdr in explicit_mapping:
            chosen = explicit_mapping[hdr]
            mapping[hdr] = chosen if chosen in CSV_TARGET_FIELDS else None
        elif norm in explicit_mapping:
            chosen = explicit_mapping[norm]
            mapping[hdr] = chosen if chosen in CSV_TARGET_FIELDS else None
        elif norm in HEADER_ALIASES:
            mapping[hdr] = HEADER_ALIASES[norm]
        elif norm in remembered:
            mapping[hdr] = remembered[norm]
        else:
            mapping[hdr] = None
            unknown_headers.append(hdr)
    return mapping, unknown_headers


def _validate_iso_date_strict(raw: str | None, field_name: str, row_num: int) -> tuple[str | None, CsvRowValidationErrorItem | None]:
    if not raw or not raw.strip():
        return None, None
    cleaned = raw.strip()
    date_part = cleaned[:10] if re.match(r"^\d{4}-\d{2}-\d{2}(?:[T\s].*)?$", cleaned) else None
    if not date_part:
        return None, CsvRowValidationErrorItem(
            row_number=row_num,
            field_name=field_name,
            problem=f"Unrecognized date '{cleaned}'.",
            suggested_correction="Format dates strictly as YYYY-MM-DD (e.g., 2026-12-31).",
        )
    try:
        datetime.strptime(date_part, "%Y-%m-%d")
        return date_part, None
    except ValueError:
        return None, CsvRowValidationErrorItem(
            row_number=row_num,
            field_name=field_name,
            problem=f"Invalid calendar date '{date_part}'.",
            suggested_correction="Verify month/day bounds in YYYY-MM-DD format.",
        )


def _validate_optional_url(raw: str | None, field_name: str, row_num: int) -> tuple[str | None, CsvRowValidationErrorItem | None]:
    if not raw or not raw.strip():
        return None, None
    cleaned = raw.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None, CsvRowValidationErrorItem(
            row_number=row_num,
            field_name=field_name,
            problem=f"Invalid URL '{cleaned}'.",
            suggested_correction="Provide a complete URL beginning with https:// or http://.",
        )
    return cleaned, None


def _parse_experience_range(raw: str | None, row_num: int) -> tuple[float | None, float | None, CsvRowValidationErrorItem | None]:
    if not raw or not raw.strip():
        return None, None, None
    text = raw.strip().lower()
    if "fresher" in text or "entry" in text:
        return 0.0, 1.0, None
    nums = re.findall(r"-?\d+(?:\.\d+)?", text)
    if not nums:
        return None, None, CsvRowValidationErrorItem(
            row_number=row_num,
            field_name="experience_raw",
            problem=f"Could not parse experience '{raw.strip()}'.",
            suggested_correction="Use numeric range like '0-2 years', '2+', or leave blank.",
        )
    low = float(nums[0])
    high = float(nums[1]) if len(nums) > 1 else None
    if low < 0 or (high is not None and high < 0) or (high is not None and high < low):
        return None, None, CsvRowValidationErrorItem(
            row_number=row_num,
            field_name="experience_raw",
            problem=f"Invalid experience bounds '{raw.strip()}'.",
            suggested_correction="Experience values must be non-negative with max >= min.",
        )
    return low, high, None


def _evaluate_row(
    conn: sqlite3.Connection,
    row_number: int,
    raw_row: dict[str, str],
    column_mapping: dict[str, str | None],
    seen_in_batch: dict[str, int],
) -> tuple[CsvPreviewRowItem, NormalizedJobCandidate | None]:
    mapped: dict[str, str] = {}
    for col_name, raw_val in raw_row.items():
        target = column_mapping.get(col_name)
        if target and raw_val.strip():
            # Preserve first non-empty mapped value for deterministic precedence
            if target not in mapped:
                mapped[target] = raw_val.strip()

    errors: list[CsvRowValidationErrorItem] = []
    warnings: list[str] = []

    title = mapped.get("title")
    company_name = mapped.get("company_name")
    if not title:
        errors.append(
            CsvRowValidationErrorItem(
                row_number=row_number,
                field_name="title",
                problem="Job title is missing.",
                suggested_correction="Provide a role title or verify column mapping for 'title'.",
            )
        )
    if not company_name:
        errors.append(
            CsvRowValidationErrorItem(
                row_number=row_number,
                field_name="company_name",
                problem="Company name is missing.",
                suggested_correction="Provide hiring company name or verify 'company' mapping.",
            )
        )

    apply_url, err_apply = _validate_optional_url(mapped.get("apply_url"), "apply_url", row_number)
    if err_apply:
        errors.append(err_apply)
    source_url, err_src = _validate_optional_url(mapped.get("source_url"), "source_url", row_number)
    if err_src:
        errors.append(err_src)

    posted_at, err_pub = _validate_iso_date_strict(mapped.get("posted_at"), "posted_at", row_number)
    if err_pub:
        errors.append(err_pub)
    deadline_at, err_dl = _validate_iso_date_strict(mapped.get("deadline_at"), "deadline_at", row_number)
    if err_dl:
        errors.append(err_dl)

    yoe_min, yoe_max, err_exp = _parse_experience_range(mapped.get("experience_raw"), row_number)
    if err_exp:
        errors.append(err_exp)

    min_cgpa: float | None = None
    if mapped.get("min_cgpa"):
        try:
            min_cgpa = float(mapped["min_cgpa"])
            if not (0.0 <= min_cgpa <= 100.0):
                raise ValueError("out of bounds")
        except ValueError:
            errors.append(
                CsvRowValidationErrorItem(
                    row_number=row_number,
                    field_name="min_cgpa",
                    problem=f"Invalid min_cgpa '{mapped['min_cgpa']}'.",
                    suggested_correction="Enter a numeric CGPA/percentage between 0 and 100.",
                )
            )
            min_cgpa = None

    grad_years: list[int] = []
    if mapped.get("eligible_grad_years"):
        for part in re.split(r"[,;/|]+", mapped["eligible_grad_years"]):
            cleaned_p = part.strip()
            if not cleaned_p:
                continue
            try:
                yr = int(cleaned_p)
                if 2000 <= yr <= 2045 and yr not in grad_years:
                    grad_years.append(yr)
            except ValueError:
                errors.append(
                    CsvRowValidationErrorItem(
                        row_number=row_number,
                        field_name="eligible_grad_years",
                        problem=f"Invalid graduation year '{cleaned_p}'.",
                        suggested_correction="Use comma-separated 4-digit years like '2026, 2027'.",
                    )
                )

    raw_desc = mapped.get("jd_raw_text", "")
    if len(raw_desc.strip()) < 20 and not apply_url and not source_url:
        errors.append(
            CsvRowValidationErrorItem(
                row_number=row_number,
                field_name="jd_raw_text",
                problem="Neither sufficient job description (>= 20 chars) nor apply/source URL was supplied.",
                suggested_correction="Add description text (>= 20 chars) or provide a valid posting URL.",
            )
        )

    source_name = mapped.get("source_name") or "User-imported CSV"
    src_provider = "csv_import"

    if errors:
        return (
            CsvPreviewRowItem(
                row_number=row_number,
                validation_status="invalid",
                outcome="pending",
                raw_row=raw_row,
                title=title,
                company_name=company_name,
                location=mapped.get("location"),
                work_mode=mapped.get("work_mode") or "unknown",
                employment_type=mapped.get("employment_type") or "unknown",
                apply_url=apply_url,
                source_name=source_name,
                posted_at=posted_at,
                deadline_at=deadline_at,
                errors=errors,
                warnings=warnings,
            ),
            None,
        )

    assert title is not None and company_name is not None
    explicit_skills = clean_str_list(re.split(r"[,;|]+", mapped["skills"])) if mapped.get("skills") else []
    allowed_degrees = clean_str_list(re.split(r"[,;|]+", mapped["allowed_degrees"])) if mapped.get("allowed_degrees") else []

    norm_c = normalize_canonical_name(company_name)
    norm_t = normalize_canonical_name(title)
    canon_url = canonicalize_url(source_url or apply_url)
    ext_id = mapped.get("external_job_id") or hashlib.sha256(
        f"csv|{norm_c}|{norm_t}|{canon_url or raw_desc[:200]}".encode("utf-8")
    ).hexdigest()[:24]

    candidate = build_normalized_candidate(
        source_provider=src_provider,
        external_job_id=ext_id,
        title=title,
        company_name=company_name,
        source_job_url=source_url or apply_url,
        apply_url=apply_url or source_url,
        attribution_text=source_name,
        attribution_url=source_url or apply_url,
        requisition_id=mapped.get("requisition_id"),
        location=mapped.get("location"),
        raw_work_mode=mapped.get("work_mode"),
        raw_employment_type=mapped.get("employment_type"),
        jd_raw_or_html=raw_desc,
        yoe_min=yoe_min,
        yoe_max=yoe_max,
        salary_raw_text=mapped.get("salary_raw"),
        min_cgpa=min_cgpa,
        eligible_grad_years=grad_years,
        allowed_degrees=allowed_degrees,
        explicit_skills=explicit_skills,
        posted_at_raw=posted_at,
        expiry_at_raw=deadline_at,
        source_metadata={"csv_row_number": row_number, "csv_source_label": source_name},
        raw_item=raw_row,
    )

    dup_refs: list[CsvDuplicateRef] = []
    batch_sig = f"{norm_c}|{norm_t}|{canon_url or ext_id}"
    if batch_sig in seen_in_batch:
        dup_refs.append(
            CsvDuplicateRef(
                csv_row_number=seen_in_batch[batch_sig],
                title=candidate.title,
                company_name=candidate.company_name,
                match_reason=f"Duplicate of earlier CSV row #{seen_in_batch[batch_sig]}",
            )
        )
    else:
        seen_in_batch[batch_sig] = row_number

    db_cls = classify_candidate_against_db(conn, candidate)
    for m in db_cls.duplicate_candidates:
        dup_refs.append(
            CsvDuplicateRef(
                id=m.id,
                title=m.title,
                company_name=m.company_name,
                match_reason=m.match_reason,
            )
        )
    if db_cls.status in {"unchanged", "updated"} and db_cls.existing_job_id is not None:
        dup_refs.append(
            CsvDuplicateRef(
                id=db_cls.existing_job_id,
                title=candidate.title,
                company_name=candidate.company_name,
                match_reason="Already saved from previous CSV import",
            )
        )

    if not dup_refs:
        extra_dups = find_duplicate_candidates(
            conn,
            canonical_url=candidate.canonical_url,
            company_name=candidate.company_name,
            title=candidate.title,
            location=candidate.location,
            work_mode=candidate.work_mode,
            employment_type=candidate.employment_type,
            jd_raw_text=candidate.jd_raw_text,
            extracted_skills=candidate.extracted_skills,
            requisition_id=candidate.requisition_id,
        )
        for m in extra_dups:
            dup_refs.append(
                CsvDuplicateRef(
                    id=m.id,
                    title=m.title,
                    company_name=m.company_name,
                    match_reason=m.match_reason,
                )
            )

    val_status = "potential_duplicate" if dup_refs else "valid"
    preview_row = CsvPreviewRowItem(
        row_number=row_number,
        validation_status=val_status,  # type: ignore[arg-type]
        outcome="pending",
        raw_row=raw_row,
        title=candidate.title,
        company_name=candidate.company_name,
        location=candidate.location,
        work_mode=candidate.work_mode,
        employment_type=candidate.employment_type,
        apply_url=candidate.apply_url,
        source_name=source_name,
        posted_at=candidate.source_publication_date,
        deadline_at=candidate.source_expiry_date,
        extracted_skills=candidate.extracted_skills,
        errors=[],
        warnings=warnings,
        duplicate_candidates=dup_refs,
    )
    return preview_row, candidate


def _candidate_to_storage_dict(c: NormalizedJobCandidate) -> dict[str, Any]:
    return {
        "source_provider": c.source_provider,
        "external_job_id": c.external_job_id,
        "title": c.title,
        "company_name": c.company_name,
        "source_job_url": c.source_job_url,
        "apply_url": c.apply_url,
        "canonical_url": c.canonical_url,
        "attribution_text": c.attribution_text,
        "attribution_url": c.attribution_url,
        "source_company_name": c.source_company_name,
        "source_company_id": c.source_company_id,
        "requisition_id": c.requisition_id,
        "location": c.location,
        "geo_restrictions": c.geo_restrictions,
        "india_eligible": c.india_eligible,
        "india_eligibility_reason": c.india_eligibility_reason,
        "work_mode": c.work_mode,
        "employment_type": c.employment_type,
        "seniority": c.seniority,
        "categories": c.categories,
        "yoe_min": c.yoe_min,
        "yoe_max": c.yoe_max,
        "salary_disclosed": c.salary_disclosed,
        "salary_min": c.salary_min,
        "salary_max": c.salary_max,
        "salary_currency": c.salary_currency,
        "salary_period": c.salary_period,
        "salary_is_estimated": c.salary_is_estimated,
        "salary_raw_text": c.salary_raw_text,
        "min_cgpa": c.min_cgpa,
        "eligible_grad_years": c.eligible_grad_years,
        "allowed_degrees": c.allowed_degrees,
        "extracted_skills": c.extracted_skills,
        "jd_raw_text": c.jd_raw_text,
        "jd_parsed": c.jd_parsed,
        "source_publication_date": c.source_publication_date,
        "source_expiry_date": c.source_expiry_date,
        "is_active_on_source": c.is_active_on_source,
        "content_checksum": c.content_checksum,
        "source_metadata": c.source_metadata,
        "raw_snapshot_text": c.raw_snapshot_text,
    }


def _row_model_from_db(row: sqlite3.Row) -> CsvPreviewRowItem:
    preview = json.loads(row["normalized_preview_json"] or "{}")
    errors = [CsvRowValidationErrorItem(**e) for e in json.loads(row["errors_json"] or "[]")]
    dups = [CsvDuplicateRef(**d) for d in json.loads(row["duplicate_candidates_json"] or "[]")]
    return CsvPreviewRowItem(
        row_number=row["row_number"],
        validation_status=row["validation_status"],
        outcome=row["outcome"],
        outcome_reason=row["outcome_reason"],
        imported_job_id=row["imported_job_id"],
        raw_row=json.loads(row["raw_row_json"] or "{}"),
        title=preview.get("title"),
        company_name=preview.get("company_name"),
        location=preview.get("location"),
        work_mode=preview.get("work_mode", "unknown"),
        employment_type=preview.get("employment_type", "unknown"),
        apply_url=preview.get("apply_url"),
        source_name=preview.get("attribution_text") or "User-imported CSV",
        posted_at=preview.get("source_publication_date"),
        deadline_at=preview.get("source_expiry_date"),
        extracted_skills=preview.get("extracted_skills", []),
        errors=errors,
        warnings=json.loads(row["warnings_json"] or "[]"),
        duplicate_candidates=dups,
    )


def _fetch_batch_in_conn(conn: sqlite3.Connection, batch_id: int) -> CsvBatchPreviewResponse:
    b = conn.execute("SELECT * FROM csv_import_batches WHERE id = ?;", (batch_id,)).fetchone()
    if b is None:
        raise NotFoundError(f"CSV import batch {batch_id} was not found.")
    row_records = conn.execute(
        "SELECT * FROM csv_import_rows WHERE batch_id = ? ORDER BY row_number ASC;",
        (batch_id,),
    ).fetchall()
    parsed_rows = [_row_model_from_db(r) for r in row_records]
    missing_req = sum(
        1
        for r in parsed_rows
        if any(e.field_name in {"title", "company_name", "jd_raw_text"} for e in r.errors)
    )
    return CsvBatchPreviewResponse(
        batch_id=b["id"],
        filename=b["filename"],
        encoding=b["encoding"],
        status=b["status"],
        total_rows=b["total_rows"],
        valid_rows=b["valid_rows"],
        invalid_rows=b["invalid_rows"],
        duplicate_rows=b["duplicate_rows"],
        imported_count=b["imported_count"],
        updated_count=b["updated_count"],
        skipped_count=b["skipped_count"],
        failed_count=b["failed_count"],
        missing_required_count=missing_req,
        headers=json.loads(b["headers_json"] or "[]"),
        column_mapping=json.loads(b["column_mapping_json"] or "{}"),
        unknown_headers=json.loads(b["unknown_headers_json"] or "[]"),
        warnings=json.loads(b["warnings_json"] or "[]"),
        rows=parsed_rows,
        created_at=b["created_at"],
        completed_at=b["completed_at"],
    )


def preview_csv_upload(
    db: DatabaseManager, payload: CsvPreviewRequest
) -> CsvBatchPreviewResponse:
    """Decode CSV, resolve column mappings, run dry-run validation & stage preview rows."""
    text, encoding = _decode_csv_input(payload)
    headers, parsed_rows, warnings = _parse_csv_rows(text)
    remembered = _load_saved_mappings(db)
    col_map, unknown_headers = _resolve_column_mapping(
        headers,
        explicit_mapping=payload.column_mapping,
        remembered=remembered,
    )
    if payload.remember_mappings and payload.column_mapping:
        _save_remembered_mappings(db, payload.column_mapping)

    now = utc_now_iso()
    seen_in_batch: dict[str, int] = {}

    with db.transaction() as conn:
        evaluated: list[tuple[CsvPreviewRowItem, NormalizedJobCandidate | None]] = []
        valid_cnt = 0
        invalid_cnt = 0
        dup_cnt = 0
        for row_num, raw_row in parsed_rows:
            prev_item, cand = _evaluate_row(conn, row_num, raw_row, col_map, seen_in_batch)
            if prev_item.validation_status == "valid":
                valid_cnt += 1
            elif prev_item.validation_status == "invalid":
                invalid_cnt += 1
            else:
                dup_cnt += 1
            evaluated.append((prev_item, cand))

        cur = conn.execute(
            """
            INSERT INTO csv_import_batches (
                filename, encoding, total_rows, valid_rows, invalid_rows, duplicate_rows,
                status, headers_json, column_mapping_json, unknown_headers_json,
                warnings_json, summary_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'previewed', ?, ?, ?, ?, '{}', ?);
            """,
            (
                payload.filename.strip(),
                encoding,
                len(evaluated),
                valid_cnt,
                invalid_cnt,
                dup_cnt,
                json.dumps(headers),
                json.dumps(col_map),
                json.dumps(unknown_headers),
                json.dumps(warnings),
                now,
            ),
        )
        batch_id = int(cur.lastrowid)

        for prev_item, cand in evaluated:
            norm_storage = _candidate_to_storage_dict(cand) if cand is not None else {
                "title": prev_item.title,
                "company_name": prev_item.company_name,
                "location": prev_item.location,
                "work_mode": prev_item.work_mode,
                "employment_type": prev_item.employment_type,
                "apply_url": prev_item.apply_url,
                "attribution_text": prev_item.source_name,
                "source_publication_date": prev_item.posted_at,
                "source_expiry_date": prev_item.deadline_at,
            }
            conn.execute(
                """
                INSERT INTO csv_import_rows (
                    batch_id, row_number, raw_row_json, normalized_preview_json,
                    validation_status, errors_json, warnings_json,
                    duplicate_candidates_json, outcome
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending');
                """,
                (
                    batch_id,
                    prev_item.row_number,
                    json.dumps(prev_item.raw_row, ensure_ascii=False),
                    json.dumps(norm_storage, ensure_ascii=False),
                    prev_item.validation_status,
                    json.dumps([e.model_dump() for e in prev_item.errors]),
                    json.dumps(prev_item.warnings),
                    json.dumps([d.model_dump() for d in prev_item.duplicate_candidates]),
                ),
            )
        return _fetch_batch_in_conn(conn, batch_id)


def remap_csv_batch(
    db: DatabaseManager, batch_id: int, payload: CsvRemapRequest
) -> CsvBatchPreviewResponse:
    """Apply updated column mappings to an uncommitted CSV batch without re-uploading."""
    if payload.remember_mappings:
        _save_remembered_mappings(db, payload.column_mapping)

    with db.transaction() as conn:
        batch = conn.execute(
            "SELECT * FROM csv_import_batches WHERE id = ?;", (batch_id,)
        ).fetchone()
        if batch is None:
            raise NotFoundError(f"CSV import batch {batch_id} was not found.")
        if batch["status"] != "previewed":
            raise ConflictError("Only uncommitted previewed CSV batches can be remapped.")

        headers: list[str] = json.loads(batch["headers_json"] or "[]")
        remembered = _load_saved_mappings(db)
        col_map, unknown_headers = _resolve_column_mapping(
            headers, explicit_mapping=payload.column_mapping, remembered=remembered
        )
        rows = conn.execute(
            "SELECT id, row_number, raw_row_json FROM csv_import_rows WHERE batch_id = ? ORDER BY row_number ASC;",
            (batch_id,),
        ).fetchall()

        seen_in_batch: dict[str, int] = {}
        valid_cnt = 0
        invalid_cnt = 0
        dup_cnt = 0
        for row_rec in rows:
            raw_row = json.loads(row_rec["raw_row_json"])
            prev_item, cand = _evaluate_row(
                conn, int(row_rec["row_number"]), raw_row, col_map, seen_in_batch
            )
            if prev_item.validation_status == "valid":
                valid_cnt += 1
            elif prev_item.validation_status == "invalid":
                invalid_cnt += 1
            else:
                dup_cnt += 1
            norm_storage = _candidate_to_storage_dict(cand) if cand is not None else {
                "title": prev_item.title,
                "company_name": prev_item.company_name,
                "location": prev_item.location,
                "work_mode": prev_item.work_mode,
                "employment_type": prev_item.employment_type,
                "apply_url": prev_item.apply_url,
                "attribution_text": prev_item.source_name,
                "source_publication_date": prev_item.posted_at,
                "source_expiry_date": prev_item.deadline_at,
            }
            conn.execute(
                """
                UPDATE csv_import_rows
                SET normalized_preview_json = ?,
                    validation_status = ?,
                    errors_json = ?,
                    warnings_json = ?,
                    duplicate_candidates_json = ?
                WHERE id = ?;
                """,
                (
                    json.dumps(norm_storage, ensure_ascii=False),
                    prev_item.validation_status,
                    json.dumps([e.model_dump() for e in prev_item.errors]),
                    json.dumps(prev_item.warnings),
                    json.dumps([d.model_dump() for d in prev_item.duplicate_candidates]),
                    row_rec["id"],
                ),
            )

        conn.execute(
            """
            UPDATE csv_import_batches
            SET valid_rows = ?, invalid_rows = ?, duplicate_rows = ?,
                column_mapping_json = ?, unknown_headers_json = ?
            WHERE id = ?;
            """,
            (
                valid_cnt,
                invalid_cnt,
                dup_cnt,
                json.dumps(col_map),
                json.dumps(unknown_headers),
                batch_id,
            ),
        )
        return _fetch_batch_in_conn(conn, batch_id)


def commit_csv_batch(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    batch_id: int,
    payload: CsvCommitRequest,
) -> CsvBatchPreviewResponse:
    """Import confirmed valid/selected CSV rows with atomic per-row rollback or cancel cleanly."""
    with db.connection() as conn:
        batch = conn.execute(
            "SELECT * FROM csv_import_batches WHERE id = ?;", (batch_id,)
        ).fetchone()
        if batch is None:
            raise NotFoundError(f"CSV import batch {batch_id} was not found.")
        if batch["status"] != "previewed":
            raise ConflictError(f"CSV batch #{batch_id} has already been processed ({batch['status']}).")
        row_records = conn.execute(
            "SELECT * FROM csv_import_rows WHERE batch_id = ? ORDER BY row_number ASC;",
            (batch_id,),
        ).fetchall()

    now = utc_now_iso()
    if payload.cancel:
        with db.transaction() as conn:
            conn.execute(
                "UPDATE csv_import_rows SET outcome = 'cancelled', outcome_reason = 'Cancelled by user' WHERE batch_id = ?;",
                (batch_id,),
            )
            conn.execute(
                "UPDATE csv_import_batches SET status = 'cancelled', skipped_count = total_rows, completed_at = ? WHERE id = ?;",
                (now, batch_id),
            )
            return _fetch_batch_in_conn(conn, batch_id)

    selected_nums = set(payload.selected_row_numbers)
    allow_dup_nums = set(payload.allow_duplicate_row_numbers)

    imported_cnt = 0
    updated_cnt = 0
    skipped_cnt = 0
    failed_cnt = 0

    for r in row_records:
        row_num = int(r["row_number"])
        row_id = int(r["id"])
        val_status = str(r["validation_status"])

        if val_status == "invalid":
            skipped_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = 'skipped_invalid', outcome_reason = 'Validation failed' WHERE id = ?;",
                    (row_id,),
                )
            continue

        if payload.mode == "selected" and row_num not in selected_nums:
            skipped_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = 'skipped_duplicate', outcome_reason = 'Not selected by user' WHERE id = ?;",
                    (row_id,),
                )
            continue

        allow_dup = payload.allow_all_duplicates or (row_num in allow_dup_nums)
        if val_status == "potential_duplicate" and not allow_dup:
            skipped_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = 'skipped_duplicate', outcome_reason = 'Flagged as potential duplicate' WHERE id = ?;",
                    (row_id,),
                )
            continue

        stored = json.loads(r["normalized_preview_json"])
        cand = NormalizedJobCandidate(**stored)
        try:
            outcome, job_id = upsert_normalized_candidate(
                db, vault, cand, allow_duplicate=allow_dup
            )
            if outcome == "imported":
                imported_cnt += 1
            elif outcome == "updated":
                updated_cnt += 1
            else:
                skipped_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = ?, imported_job_id = ?, outcome_reason = NULL WHERE id = ?;",
                    (outcome, job_id, row_id),
                )
        except ConflictError as exc:
            skipped_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = 'skipped_duplicate', outcome_reason = ? WHERE id = ?;",
                    (exc.message, row_id),
                )
        except Exception as exc:  # noqa: BLE001 - isolate failing row
            failed_cnt += 1
            with db.transaction() as conn:
                conn.execute(
                    "UPDATE csv_import_rows SET outcome = 'failed', outcome_reason = ? WHERE id = ?;",
                    (str(exc), row_id),
                )

    final_status = (
        "partial_success"
        if failed_cnt > 0 and (imported_cnt + updated_cnt) > 0
        else "failed"
        if failed_cnt > 0
        else "completed"
    )
    completed_at = utc_now_iso()
    with db.transaction() as conn:
        conn.execute(
            """
            UPDATE csv_import_batches
            SET status = ?,
                imported_count = ?,
                updated_count = ?,
                skipped_count = ?,
                failed_count = ?,
                completed_at = ?
            WHERE id = ?;
            """,
            (final_status, imported_cnt, updated_cnt, skipped_cnt, failed_cnt, completed_at, batch_id),
        )
        return _fetch_batch_in_conn(conn, batch_id)


def get_csv_batch(db: DatabaseManager, batch_id: int) -> CsvBatchPreviewResponse:
    with db.connection() as conn:
        return _fetch_batch_in_conn(conn, batch_id)


def export_csv_batch_summary(db: DatabaseManager, batch_id: int) -> str:
    """Export formula-neutralized import report CSV without exposing secrets or personal PII."""
    batch = get_csv_batch(db, batch_id)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "row_number",
            "validation_status",
            "outcome",
            "imported_job_id",
            "title",
            "company_name",
            "location",
            "source_name",
            "outcome_or_error_reason",
        ]
    )
    for row in batch.rows:
        err_msg = row.outcome_reason or "; ".join(f"{e.field_name}: {e.problem}" for e in row.errors)
        writer.writerow(
            [
                row.row_number,
                neutralize_csv_cell(row.validation_status),
                neutralize_csv_cell(row.outcome),
                row.imported_job_id or "",
                neutralize_csv_cell(row.title),
                neutralize_csv_cell(row.company_name),
                neutralize_csv_cell(row.location),
                neutralize_csv_cell(row.source_name),
                neutralize_csv_cell(err_msg),
            ]
        )
    return buf.getvalue()
