import { useState, type ChangeEvent, type FormEvent } from "react";
import { Download, FileSpreadsheet, RefreshCw, Upload, XCircle } from "lucide-react";
import {
  commitCsvBatch,
  csvSummaryDownloadUrl,
  csvTemplateDownloadUrl,
  previewCsvUpload,
  remapCsvBatch,
  type CsvBatchPreview,
} from "../api/csvImport";
import { StatusBadge } from "./StatusBadge";

interface CsvImportPanelProps {
  onJobsImported?: () => void | Promise<void>;
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunkSize = 0x8000;
  for (let i = 0; i < bytes.length; i += chunkSize) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunkSize));
  }
  return btoa(binary);
}

function rowTone(status: string) {
  if (status === "valid") return "forest" as const;
  if (status === "potential_duplicate") return "sage" as const;
  return "earth" as const;
}

export function CsvImportPanel({ onJobsImported }: CsvImportPanelProps) {
  const [filename, setFilename] = useState("jobs_import.csv");
  const [rawCsvText, setRawCsvText] = useState("");
  const [loading, setLoading] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [batch, setBatch] = useState<CsvBatchPreview | null>(null);
  const [mappingDraft, setMappingDraft] = useState<Record<string, string | null>>({});
  const [rememberMappings, setRememberMappings] = useState(true);
  const [selectedRows, setSelectedRows] = useState<Record<number, boolean>>({});
  const [allowDuplicates, setAllowDuplicates] = useState(false);

  const initBatchState = (res: CsvBatchPreview) => {
    setBatch(res);
    setMappingDraft(res.column_mapping);
    setAllowDuplicates(false);
    const sel: Record<number, boolean> = {};
    for (const r of res.rows) {
      if (r.validation_status === "valid") {
        sel[r.row_number] = true;
      }
    }
    setSelectedRows(sel);
  };

  const handleFileChange = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setFilename(file.name);
    setFeedback(null);
    setLoading(true);
    try {
      const buf = await file.arrayBuffer();
      const b64 = arrayBufferToBase64(buf);
      const res = await previewCsvUpload({
        filename: file.name,
        csv_base64: b64,
      });
      initBatchState(res);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to parse uploaded CSV.",
      });
    } finally {
      setLoading(false);
    }
  };

  const handleTextPreview = async (e: FormEvent) => {
    e.preventDefault();
    if (!rawCsvText.trim()) return;
    setLoading(true);
    setFeedback(null);
    try {
      const res = await previewCsvUpload({
        filename: filename.trim() || "pasted_jobs.csv",
        csv_content: rawCsvText,
      });
      initBatchState(res);
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to preview CSV content.",
      });
    } finally {
      setLoading(false);
    }
  };

  const handleRemap = async () => {
    if (!batch) return;
    setLoading(true);
    setFeedback(null);
    try {
      const updated = await remapCsvBatch(batch.batch_id, mappingDraft, rememberMappings);
      initBatchState(updated);
      setFeedback({ kind: "ok", text: "Column mappings updated and rows re-validated." });
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Failed to re-map CSV columns.",
      });
    } finally {
      setLoading(false);
    }
  };

  const handleCommit = async (
    mode: "valid_only" | "selected",
    cancel = false,
  ) => {
    if (!batch) return;
    const rowNums = Object.entries(selectedRows)
      .filter(([, checked]) => checked)
      .map(([n]) => Number(n));
    if (!cancel && mode === "selected" && rowNums.length === 0) {
      setFeedback({ kind: "err", text: "Select at least one valid row or choose Import Valid Rows." });
      return;
    }

    setCommitting(true);
    setFeedback(null);
    try {
      const res = await commitCsvBatch(batch.batch_id, {
        mode,
        selected_row_numbers: mode === "selected" ? rowNums : [],
        allow_all_duplicates: allowDuplicates,
        cancel,
      });
      setBatch(res);
      setFeedback({
        kind: res.status === "failed" ? "err" : "ok",
        text: cancel
          ? "CSV import batch cancelled cleanly. Zero jobs written."
          : `CSV import ${res.status}: ${res.imported_count} imported, ${res.updated_count} updated, ${res.skipped_count} skipped, ${res.failed_count} failed.`,
      });
      if (!cancel && res.imported_count + res.updated_count > 0 && onJobsImported) {
        await onJobsImported();
      }
    } catch (err) {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "CSV commit failed.",
      });
    } finally {
      setCommitting(false);
    }
  };

  const selectedCount = Object.values(selectedRows).filter(Boolean).length;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[var(--text-secondary)]">
          Supports UTF-8 and UTF-8 BOM files up to 5 MiB (1,000 rows). Uses the unified normalization
          pipeline and company deduplication engine.
        </p>
        <a
          href={csvTemplateDownloadUrl()}
          download="job_os_import_template.csv"
          className="inline-flex items-center gap-1.5 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
        >
          <Download className="h-3.5 w-3.5" />
          Download Sample CSV Template
        </a>
      </div>

      {feedback && (
        <div
          role="status"
          className={`rounded-md border px-3 py-2 text-xs ${
            feedback.kind === "ok"
              ? "border-[#354C3C]/35 bg-[#354C3C]/10 text-[var(--text-primary)]"
              : "border-[#754B39]/45 bg-[#754B39]/12 text-[#754B39]"
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2">
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Upload `.csv` File
            <input
              type="file"
              accept=".csv,text/csv"
              aria-label="Upload CSV File"
              onChange={(e) => void handleFileChange(e)}
              className="mt-1.5 block w-full text-xs text-[var(--text-primary)] file:mr-3 file:rounded file:border file:border-[var(--border-subtle)] file:bg-[var(--bg-surface)] file:px-3 file:py-1 file:text-xs"
            />
          </label>
          <p className="text-[11px] text-[var(--text-secondary)]">
            Unknown headers stay unmapped until you confirm them below; invalid rows are reported with
            row numbers and fix hints.
          </p>
        </div>

        <form
          onSubmit={handleTextPreview}
          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4 space-y-2"
        >
          <label className="block text-xs font-medium text-[var(--text-secondary)]">
            Or Paste CSV Content Directly
            <textarea
              rows={3}
              aria-label="Paste CSV Content"
              value={rawCsvText}
              onChange={(e) => setRawCsvText(e.target.value)}
              placeholder={"company,title,location,apply_url,description\nAcme,ML Engineer,Bengaluru,https://acme.com/j1,Python FastAPI ML"}
              className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono-tabular text-xs text-[var(--text-primary)]"
            />
          </label>
          <button
            type="submit"
            disabled={loading || !rawCsvText.trim()}
            className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
          >
            <Upload className="h-3.5 w-3.5" />
            {loading ? "Validating..." : "Parse & Preview CSV"}
          </button>
        </form>
      </div>

      {batch && (
        <div className="rounded-lg border-2 border-[var(--accent-forest)]/45 bg-[var(--bg-surface)] p-4 space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
            <div>
              <h4 className="inline-flex items-center gap-1.5 font-serif-heading text-sm font-semibold text-[var(--text-primary)]">
                <FileSpreadsheet className="h-4 w-4 text-[#354C3C]" />
                CSV Batch #{batch.batch_id}: {batch.filename} ({batch.encoding})
              </h4>
              <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                Total: <strong>{batch.total_rows}</strong> · Valid:{" "}
                <strong className="text-[#354C3C]">{batch.valid_rows}</strong> · Invalid:{" "}
                <strong className="text-[#754B39]">{batch.invalid_rows}</strong> · Potential
                Duplicates: <strong>{batch.duplicate_rows}</strong> · Missing Required:{" "}
                <strong>{batch.missing_required_count}</strong>
              </p>
            </div>
            <div className="flex items-center gap-2">
              <StatusBadge
                label={batch.status.replace("_", " ")}
                tone={batch.status === "completed" ? "forest" : batch.status === "cancelled" ? "earth" : "sage"}
              />
              <a
                href={csvSummaryDownloadUrl(batch.batch_id)}
                download={`csv_import_batch_${batch.batch_id}.csv`}
                className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-xs text-[var(--text-primary)] hover:bg-[var(--bg-surface)]"
              >
                <Download className="h-3 w-3" />
                Export Summary
              </a>
            </div>
          </div>

          {/* Column Mapping Interface (uncommitted preview only) */}
          {batch.status === "previewed" && (
            <div className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  Column Mapping ({batch.headers.length} headers · {batch.unknown_headers.length}{" "}
                  unmapped)
                </div>
                <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                  <input
                    type="checkbox"
                    checked={rememberMappings}
                    onChange={(e) => setRememberMappings(e.target.checked)}
                  />
                  Remember custom header mappings
                </label>
              </div>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 md:grid-cols-3">
                {batch.headers.map((hdr) => {
                  const isUnknown = batch.unknown_headers.includes(hdr);
                  return (
                    <label
                      key={hdr}
                      className={`block rounded border p-2 text-[11px] ${
                        isUnknown
                          ? "border-[#754B39]/40 bg-[#754B39]/8"
                          : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                      }`}
                    >
                      <span className="font-medium text-[var(--text-primary)]">
                        {hdr} {isUnknown ? "(Unknown)" : ""}
                      </span>
                      <select
                        aria-label={`Map column ${hdr}`}
                        value={mappingDraft[hdr] ?? ""}
                        onChange={(e) =>
                          setMappingDraft((prev) => ({
                            ...prev,
                            [hdr]: e.target.value || null,
                          }))
                        }
                        className="mt-1 w-full rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[11px] text-[var(--text-primary)]"
                      >
                        <option value="">-- Ignore / Do not map --</option>
                        {batch.available_target_fields.map((field) => (
                          <option key={field} value={field}>
                            {field}
                          </option>
                        ))}
                      </select>
                    </label>
                  );
                })}
              </div>
              <button
                type="button"
                disabled={loading}
                onClick={() => void handleRemap()}
                className="rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1 text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-canvas)]"
              >
                Re-run Preview with Mappings
              </button>
            </div>
          )}

          {/* Row Validation & Preview Table */}
          <div className="max-h-80 overflow-y-auto overflow-x-auto rounded border border-[var(--border-subtle)]">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-[var(--bg-canvas)] text-[var(--text-secondary)]">
                <tr className="border-b border-[var(--border-subtle)]">
                  <th className="p-2">Row</th>
                  <th className="p-2">Select</th>
                  <th className="p-2">Role &amp; Company</th>
                  <th className="p-2">Validation / Outcome</th>
                </tr>
              </thead>
              <tbody>
                {batch.rows.map((row) => (
                  <tr
                    key={row.row_number}
                    className="border-b border-[var(--border-subtle)]/50 last:border-0"
                  >
                    <td className="p-2 align-top font-mono-tabular">#{row.row_number}</td>
                    <td className="p-2 align-top">
                      <input
                        type="checkbox"
                        disabled={
                          batch.status !== "previewed" || row.validation_status === "invalid"
                        }
                        aria-label={`Select CSV row ${row.row_number}`}
                        checked={Boolean(selectedRows[row.row_number])}
                        onChange={(e) =>
                          setSelectedRows((prev) => ({
                            ...prev,
                            [row.row_number]: e.target.checked,
                          }))
                        }
                      />
                    </td>
                    <td className="p-2 align-top">
                      <div className="font-semibold text-[var(--text-primary)]">
                        {row.title ?? "(missing title)"}
                      </div>
                      <div className="text-[11px] text-[var(--text-secondary)]">
                        {row.company_name ?? "(missing company)"} · {row.location ?? "Unspecified"} ·{" "}
                        {row.source_name}
                      </div>
                      {row.errors.length > 0 && (
                        <ul className="mt-1 space-y-0.5 text-[11px] text-[#754B39]">
                          {row.errors.map((err, i) => (
                            <li key={i}>
                              <strong>{err.field_name}:</strong> {err.problem}{" "}
                              <span className="text-[var(--text-secondary)]">
                                ({err.suggested_correction})
                              </span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {row.duplicate_candidates.length > 0 && (
                        <p className="mt-1 text-[11px] text-[#354C3C]">
                          {row.duplicate_candidates[0].match_reason}
                        </p>
                      )}
                    </td>
                    <td className="p-2 align-top space-y-1">
                      <StatusBadge
                        label={row.validation_status.replace("_", " ")}
                        tone={rowTone(row.validation_status)}
                      />
                      {row.outcome !== "pending" && (
                        <div className="text-[11px] text-[var(--text-secondary)]">
                          Outcome: <strong>{row.outcome}</strong>
                          {row.imported_job_id ? ` (Job #${row.imported_job_id})` : ""}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {batch.status === "previewed" && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="inline-flex items-center gap-1.5 text-xs text-[var(--text-secondary)]">
                <input
                  type="checkbox"
                  checked={allowDuplicates}
                  onChange={(e) => setAllowDuplicates(e.target.checked)}
                />
                Import potential duplicate rows anyway
              </label>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  disabled={committing}
                  onClick={() => void handleCommit("valid_only", true)}
                  className="inline-flex items-center gap-1 rounded border border-[#754B39]/40 px-3 py-1.5 text-xs text-[#754B39] hover:bg-[#754B39]/10"
                >
                  <XCircle className="h-3.5 w-3.5" />
                  Cancel Import
                </button>
                <button
                  type="button"
                  disabled={committing || selectedCount === 0}
                  onClick={() => void handleCommit("selected", false)}
                  className="rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] disabled:opacity-50"
                >
                  Import Selected ({selectedCount})
                </button>
                <button
                  type="button"
                  disabled={committing || (batch.valid_rows === 0 && !allowDuplicates)}
                  onClick={() => void handleCommit("valid_only", false)}
                  className="inline-flex items-center gap-1.5 rounded bg-[var(--accent-forest)] px-3.5 py-1.5 text-xs font-medium text-[#E9E2D0] disabled:opacity-50"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  {committing ? "Importing..." : "Import Valid Rows"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
