"""Portable E:-drive LaTeX Compiler Service (Tectonic first-choice + MiKTeX Portable fallback) for P7.01."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
from typing import Any, Callable
import uuid

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.core.helpers import decode_json_list, utc_now_iso
from app.db import DatabaseManager
from app.schemas.latex_compiler import (
    BaselineResumeCompareResponse,
    CompilerKind,
    CompilerRunStatus,
    LatexCompilerRunResponse,
    LatexCompilerStatusResponse,
)
from app.services.resume_parser import (
    _run_pdftotext_fallback,
    find_poppler_binary,
    render_pdf_previews,
)
from app.services.vault import WorkspaceVaultManager

MAX_COMPILED_PDF_BYTES = 25 * 1024 * 1024
DEFAULT_COMPILE_TIMEOUT_SECONDS = 90

_APPROVED_BUILD_EXTENSIONS = frozenset(
    {".tex", ".cls", ".sty", ".bib", ".bst", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".txt"}
)
_SCAN_SOURCE_EXTENSIONS = frozenset({".tex", ".cls", ".sty"})

_TEX_SECURITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Shell escape primitive (\\write18)", re.compile(r"\\write18\b", re.I)),
    ("Explicit --shell-escape marker", re.compile(r"shell-escape", re.I)),
    ("TeX file write stream (\\openout)", re.compile(r"\\openout\b", re.I)),
    ("TeX file read stream (\\openin)", re.compile(r"\\openin\b", re.I)),
    ("Immediate TeX I/O (\\immediate\\write)", re.compile(r"\\immediate\s*\\write", re.I)),
    (
        "Absolute path reference in \\input/\\include/\\includegraphics",
        re.compile(r"\\(?:input|include|includegraphics)(?:\[[^\]]*\])?\s*\{\s*(?:/|[A-Za-z]:|\\\\)", re.I),
    ),
    (
        "Path traversal (..) in LaTeX asset reference",
        re.compile(r"\\(?:input|include|includegraphics|bibliography)(?:\[[^\]]*\])?\s*\{[^}]*\.\.[/\\][^}]*\}", re.I),
    ),
)

_ENV_SECRETS_TO_STRIP = (
    "GEMINI_API_KEY",
    "GITHUB_TOKEN",
    "HIMALAYAS_API_KEY",
    "THE_MUSE_API_KEY",
    "ADZUNA_APP_ID",
    "ADZUNA_APP_KEY",
)

CommandRunner = Callable[..., subprocess.CompletedProcess[str]]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def _detect_paper_size(width_pt: float, height_pt: float) -> str:
    if abs(width_pt - 612.0) <= 5.0 and abs(height_pt - 792.0) <= 5.0:
        return "US Letter (612x792 pt)"
    if abs(width_pt - 595.3) <= 5.0 and abs(height_pt - 841.9) <= 5.0:
        return "A4 (595x842 pt)"
    return f"Custom ({round(width_pt, 1)}x{round(height_pt, 1)} pt)"


def _parse_latex_warnings(log_text: str) -> list[str]:
    warnings: list[str] = []
    seen: set[str] = set()
    for line in log_text.splitlines():
        s = line.strip()
        if any(
            marker in s
            for marker in (
                "LaTeX Warning:",
                "Package ",
                "Overfull \\hbox",
                "Underfull \\hbox",
                "Missing character:",
                "Undefined control sequence",
                "! ",
            )
        ):
            short = s[:220]
            if short not in seen:
                seen.add(short)
                warnings.append(short)
            if len(warnings) >= 25:
                break
    return warnings


def _build_safe_compiler_env(settings: Settings, work_tmp_dir: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() not in _ENV_SECRETS_TO_STRIP}
    cache_dir = Path(settings.tectonic_cache_dir).expanduser().resolve(strict=False)
    tmp_dir = work_tmp_dir.expanduser().resolve(strict=False)
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    env["TECTONIC_CACHE_DIR"] = str(cache_dir)
    env["JOBOS_LATEX_CACHE_DIR"] = str(settings.jobos_latex_cache_dir or cache_dir)
    env["TMP"] = str(tmp_dir)
    env["TEMP"] = str(tmp_dir)
    env["TMPDIR"] = str(tmp_dir)
    return env


def discover_compilers(
    settings: Settings,
    *,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> tuple[CompilerKind, Path | None, Path | None]:
    """Locate Tectonic first (E:\\JobOS_Tools\\Tectonic\\tectonic.exe -> PATH), then MiKTeX Portable."""
    tec_candidates: list[Path] = []
    if settings.tectonic_executable_path:
        tec_candidates.append(Path(settings.tectonic_executable_path))
    which_tec = executable_finder("tectonic")
    if which_tec:
        tec_candidates.append(Path(which_tec))

    tec_path = next((p for p in tec_candidates if p.is_file()), None)

    mik_candidates: list[Path] = []
    if settings.miktex_executable_path:
        mik_candidates.append(Path(settings.miktex_executable_path))
    which_pdf = executable_finder("pdflatex")
    if which_pdf:
        mik_candidates.append(Path(which_pdf))
    mik_path = next((p for p in mik_candidates if p.is_file()), None)

    if tec_path is not None:
        return "tectonic", tec_path, mik_path
    if mik_path is not None:
        return "miktex_portable", mik_path, None
    return "unavailable", None, None


def inspect_tectonic_bundle_cache(cache_dir: Path) -> tuple[bool, int]:
    """Return (bundle_cached, total_bytes) strictly checking for non-empty bundle files."""
    if not cache_dir.is_dir():
        return False, 0
    total_bytes = 0
    has_bundle_blob = False
    for p in cache_dir.rglob("*"):
        if p.is_file():
            sz = p.stat().st_size
            total_bytes += sz
            if sz > 0 and ("formats" in p.parts or "bundles" in p.parts or p.suffix in {".fmt", ".gz", ".tar"}):
                has_bundle_blob = True
    return has_bundle_blob, total_bytes


def probe_latex_compiler(
    settings: Settings,
    *,
    vault: WorkspaceVaultManager | None = None,
    command_runner: CommandRunner = subprocess.run,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> LatexCompilerStatusResponse:
    """Check compiler availability, version, SHA-256, E: cache state & Poppler without bypassing security."""
    kind, exe_path, fallback_path = discover_compilers(settings, executable_finder=executable_finder)
    cache_dir = Path(settings.tectonic_cache_dir).expanduser().resolve(strict=False)
    tmp_dir = Path(settings.latex_temp_dir).expanduser().resolve(strict=False)
    logs_path = (settings.jobos_data_dir / "System" / "LaTeX").resolve(strict=False)

    version_str: str | None = None
    exe_sha: str | None = None

    if exe_path is not None and exe_path.is_file():
        exe_sha = _sha256_file(exe_path)
        try:
            proc = command_runner(
                [str(exe_path), "--version"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=_build_safe_compiler_env(settings, tmp_dir),
                timeout=10,
                shell=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                version_str = proc.stdout.strip().splitlines()[0][:120]
        except Exception:
            version_str = None

    bundle_cached, bundle_bytes = inspect_tectonic_bundle_cache(cache_dir)
    poppler_exe = find_poppler_binary("pdftoppm")
    c_tectonic_dir = Path.home() / "AppData" / "Local" / "Tectonic"
    c_clean = not c_tectonic_dir.exists()

    ready_offline = bool(exe_path is not None and (kind == "miktex_portable" or bundle_cached))
    notice: str | None = None
    if kind == "unavailable":
        notice = (
            "No portable LaTeX compiler found at E:\\JobOS_Tools\\Tectonic\\tectonic.exe or MiKTeX Portable."
        )
    elif kind == "tectonic" and not bundle_cached:
        notice = (
            "Tectonic 0.17.0 executable is verified on E:, but its TeXLive bundle cache at "
            f"{cache_dir} is empty (the sandbox proxy/TLS environment blocked Tectonic's initial relay fetch). "
            "Run one non-sandboxed warm-up compile in PowerShell with $env:TECTONIC_CACHE_DIR set to cache packages on E:, "
            "or attach MiKTeX Portable under E:\\JobOS_Tools\\MiKTeXPortable\\."
        )

    status_obj = LatexCompilerStatusResponse(
        compiler_kind=kind,
        executable_found=exe_path is not None,
        executable_path=str(exe_path) if exe_path else None,
        executable_sha256=exe_sha,
        version=version_str,
        fallback_available=fallback_path is not None,
        fallback_path=str(fallback_path) if fallback_path else None,
        tectonic_cache_dir=str(cache_dir),
        latex_temp_dir=str(tmp_dir),
        logs_dir=str(logs_path),
        bundle_cached=bundle_cached,
        bundle_cache_bytes=bundle_bytes,
        c_drive_clean=c_clean,
        poppler_available=poppler_exe is not None,
        poppler_pdftoppm_path=poppler_exe,
        ready_for_offline_compile=ready_offline,
        manual_prerequisite_notice=notice,
        checked_at=utc_now_iso(),
    )

    if vault is not None:
        vault.ensure_dir("System/LaTeX")
        vault.write_file_bytes(
            "System/LaTeX",
            "compiler_setup.json",
            (json.dumps(status_obj.model_dump(), indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
    return status_obj


def scan_tex_security(source_dir: Path) -> list[str]:
    """Inspect .tex/.cls/.sty files inside source_dir for unsafe TeX primitives, traversal & symlinks."""
    resolved_root = source_dir.expanduser().resolve(strict=False)
    violations: list[str] = []
    if not resolved_root.is_dir():
        return ["Source directory does not exist."]

    for item in sorted(resolved_root.rglob("*"), key=lambda p: str(p).lower()):
        resolved_item = item.resolve(strict=False)
        try:
            resolved_item.relative_to(resolved_root)
        except ValueError:
            violations.append(f"Escaping symlink/path outside workspace detected: {item.name}")
            continue
        if item.is_file() and item.suffix.lower() in _SCAN_SOURCE_EXTENSIONS:
            try:
                content = item.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                violations.append(f"Unreadable source file {item.name}: {exc}")
                continue
            for label, pat in _TEX_SECURITY_PATTERNS:
                if pat.search(content):
                    violations.append(f"{item.name}: {label}")
    return violations


def _copy_isolated_source_tree(source_dir: Path, dest_dir: Path) -> None:
    resolved_src = source_dir.expanduser().resolve(strict=False)
    dest_dir.mkdir(parents=True, exist_ok=True)
    for item in resolved_src.rglob("*"):
        if not item.is_file():
            continue
        resolved_item = item.resolve(strict=False)
        try:
            rel = resolved_item.relative_to(resolved_src)
        except ValueError:
            continue
        if item.suffix.lower() not in _APPROVED_BUILD_EXTENSIONS:
            continue
        target = dest_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(resolved_item, target)


def _record_compiler_run(
    db: DatabaseManager,
    *,
    compiler_kind: CompilerKind,
    compiler_version: str | None,
    executable_path: str | None,
    executable_sha256: str | None,
    run_kind: str,
    source_resume_doc_id: int | None,
    source_tex_sha256: str | None,
    status: CompilerRunStatus,
    output_pdf_rel_path: str | None = None,
    output_pdf_sha256: str | None = None,
    output_pdf_bytes: int | None = None,
    page_count: int | None = None,
    paper_size: str | None = None,
    page_dimensions: str | None = None,
    extracted_text_sample: str | None = None,
    preview_rel_paths: list[str] | None = None,
    log_rel_path: str | None = None,
    warnings: list[str] | None = None,
    error_code: str | None = None,
    error_summary: str | None = None,
    duration_ms: int | None = None,
) -> LatexCompilerRunResponse:
    now = utc_now_iso()
    with db.transaction() as conn:
        cur = conn.execute(
            """
            INSERT INTO latex_compiler_runs (
                compiler_kind, compiler_version, executable_path, executable_sha256,
                run_kind, source_resume_doc_id, source_tex_sha256, status,
                output_pdf_rel_path, output_pdf_sha256, output_pdf_bytes,
                page_count, paper_size, page_dimensions, extracted_text_sample,
                preview_rel_paths_json, log_rel_path, warnings_json,
                error_code, error_summary, duration_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                compiler_kind,
                compiler_version,
                executable_path,
                executable_sha256,
                run_kind,
                source_resume_doc_id,
                source_tex_sha256,
                status,
                output_pdf_rel_path,
                output_pdf_sha256,
                output_pdf_bytes,
                page_count,
                paper_size,
                page_dimensions,
                extracted_text_sample,
                json.dumps(preview_rel_paths or []),
                log_rel_path,
                json.dumps(warnings or []),
                error_code,
                error_summary,
                duration_ms,
                now,
            ),
        )
        run_id = int(cur.lastrowid)
    return get_compiler_run(db, run_id)


