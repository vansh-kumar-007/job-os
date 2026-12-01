"""Tests for P1.04: Secure local file-system vault manager & path traversal protection."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.exceptions import BadRequestError, NotFoundError, PathSecurityError
from app.services.vault import (
    COMPANY_SUBDIRS,
    WorkspaceVaultManager,
    sanitize_filename,
    slugify_company_name,
)


def test_workspace_initialization_creates_clean_skeleton(tmp_path: Path) -> None:
    root = tmp_path / "JobOS_Data"
    vault = WorkspaceVaultManager(root)
    created = vault.initialize_workspace()

    assert "Companies" in created
    assert "Career_Vault/Master_Resume" in created
    assert "System/Backups" in created
    # No dummy company folders or dummy files should be created
    assert list((root / "Companies").iterdir()) == []
    assert vault.initialize_workspace() == []  # Idempotent


@pytest.mark.parametrize(
    "malicious_path",
    [
        "../outside.txt",
        "Companies/../../outside.txt",
        "Companies/Acme/../../../secret.txt",
        r"C:\Windows\System32\drivers\etc\hosts",
        r"\\server\share\file.txt",
        "bad\x00path.txt",
        "/etc/passwd",
    ],
)
def test_path_traversal_and_escape_attempts_blocked(tmp_path: Path, malicious_path: str) -> None:
    vault = WorkspaceVaultManager(tmp_path / "JobOS_Data")
    vault.initialize_workspace()

    with pytest.raises(PathSecurityError):
        vault.resolve_safe_path(malicious_path)


def test_filename_validation_rejects_reserved_and_unsafe_extensions() -> None:
    assert sanitize_filename("resume_v1.pdf") == "resume_v1.pdf"

    for bad_name in ("CON.pdf", "nul.txt", "LPT1.md", "bad/name.pdf", r"a\b.pdf", "x\x00.pdf", ".."):
        with pytest.raises(PathSecurityError):
            sanitize_filename(bad_name)

    for bad_ext in ("payload.exe", "script.ps1", "run.bat", "noext"):
        with pytest.raises(BadRequestError):
            sanitize_filename(bad_ext)


def test_company_workspace_on_demand_and_controlled_file_ops(tmp_path: Path) -> None:
    vault = WorkspaceVaultManager(tmp_path / "JobOS_Data", max_file_bytes=1024)
    vault.initialize_workspace()

    info = vault.ensure_company_workspace(
        "Acme AI Labs (India)",
        metadata={"careers_url": "https://acme.example/careers"},
    )
    assert info["slug"] == "Acme_AI_Labs_India"
    company_rel = Path(info["relative_dir"])
    for sub in COMPANY_SUBDIRS:
        assert (vault.resolve_safe_path(company_rel / sub)).is_dir()

    meta = json.loads(vault.read_text_file(company_rel / "company.json"))
    assert meta["name"] == "Acme AI Labs (India)"
    assert meta["careers_url"] == "https://acme.example/careers"

    written = vault.write_file_bytes(
        company_rel / "01_Job_Description",
        "jd_backend.md",
        b"# Backend Engineer\nPython + FastAPI\n",
    )
    assert written.is_file()
    entries = vault.list_directory(company_rel / "01_Job_Description")
    assert len(entries) == 1
    assert entries[0].name == "jd_backend.md"

    with pytest.raises(BadRequestError, match="exceeds limit"):
        vault.write_file_bytes(company_rel / "10_Notes", "huge.txt", b"a" * 2048)

    vault.delete_file(company_rel / "01_Job_Description" / "jd_backend.md")
    with pytest.raises(NotFoundError):
        vault.read_text_file(company_rel / "01_Job_Description" / "jd_backend.md")


def test_slugify_rejects_reserved_or_empty_company_names() -> None:
    assert slugify_company_name("  Razorpay Software Pvt. Ltd. ") == "Razorpay_Software_Pvt._Ltd"
    with pytest.raises(BadRequestError):
        slugify_company_name("CON")
    with pytest.raises(BadRequestError):
        slugify_company_name("///")
