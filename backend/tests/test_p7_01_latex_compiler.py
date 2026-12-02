"""Tests for P7.01 Portable E: LaTeX Compiler Diagnostics, Security Quarantine & Baseline Verification."""

from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import BadRequestError
from app.db import DatabaseManager, apply_migrations
from app.main import create_app
from app.schemas.resumes import ResumeUploadRequest
from app.services import latex_compiler_service, resume_vault_service
from app.services.vault import WorkspaceVaultManager


def _build_minimal_pdf_bytes(text: str = "Candidate Baseline Python FastAPI") -> bytes:
    """Create a real, valid, pypdf-readable single-page Letter PDF in pure Python."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1", errors="replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode() + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


def _setup(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        tectonic_cache_dir=tmp_path / "e_cache_tectonic",
        latex_temp_dir=tmp_path / "e_latex_tmp",
        gemini_api_key="AIzaFakeSecretMustBeScrubbed123456",
        github_token="ghp_FakeTokenMustBeScrubbed123456",
    )
    settings.sqlite_db_path.parent.mkdir(parents=True, exist_ok=True)
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    vault.initialize_workspace()
    return db, vault, settings


def test_real_tectonic_binary_probe_and_honest_bundle_state(tmp_path: Path) -> None:
    """Verify real E:\\JobOS_Tools\\Tectonic\\tectonic.exe telemetry and clean C: drive isolation."""
    real_tec = Path(r"E:\JobOS_Tools\Tectonic\tectonic.exe")
    if not real_tec.is_file():
        return  # Guard gracefully if moved off host

    db, vault, settings = _setup(tmp_path)
    real_settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        tectonic_executable_path=real_tec,
        tectonic_cache_dir=Path(r"E:\JobOS_Cache\tectonic"),
        latex_temp_dir=Path(r"E:\JobOS_Cache\latex_tmp"),
    )
    probe = latex_compiler_service.probe_latex_compiler(real_settings, vault=vault)
    assert probe.compiler_kind == "tectonic"
    assert probe.executable_found is True
    assert probe.version and "0.17.0" in probe.version
    assert probe.executable_sha256
    assert probe.c_drive_clean is True
    assert probe.poppler_available is True
    assert (tmp_path / "vault_data" / "System" / "LaTeX" / "compiler_setup.json").is_file()

    # Running real binary when bundle cache isn't cached in sandbox fails honestly as bundle_unavailable
    if not probe.bundle_cached:
        run = latex_compiler_service.run_minimal_smoke_compile(db, vault, real_settings)
        assert run.status == "bundle_unavailable"
        assert run.error_code == "BUNDLE_NOT_CACHED"
        assert run.log_rel_path is not None


def test_security_scan_blocks_write18_absolute_input_and_traversal(tmp_path: Path) -> None:
    db, vault, settings = _setup(tmp_path)
    bad_dir = tmp_path / "bad_tex"
    bad_dir.mkdir()
    (bad_dir / "evil.tex").write_text(
        r"\documentclass{article}\begin{document}\immediate\write18{calc}\input{/etc/passwd}\includegraphics{../leak.png}\end{document}",
        encoding="utf-8",
    )

    called = False

    def _never_called(*_a, **_kw):
        nonlocal called
        called = True
        return subprocess.CompletedProcess([], 0, "", "")

    res = latex_compiler_service.compile_latex_isolated(
        db,
        vault,
        settings,
        source_dir=bad_dir,
        entry_tex_filename="evil.tex",
        command_runner=_never_called,
    )
    assert called is False
    assert res.status == "security_blocked"
    assert res.error_code == "TEX_SECURITY_BLOCKED"

    # Entry filename escaping source_dir raises cleanly
    try:
        latex_compiler_service.compile_latex_isolated(
            db, vault, settings, source_dir=bad_dir, entry_tex_filename="../escape.tex"
        )
        assert False, "Expected BadRequestError"
    except BadRequestError:
        pass


def test_isolated_compile_env_scrubbing_warnings_and_poppler_previews(tmp_path: Path) -> None:
    db, vault, settings = _setup(tmp_path)
    fake_tec = tmp_path / "tectonic.exe"
    fake_tec.write_bytes(b"MOCK_TECTONIC_BINARY")
    settings.tectonic_executable_path = fake_tec

    src_dir = tmp_path / "orig_src"
    src_dir.mkdir()
    tex_path = src_dir / "resume.tex"
    tex_content = "\\documentclass[letterpaper,11pt]{article}\n\\begin{document}\nCandidate Resume Content\n\\end{document}\n"
    tex_path.write_text(tex_content, encoding="utf-8")
    orig_sha = hashlib.sha256(tex_path.read_bytes()).hexdigest()

    captured: dict = {}

    def _mock_runner(cmd, **kwargs):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "Tectonic 0.17.0\n", "")
        captured["cmd"] = cmd
        captured["env"] = kwargs.get("env", {})
        captured["shell"] = kwargs.get("shell")
        captured["cwd"] = kwargs.get("cwd")
        out_idx = cmd.index("--outdir") + 1
        out_dir = Path(cmd[out_idx])
        (out_dir / "resume.pdf").write_bytes(_build_minimal_pdf_bytes("Candidate Resume Content Python FastAPI"))
        (out_dir / "resume.log").write_text("Overfull \\hbox (2.1pt too wide)\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "Compiled cleanly", "")

    run = latex_compiler_service.compile_latex_isolated(
        db,
        vault,
        settings,
        source_dir=src_dir,
        entry_tex_filename="resume.tex",
        run_kind="tailored_compile",
        save_output_rel_dir="System/LaTeX/TestOut",
        save_pdf_filename="compiled.pdf",
        save_preview_rel_dir="System/LaTeX/TestOut/previews",
        only_cached=True,
        command_runner=_mock_runner,
    )
    assert run.status == "succeeded"
    assert run.page_count == 1
    assert run.paper_size == "US Letter (612x792 pt)"
    assert "Candidate Resume Content" in (run.extracted_text_sample or "")
    assert "Overfull \\hbox (2.1pt too wide)" in run.warnings
    assert captured["shell"] is False
    assert "--untrusted" in captured["cmd"]
    assert "-C" in captured["cmd"]
    assert "--shell-escape" not in captured["cmd"]
    assert "GEMINI_API_KEY" not in captured["env"]
    assert "GITHUB_TOKEN" not in captured["env"]
    assert Path(captured["env"]["TECTONIC_CACHE_DIR"]) == settings.tectonic_cache_dir.resolve()
    assert str(src_dir) != str(captured["cwd"])  # Ran inside isolated copy!
    assert hashlib.sha256(tex_path.read_bytes()).hexdigest() == orig_sha


def test_unavailable_timeout_invalid_pdf_and_baseline_resume_flow(tmp_path: Path) -> None:
    db, vault, settings = _setup(tmp_path)
    src_dir = tmp_path / "src2"
    src_dir.mkdir()
    (src_dir / "doc.tex").write_text(r"\documentclass{article}\begin{document}Hi\end{document}", encoding="utf-8")

    # 1. Compiler missing
    settings_missing = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        tectonic_executable_path=tmp_path / "does_not_exist.exe",
        miktex_executable_path=tmp_path / "no_pdflatex.exe",
        tectonic_cache_dir=tmp_path / "c1",
        latex_temp_dir=tmp_path / "t1",
    )
    miss = latex_compiler_service.compile_latex_isolated(
        db,
        vault,
        settings_missing,
        source_dir=src_dir,
        entry_tex_filename="doc.tex",
        executable_finder=lambda _k: None,
    )
    assert miss.status == "compiler_unavailable"
    assert miss.error_code == "COMPILER_UNAVAILABLE"

    # 2. Timeout + Invalid PDF
    fake_tec = tmp_path / "tec_bin.exe"
    fake_tec.write_bytes(b"BIN")
    settings.tectonic_executable_path = fake_tec

    def _timeout_runner(cmd, **_kw):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "Tectonic 0.17.0", "")
        raise subprocess.TimeoutExpired(cmd, 10)

    to_res = latex_compiler_service.compile_latex_isolated(
        db, vault, settings, source_dir=src_dir, entry_tex_filename="doc.tex", command_runner=_timeout_runner
    )
    assert to_res.status == "timeout"

    def _bad_pdf_runner(cmd, **_kw):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "Tectonic 0.17.0", "")
        out_dir = Path(cmd[cmd.index("--outdir") + 1])
        (out_dir / "doc.pdf").write_bytes(b"NOT_A_VALID_PDF")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    bad_pdf = latex_compiler_service.compile_latex_isolated(
        db, vault, settings, source_dir=src_dir, entry_tex_filename="doc.tex", command_runner=_bad_pdf_runner
    )
    assert bad_pdf.status == "failed"
    assert bad_pdf.error_code == "INVALID_COMPILED_PDF"

    # 3. Baseline check when zero resumes uploaded -> awaiting_original_resume
    base_empty = latex_compiler_service.compile_original_resume_baseline(
        db, vault, settings, command_runner=_bad_pdf_runner
    )
    assert base_empty.original_resume_found is False
    assert base_empty.compiler_run.status == "awaiting_original_resume"

    # 4. Upload real .tex + .pdf pair into Career Vault -> compile isolated baseline cleanly!
    pdf_bytes = _build_minimal_pdf_bytes("Vansh Original Resume Python FastAPI SQL")
    tex_bytes = (
        "\\documentclass{article}\n\\begin{document}\n"
        "Vansh Original Resume Python FastAPI SQL\n\\end{document}\n"
    ).encode("utf-8")

    up_pdf = resume_vault_service.upload_original_resume(
        db,
        vault,
        ResumeUploadRequest(
            filename="Original.pdf",
            content_base64=base64.b64encode(pdf_bytes).decode(),
            file_kind="pdf",
        ),
    )
    up_tex = resume_vault_service.upload_original_resume(
        db,
        vault,
        ResumeUploadRequest(
            filename="Original.tex",
            content_base64=base64.b64encode(tex_bytes).decode(),
            file_kind="tex",
            pair_id=up_pdf.id,
        ),
    )
    assert up_tex.tex_document is not None

    def _ok_runner(cmd, **_kw):
        if "--version" in cmd:
            return subprocess.CompletedProcess(cmd, 0, "Tectonic 0.17.0", "")
        out_dir = Path(cmd[cmd.index("--outdir") + 1])
        stem = Path(cmd[-1]).stem
        (out_dir / f"{stem}.pdf").write_bytes(pdf_bytes)
        (out_dir / f"{stem}.log").write_text("", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    base_ok = latex_compiler_service.compile_original_resume_baseline(
        db, vault, settings, command_runner=_ok_runner
    )
    assert base_ok.original_resume_found is True
    assert base_ok.compiler_run.status == "succeeded"
    assert base_ok.original_source_unmodified is True
    assert base_ok.original_pdf_page_count == 1
    assert base_ok.compiled_pdf_page_count == 1
    assert (base_ok.text_overlap_ratio or 0.0) >= 0.9


def test_latex_compiler_api_endpoints(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        jobos_data_dir=tmp_path / "vault_data",
        jobos_env="test",
        tectonic_cache_dir=tmp_path / "c",
        latex_temp_dir=tmp_path / "t",
    )
    app = create_app(settings, enable_file_logging=False, init_db=True, init_vault=True)
    with TestClient(app) as client:
        st = client.get("/api/v1/resumes/compiler/status")
        assert st.status_code == 200
        assert st.json()["c_drive_clean"] is True

        base = client.post("/api/v1/resumes/compiler/baseline-original")
        assert base.status_code == 200
        assert base.json()["compiler_run"]["status"] == "awaiting_original_resume"

        runs = client.get("/api/v1/resumes/compiler/runs")
        assert runs.status_code == 200
        assert len(runs.json()) >= 1