def _row_to_run(row: sqlite3.Row) -> LatexCompilerRunResponse:
    return LatexCompilerRunResponse(
        id=row["id"],
        compiler_kind=row["compiler_kind"],
        compiler_version=row["compiler_version"],
        executable_path=row["executable_path"],
        executable_sha256=row["executable_sha256"],
        run_kind=row["run_kind"],
        source_resume_doc_id=row["source_resume_doc_id"],
        source_tex_sha256=row["source_tex_sha256"],
        status=row["status"],
        output_pdf_rel_path=row["output_pdf_rel_path"],
        output_pdf_sha256=row["output_pdf_sha256"],
        output_pdf_bytes=row["output_pdf_bytes"],
        page_count=row["page_count"],
        paper_size=row["paper_size"],
        page_dimensions=row["page_dimensions"],
        extracted_text_sample=row["extracted_text_sample"],
        preview_rel_paths=decode_json_list(row["preview_rel_paths_json"]),
        log_rel_path=row["log_rel_path"],
        warnings=decode_json_list(row["warnings_json"]),
        error_code=row["error_code"],
        error_summary=row["error_summary"],
        duration_ms=row["duration_ms"],
        created_at=row["created_at"],
    )


def get_compiler_run(db: DatabaseManager, run_id: int) -> LatexCompilerRunResponse:
    with db.connection() as conn:
        row = conn.execute("SELECT * FROM latex_compiler_runs WHERE id = ?;", (run_id,)).fetchone()
    if row is None:
        raise BadRequestError(f"LaTeX compiler run {run_id} was not found.")
    return _row_to_run(row)


