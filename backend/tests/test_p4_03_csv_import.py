"""Comprehensive tests for P4.03: Bulk CSV Job Importer, Column Mapping, Validation & Formula Safety."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.csv_import import CsvCommitRequest, CsvPreviewRequest, CsvRemapRequest
from app.services import csv_import_service
from app.services.csv_import_service import (
    commit_csv_batch,
    export_csv_batch_summary,
    neutralize_csv_cell,
    preview_csv_upload,
    remap_csv_batch,
    render_csv_template,
)
from app.services.jobs_service import get_job_detail


def _make_app(tmp_path: Path):
    settings = Settings(jobos_data_dir=tmp_path / "vault_data", jobos_env="test")
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    return app, TestClient(app)


def test_csv_utf8_bom_multiline_quotes_mapping_validation_and_cancel(tmp_path: Path) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        # UTF-8 BOM CSV with quoted commas, multiline descriptions, escaped quotes,
        # unknown column ('comp_custom'), invalid date row, and missing title/company rows
        raw_csv = (
            "employer,position,city,comp_custom,posted_at,apply_url,jd\r\n"
            '"Acme ""AI"", Pvt Ltd","Applied AI Engineer","Bengaluru, India","INR 18-24 LPA",2026-11-29,https://acme.example.com/jobs/1,"Line one with, comma\nLine two requires Python and FastAPI."\r\n'
            '"Acme AI, Inc.","Applied AI Engineer 2","Pune",INR 15 LPA,2026-13-99,not-a-valid-url,"Broken date & URL row with enough description length."\r\n'
            '"","Missing Title Role","Delhi",,,https://bad.example.com/j3,"Missing company row."\r\n'
            '"Beta Labs","","Hyderabad",,,https://beta.example.com/j4,"Missing title row."\r\n'
        )
        bom_bytes = b"\xef\xbb\xbf" + raw_csv.encode("utf-8")
        b64 = base64.b64encode(bom_bytes).decode("ascii")

        preview = preview_csv_upload(
            db,
            CsvPreviewRequest(filename="bom_jobs.csv", csv_base64=b64),
        )
        assert preview.encoding == "utf-8-sig"
        assert preview.total_rows == 4
        assert preview.valid_rows == 1
        assert preview.invalid_rows == 3
        # Unknown header MUST NOT be silently guessed
        assert "comp_custom" in preview.unknown_headers
        assert preview.column_mapping["comp_custom"] is None
        assert preview.rows[0].title == "Applied AI Engineer"
        assert preview.rows[0].company_name == 'Acme "AI", Pvt Ltd'
        assert "Bengaluru, India" == preview.rows[0].location

        # Verify specific per-row validation error metadata
        err_fields_r2 = {e.field_name for e in preview.rows[1].errors}
        assert "posted_at" in err_fields_r2
        assert "apply_url" in err_fields_r2
        assert any(e.field_name == "company_name" for e in preview.rows[2].errors)
        assert any(e.field_name == "title" for e in preview.rows[3].errors)

        # Manual mapping + remember mappings for 'comp_custom' -> salary_raw
        remapped = remap_csv_batch(
            db,
            preview.batch_id,
            CsvRemapRequest(
                column_mapping={**preview.column_mapping, "comp_custom": "salary_raw"},
                remember_mappings=True,
            ),
        )
        assert "comp_custom" not in remapped.unknown_headers

        # Future upload automatically remembers 'comp_custom' -> salary_raw
        follow_up = preview_csv_upload(
            db,
            CsvPreviewRequest(
                filename="next_batch.csv",
                csv_content='company,role,comp_custom,description\nDelta Co,Python Engineer,"INR 14 LPA","Python developer building local APIs cleanly."\n',
            ),
        )
        assert follow_up.column_mapping["comp_custom"] == "salary_raw"

        # Cancelling follow_up batch must write ZERO jobs
        cancelled = commit_csv_batch(
            db, vault, follow_up.batch_id, CsvCommitRequest(cancel=True)
        )
        assert cancelled.status == "cancelled"
        with db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0] == 0

        # Commit valid rows on remapped batch -> only row #1 imported; 3 invalid rows skipped
        committed = commit_csv_batch(
            db, vault, remapped.batch_id, CsvCommitRequest(mode="valid_only")
        )
        assert committed.status == "completed"
        assert committed.imported_count == 1
        assert committed.skipped_count == 3
        saved_job_id = committed.rows[0].imported_job_id
        assert saved_job_id is not None

        job_detail = get_job_detail(db, saved_job_id)
        assert job_detail.salary_disclosed is True
        assert job_detail.salary_currency == "INR"
        assert job_detail.salary_min == 1800000.0
        assert job_detail.source_links[0].source_provider == "csv_import"
        assert job_detail.source_links[0].attribution_text == "User-imported CSV"

        # Repeated import of the exact same CSV flags row #1 as potential_duplicate and does NOT duplicate jobs
        repeat_prev = preview_csv_upload(
            db, CsvPreviewRequest(filename="bom_jobs.csv", csv_base64=b64)
        )
        assert repeat_prev.rows[0].validation_status == "potential_duplicate"
        repeat_commit = commit_csv_batch(
            db, vault, repeat_prev.batch_id, CsvCommitRequest(mode="valid_only")
        )
        assert repeat_commit.imported_count == 0
        with db.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0] == 1


def test_csv_within_batch_duplicates_large_csv_partial_rollback_and_formula_safety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, client = _make_app(tmp_path)
    with client:
        db = app.state.db
        vault = app.state.vault

        # Template download works cleanly
        tmpl_resp = client.get("/api/v1/jobs/import/csv/template")
        assert tmpl_resp.status_code == 200
        assert "job_title" in tmpl_resp.text

        # Large CSV (120 rows) + formula injection characters in company/title + duplicate row
        lines = ["company,title,location,url,description"]
        for i in range(120):
            lines.append(
                f'Company {i},Software Engineer {i},Bengaluru,https://jobs.example.com/{i},"Work on Python SQL services role number {i}."'
            )
        # Repeat row #1 in same CSV -> flagged within-CSV duplicate
        lines.append(
            'Company 0,Software Engineer 0,Bengaluru,https://jobs.example.com/0,"Work on Python SQL services role number 0."'
        )
        # Dangerous formula-injection string row
        lines.append(
            '"=CMD(\'calc\')","+IMPORTXMLRole","@Location",https://evil.example.com/f1,"@Malicious sheet description with >= 20 chars."'
        )
        big_csv = "\n".join(lines)

        prev = preview_csv_upload(
            db, CsvPreviewRequest(filename="bulk_122.csv", csv_content=big_csv)
        )
        assert prev.total_rows == 122
        assert prev.duplicate_rows >= 1

        # Simulate DB persistence error on a single row ('Software Engineer 2') -> safe partial_success + rollback
        orig_upsert = csv_import_service.upsert_normalized_candidate

        def _flaky_upsert(db_arg, vault_arg, cand, **kwargs):
            if cand.title == "Software Engineer 2":
                raise RuntimeError("Simulated per-row failure")
            return orig_upsert(db_arg, vault_arg, cand, **kwargs)

        monkeypatch.setattr(csv_import_service, "upsert_normalized_candidate", _flaky_upsert)

        res = commit_csv_batch(
            db,
            vault,
            prev.batch_id,
            CsvCommitRequest(mode="selected", selected_row_numbers=[2, 3, 4, 123]),
        )
        assert res.status == "partial_success"
        assert res.imported_count == 3  # row #2 (id 0), row #3 (id 1), and row #123 (+IMPORTXMLRole)
        assert res.failed_count == 1  # Software Engineer 2 failed and rolled back cleanly
        with db.connection() as conn:
            titles = {r[0] for r in conn.execute("SELECT title FROM jobs;").fetchall()}
            assert "Software Engineer 2" not in titles
            assert "Software Engineer 0" in titles

        # Formula injection neutralization on exported summary CSV
        assert neutralize_csv_cell("=SUM(A1:A5)") == "'=SUM(A1:A5)"
        assert neutralize_csv_cell(" +cmd") == "' +cmd"
        assert neutralize_csv_cell("@evil") == "'@evil"
        assert neutralize_csv_cell("-2+3") == "'-2+3"

        summary_csv = export_csv_batch_summary(db, prev.batch_id)
        assert "'=CMD" in summary_csv
        assert "'+IMPORTXMLRole" in summary_csv
        assert "'@Location" in summary_csv
        dl_resp = client.get(f"/api/v1/jobs/import/csv/{prev.batch_id}/summary.csv")
        assert dl_resp.status_code == 200
        assert "'+IMPORTXMLRole" in dl_resp.text