def list_compiler_runs(db: DatabaseManager, *, limit: int = 20) -> list[LatexCompilerRunResponse]:
    with db.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM latex_compiler_runs ORDER BY id DESC LIMIT ?;", (limit,)
        ).fetchall()
    return [_row_to_run(r) for r in rows]


def compile_latex_isolated(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    *,
    source_dir: Path,
    entry_tex_filename: str,
    run_kind: str = "tailored_compile",
    source_resume_doc_id: int | None = None,
    save_output_rel_dir: str | None = None,
    save_pdf_filename: str | None = None,
    save_preview_rel_dir: str | None = None,
    only_cached: bool = False,
    timeout_seconds: int = DEFAULT_COMPILE_TIMEOUT_SECONDS,
    command_runner: CommandRunner = subprocess.run,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> LatexCompilerRunResponse:
    """Compile an untrusted LaTeX tree strictly inside an isolated E: workspace without modifying sources."""
    resolved_src = source_dir.expanduser().resolve(strict=False)
    entry_path = (resolved_src / entry_tex_filename).resolve(strict=False)
    try:
        entry_path.relative_to(resolved_src)
    except ValueError as exc:
        raise BadRequestError("Entry .tex filename escapes source directory.") from exc
    if not entry_path.is_file():
        raise BadRequestError(f"Missing entry LaTeX file: {entry_tex_filename}")

    src_sha_before = _sha256_file(entry_path)

    # 1. Untrusted TeX static security scan BEFORE probing/running any compiler subprocess
    sec_issues = scan_tex_security(resolved_src)
    if sec_issues:
        kind, exe_p, _ = discover_compilers(settings, executable_finder=executable_finder)
        return _record_compiler_run(
            db,
            compiler_kind=kind,
            compiler_version=None,
            executable_path=str(exe_p) if exe_p else None,
            executable_sha256=_sha256_file(exe_p) if exe_p and exe_p.is_file() else None,
            run_kind=run_kind,
            source_resume_doc_id=source_resume_doc_id,
            source_tex_sha256=src_sha_before,
            status="security_blocked",
            error_code="TEX_SECURITY_BLOCKED",
            error_summary="Blocked unsafe LaTeX construct(s): " + "; ".join(sec_issues[:5]),
            warnings=sec_issues,
            duration_ms=0,
        )

    status_probe = probe_latex_compiler(
        settings, vault=vault, command_runner=command_runner, executable_finder=executable_finder
    )

    if status_probe.compiler_kind == "unavailable" or not status_probe.executable_path:
        return _record_compiler_run(
            db,
            compiler_kind="unavailable",
            compiler_version=None,
            executable_path=None,
            executable_sha256=None,
            run_kind=run_kind,
            source_resume_doc_id=source_resume_doc_id,
            source_tex_sha256=src_sha_before,
            status="compiler_unavailable",
            error_code="COMPILER_UNAVAILABLE",
            error_summary=status_probe.manual_prerequisite_notice or "Portable LaTeX compiler not installed.",
            duration_ms=0,
        )

    # 2. Check temp disk headroom before compiling
    tmp_root = Path(settings.latex_temp_dir).expanduser().resolve(strict=False)
    tmp_root.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(tmp_root).free / (1024**3)
    if free_gb < 0.2:
        return _record_compiler_run(
            db,
            compiler_kind=status_probe.compiler_kind,
            compiler_version=status_probe.version,
            executable_path=status_probe.executable_path,
            executable_sha256=status_probe.executable_sha256,
            run_kind=run_kind,
            source_resume_doc_id=source_resume_doc_id,
            source_tex_sha256=src_sha_before,
            status="failed",
            error_code="INSUFFICIENT_DISK",
            error_summary=f"Insufficient free space at {tmp_root} ({free_gb:.2f} GB < 0.20 GB).",
            duration_ms=0,
        )

    # 3. Prepare isolated working build directory on E: (never touches source_dir!)
    work_root = tmp_root / f"build_{uuid.uuid4().hex[:12]}"
    work_src = work_root / "src"
    work_out = work_root / "out"
    work_tmp = work_root / "tmp"
    work_out.mkdir(parents=True, exist_ok=True)
    work_tmp.mkdir(parents=True, exist_ok=True)

    try:
        _copy_isolated_source_tree(resolved_src, work_src)
        work_entry = work_src / entry_path.relative_to(resolved_src)
        safe_env = _build_safe_compiler_env(settings, work_tmp)

        if status_probe.compiler_kind == "tectonic":
            cmd = [
                status_probe.executable_path,
                "-X",
                "compile",
                "--untrusted",
                "--keep-logs",
                "--outdir",
                str(work_out),
            ]
            if only_cached:
                cmd.append("-C")
            cmd.append(str(work_entry))
        else:
            # MiKTeX Portable fallback strictly with -no-shell-escape and -interaction=nonstopmode
            cmd = [
                status_probe.executable_path,
                "-no-shell-escape",
                "-interaction=nonstopmode",
                "-halt-on-error",
                f"-output-directory={work_out}",
                str(work_entry),
            ]

        t0 = time.perf_counter()
        try:
            proc = command_runner(
                cmd,
                cwd=str(work_src),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=safe_env,
                timeout=timeout_seconds,
                shell=False,
            )
        except subprocess.TimeoutExpired:
            dur_ms = int((time.perf_counter() - t0) * 1000)
            return _record_compiler_run(
                db,
                compiler_kind=status_probe.compiler_kind,
                compiler_version=status_probe.version,
                executable_path=status_probe.executable_path,
                executable_sha256=status_probe.executable_sha256,
                run_kind=run_kind,
                source_resume_doc_id=source_resume_doc_id,
                source_tex_sha256=src_sha_before,
                status="timeout",
                error_code="COMPILE_TIMEOUT",
                error_summary=f"LaTeX compiler timed out after {timeout_seconds}s.",
                duration_ms=dur_ms,
            )

        dur_ms = max(1, int((time.perf_counter() - t0) * 1000))
        stem = entry_path.stem
        work_pdf = work_out / f"{stem}.pdf"
        work_log = work_out / f"{stem}.log"

        combined_log = (
            (work_log.read_text(encoding="utf-8", errors="replace") if work_log.is_file() else "")
            + "\n--- STDOUT ---\n"
            + (proc.stdout or "")
            + "\n--- STDERR ---\n"
            + (proc.stderr or "")
        ).strip()
        warnings = _parse_latex_warnings(combined_log)

        log_rel_path: str | None = None
        if vault is not None:
            log_dir = save_output_rel_dir or "System/LaTeX"
            log_name = f"compile_{run_kind}_{uuid.uuid4().hex[:8]}.log"
            vault.write_file_bytes(log_dir, log_name, combined_log.encode("utf-8", errors="replace"))
            log_rel_path = f"{log_dir}/{log_name}"

        low_err = (proc.stderr or "").lower() + "\n" + (proc.stdout or "").lower()
        if "bundle isn't cached" in low_err or "couldn't get it from the internet" in low_err:
            return _record_compiler_run(
                db,
                compiler_kind=status_probe.compiler_kind,
                compiler_version=status_probe.version,
                executable_path=status_probe.executable_path,
                executable_sha256=status_probe.executable_sha256,
                run_kind=run_kind,
                source_resume_doc_id=source_resume_doc_id,
                source_tex_sha256=src_sha_before,
                status="bundle_unavailable",
                log_rel_path=log_rel_path,
                warnings=warnings,
                error_code="BUNDLE_NOT_CACHED",
                error_summary=(
                    "Tectonic bundle is not cached in E:\\JobOS_Cache\\tectonic and network/TLS blocked online download."
                ),
                duration_ms=dur_ms,
            )

        if proc.returncode != 0 or not work_pdf.is_file():
            err_lines = [w for w in warnings if w.startswith("! ") or "Fatal error" in w]
            return _record_compiler_run(
                db,
                compiler_kind=status_probe.compiler_kind,
                compiler_version=status_probe.version,
                executable_path=status_probe.executable_path,
                executable_sha256=status_probe.executable_sha256,
                run_kind=run_kind,
                source_resume_doc_id=source_resume_doc_id,
                source_tex_sha256=src_sha_before,
                status="failed",
                log_rel_path=log_rel_path,
                warnings=warnings,
                error_code="LATEX_COMPILE_FAILED",
                error_summary="; ".join(err_lines[:3]) or (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()[:300],
                duration_ms=dur_ms,
            )

        pdf_bytes = work_pdf.read_bytes()
        if len(pdf_bytes) == 0 or len(pdf_bytes) > MAX_COMPILED_PDF_BYTES or not pdf_bytes.lstrip()[:16].startswith(b"%PDF-"):
            return _record_compiler_run(
                db,
                compiler_kind=status_probe.compiler_kind,
                compiler_version=status_probe.version,
                executable_path=status_probe.executable_path,
                executable_sha256=status_probe.executable_sha256,
                run_kind=run_kind,
                source_resume_doc_id=source_resume_doc_id,
                source_tex_sha256=src_sha_before,
                status="failed",
                log_rel_path=log_rel_path,
                warnings=warnings,
                error_code="INVALID_COMPILED_PDF",
                error_summary="Compiled PDF was empty, oversized (>25 MiB), or lacked %PDF- header.",
                duration_ms=dur_ms,
            )

        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            page_count = len(reader.pages)
            if page_count == 0:
                raise ValueError("Zero pages in compiled PDF.")
            mb = reader.pages[0].mediabox
            w_pt = float(mb.width)
            h_pt = float(mb.height)
            paper_size = _detect_paper_size(w_pt, h_pt)
            page_dims = f"{round(w_pt, 1)}x{round(h_pt, 1)} pt"
            extracted_text = "\n".join((p.extract_text() or "") for p in reader.pages).strip()
            if not extracted_text:
                extracted_text = _run_pdftotext_fallback(work_pdf) or ""
        except (PdfReadError, Exception) as exc:
            return _record_compiler_run(
                db,
                compiler_kind=status_probe.compiler_kind,
                compiler_version=status_probe.version,
                executable_path=status_probe.executable_path,
                executable_sha256=status_probe.executable_sha256,
                run_kind=run_kind,
                source_resume_doc_id=source_resume_doc_id,
                source_tex_sha256=src_sha_before,
                status="failed",
                log_rel_path=log_rel_path,
                warnings=warnings,
                error_code="UNREADABLE_PDF",
                error_summary=f"Compiled PDF failed validation: {exc}",
                duration_ms=dur_ms,
            )

        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()
        output_pdf_rel_path: str | None = None
        preview_rel_paths: list[str] = []

        if vault is not None:
            out_dir_rel = save_output_rel_dir or "System/LaTeX"
            out_fname = save_pdf_filename or f"{stem}_{uuid.uuid4().hex[:8]}.pdf"
            saved_pdf_path = vault.write_file_bytes(out_dir_rel, out_fname, pdf_bytes)
            output_pdf_rel_path = f"{out_dir_rel}/{out_fname}"

            if save_preview_rel_dir:
                prev_abs = vault.ensure_dir(save_preview_rel_dir)
                rendered_imgs, _msg = render_pdf_previews(saved_pdf_path, prev_abs)
                preview_rel_paths = [
                    p.resolve(strict=False).relative_to(vault.root_dir).as_posix()
                    for p in rendered_imgs
                ]

        # Strict verification that original source remained immutable
        src_sha_after = _sha256_file(entry_path)
        assert src_sha_before == src_sha_after, "Source TeX checksum modified unexpectedly!"

        return _record_compiler_run(
            db,
            compiler_kind=status_probe.compiler_kind,
            compiler_version=status_probe.version,
            executable_path=status_probe.executable_path,
            executable_sha256=status_probe.executable_sha256,
            run_kind=run_kind,
            source_resume_doc_id=source_resume_doc_id,
            source_tex_sha256=src_sha_before,
            status="succeeded",
            output_pdf_rel_path=output_pdf_rel_path,
            output_pdf_sha256=pdf_sha,
            output_pdf_bytes=len(pdf_bytes),
            page_count=page_count,
            paper_size=paper_size,
            page_dimensions=page_dims,
            extracted_text_sample=extracted_text[:4000] if extracted_text else None,
            preview_rel_paths=preview_rel_paths,
            log_rel_path=log_rel_path,
            warnings=warnings,
            duration_ms=dur_ms,
        )
    finally:
        shutil.rmtree(work_root, ignore_errors=True)


def run_minimal_smoke_compile(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    *,
    command_runner: CommandRunner = subprocess.run,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> LatexCompilerRunResponse:
    """Compile a minimal clean standalone LaTeX smoke document inside isolated E: build space."""
    tmp_root = Path(settings.latex_temp_dir).expanduser().resolve(strict=False)
    smoke_src = tmp_root / f"smoke_src_{uuid.uuid4().hex[:8]}"
    smoke_src.mkdir(parents=True, exist_ok=True)
    try:
        (smoke_src / "smoke.tex").write_text(
            "\\documentclass[11pt]{article}\n"
            "\\begin{document}\n"
            "JOB OS Portable LaTeX Compiler Verification.\n"
            "\\end{document}\n",
            encoding="utf-8",
        )
        return compile_latex_isolated(
            db,
            vault,
            settings,
            source_dir=smoke_src,
            entry_tex_filename="smoke.tex",
            run_kind="minimal_smoke",
            save_output_rel_dir="System/LaTeX",
            save_pdf_filename="smoke_latest.pdf",
            command_runner=command_runner,
            executable_finder=executable_finder,
        )
    finally:
        shutil.rmtree(smoke_src, ignore_errors=True)


def compile_original_resume_baseline(
    db: DatabaseManager,
    vault: WorkspaceVaultManager | None,
    settings: Settings,
    *,
    command_runner: CommandRunner = subprocess.run,
    executable_finder: Callable[[str], str | None] = shutil.which,
) -> BaselineResumeCompareResponse:
    """Locate original uploaded .tex resume in Career_Vault, compile an isolated copy, and compare against original PDF."""
    if vault is None:
        raise BadRequestError("WorkspaceVaultManager is required for resume baseline verification.")

    with db.connection() as conn:
        tex_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE file_kind = 'tex' ORDER BY version_number DESC, id DESC LIMIT 1;"
        ).fetchone()
        pdf_doc = conn.execute(
            "SELECT * FROM resume_documents WHERE file_kind = 'pdf' ORDER BY version_number DESC, id DESC LIMIT 1;"
        ).fetchone()

    if tex_doc is None:
        probe = probe_latex_compiler(settings, vault=vault, command_runner=command_runner, executable_finder=executable_finder)
        run = _record_compiler_run(
            db,
            compiler_kind=probe.compiler_kind,
            compiler_version=probe.version,
            executable_path=probe.executable_path,
            executable_sha256=probe.executable_sha256,
            run_kind="original_resume_baseline",
            source_resume_doc_id=None,
            source_tex_sha256=None,
            status="awaiting_original_resume",
            error_code="ORIGINAL_TEX_MISSING",
            error_summary="No original .tex resume has been uploaded to Career Vault yet. Upload your .tex (and .pdf) in Resume Vault first.",
            duration_ms=0,
        )
        return BaselineResumeCompareResponse(
            compiler_run=run,
            original_resume_found=False,
            original_pdf_doc_id=int(pdf_doc["id"]) if pdf_doc else None,
            original_pdf_sha256=pdf_doc["sha256_checksum"] if pdf_doc else None,
            original_pdf_page_count=pdf_doc["page_count"] if pdf_doc else None,
            notes=run.error_summary,
        )

    orig_tex_path = vault.resolve_safe_path(tex_doc["stored_rel_path"])
    if not orig_tex_path.is_file():
        raise BadRequestError(
            f"Original .tex resume file missing on disk at {tex_doc['stored_rel_path']}."
        )
    orig_tex_sha_before = _sha256_file(orig_tex_path)
    run = compile_latex_isolated(
        db,
        vault,
        settings,
        source_dir=orig_tex_path.parent,
        entry_tex_filename=orig_tex_path.name,
        run_kind="original_resume_baseline",
        source_resume_doc_id=int(tex_doc["id"]),
        save_output_rel_dir="System/LaTeX/Baseline",
        save_pdf_filename=f"baseline_v{tex_doc['version_number']}.pdf",
        save_preview_rel_dir=f"System/LaTeX/Baseline/previews_v{tex_doc['version_number']}",
        command_runner=command_runner,
        executable_finder=executable_finder,
    )
    orig_tex_sha_after = _sha256_file(orig_tex_path)

    overlap_ratio: float | None = None
    if pdf_doc is not None and run.status == "succeeded" and run.extracted_text_sample:
        orig_text_rel = pdf_doc["extracted_text_rel_path"]
        orig_text = vault.read_text_file(orig_text_rel) if orig_text_rel else ""
        t_orig = set(re.findall(r"[a-zA-Z0-9]+", orig_text.lower()))
        t_comp = set(re.findall(r"[a-zA-Z0-9]+", run.extracted_text_sample.lower()))
        if t_orig:
            overlap_ratio = round(len(t_orig & t_comp) / len(t_orig), 3)

    return BaselineResumeCompareResponse(
        compiler_run=run,
        original_resume_found=True,
        original_tex_doc_id=int(tex_doc["id"]),
        original_pdf_doc_id=int(pdf_doc["id"]) if pdf_doc else None,
        original_tex_sha256=tex_doc["sha256_checksum"],
        original_pdf_sha256=pdf_doc["sha256_checksum"] if pdf_doc else None,
        original_pdf_page_count=pdf_doc["page_count"] if pdf_doc else None,
        compiled_pdf_page_count=run.page_count,
        text_overlap_ratio=overlap_ratio,
        original_source_unmodified=(orig_tex_sha_before == orig_tex_sha_after == tex_doc["sha256_checksum"]),
        notes=run.error_summary or (
            f"Baseline compiled in {run.duration_ms}ms ({run.page_count} page(s), {run.paper_size})."
            if run.status == "succeeded"
            else None
        ),
    )
