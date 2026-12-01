"""Secure local file-system vault manager confined to JOBOS_DATA_DIR."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.exceptions import BadRequestError, NotFoundError, PathSecurityError

CORE_WORKSPACE_DIRS: tuple[str, ...] = (
    "Companies",
    "Career_Vault",
    "Career_Vault/Master_Resume",
    "Career_Vault/Resume_Versions",
    "Career_Vault/Cover_Letters",
    "Career_Vault/Certificates",
    "Career_Vault/Academic_Documents",
    "Career_Vault/Portfolio",
    "Career_Vault/GitHub_Projects",
    "Skills",
    "Skills/Learning_Roadmap",
    "Skills/Assessments",
    "Skills/Evidence",
    "Applications",
    "Applications/Application_History",
    "Applications/Follow_ups",
    "Applications/Rejections",
    "Interview_Records",
    "Interview_Records/Mock_Interviews",
    "Interview_Records/Real_Interviews",
    "Interview_Records/Questions",
    "Interview_Records/Feedback",
    "Certifications",
    "Analytics",
    "System",
    "System/Agent_Logs",
    "System/Settings",
    "System/Backups",
    "System/Prompts",
)

COMPANY_SUBDIRS: tuple[str, ...] = (
    "00_Company_Intelligence",
    "01_Job_Description",
    "02_Resume",
    "03_Cover_Letter",
    "04_Requirements",
    "05_Preparation",
    "06_Resources",
    "07_Application",
    "08_Interview",
    "09_Contacts",
    "10_Notes",
)

CAREER_VAULT_SECTIONS: frozenset[str] = frozenset(
    {
        "Master_Resume",
        "Resume_Versions",
        "Cover_Letters",
        "Certificates",
        "Academic_Documents",
        "Portfolio",
        "GitHub_Projects",
    }
)

ALLOWED_FILE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pdf",
        ".tex",
        ".md",
        ".txt",
        ".csv",
        ".json",
        ".png",
        ".jpg",
        ".jpeg",
        ".webp",
        ".log",
        ".zip",
        ".sha256",
    }
)

_WINDOWS_RESERVED_STEMS: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_SLUG_DISALLOWED = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class VaultEntry:
    name: str
    relative_path: str
    is_dir: bool
    size_bytes: int
    modified_at: str


def sanitize_filename(raw_name: str, *, allowed_extensions: frozenset[str] | None = None) -> str:
    """Validate and normalize a single filename component against Windows/POSIX hazards."""
    if not raw_name or "\x00" in raw_name:
        raise PathSecurityError("Filename cannot be empty or contain null bytes.")
    cleaned = raw_name.strip().rstrip(". ")
    if not cleaned or cleaned in {".", ".."}:
        raise PathSecurityError("Invalid filename.")
    if "/" in cleaned or "\\" in cleaned or _INVALID_FILENAME_CHARS.search(cleaned):
        raise PathSecurityError(f"Filename contains disallowed characters: {raw_name!r}")

    stem = Path(cleaned).stem.upper()
    if stem in _WINDOWS_RESERVED_STEMS:
        raise PathSecurityError(f"Filename uses a reserved OS device name: {raw_name!r}")

    ext = Path(cleaned).suffix.lower()
    allowed = allowed_extensions if allowed_extensions is not None else ALLOWED_FILE_EXTENSIONS
    if ext not in allowed:
        raise BadRequestError(
            f"Unsupported or disallowed file extension: {ext or '<none>'}",
            details={"allowed_extensions": sorted(allowed)},
        )
    return cleaned


def slugify_company_name(company_name: str) -> str:
    """Convert a company display name into a deterministic safe folder slug."""
    raw = (company_name or "").strip()
    if not raw or "\x00" in raw:
        raise BadRequestError("Company name must be a non-empty string.")
    slug = _SLUG_DISALLOWED.sub("_", raw).strip("._-")
    if not slug or slug.upper() in _WINDOWS_RESERVED_STEMS or slug in {".", ".."}:
        raise BadRequestError(f"Company name cannot produce a safe folder slug: {company_name!r}")
    return slug[:80]


class WorkspaceVaultManager:
    """Manages all file-system operations strictly confined within JOBOS_DATA_DIR."""

    def __init__(self, root_dir: Path, *, max_file_bytes: int = 25 * 1024 * 1024) -> None:
        self.root_dir = root_dir.expanduser().resolve(strict=False)
        self.max_file_bytes = max_file_bytes

    def resolve_safe_path(self, relative_path: str | Path = ".") -> Path:
        """Normalize and verify a relative path stays strictly inside JOBOS_DATA_DIR."""
        raw_str = str(relative_path)
        if "\x00" in raw_str:
            raise PathSecurityError("Path contains null byte.")
        if raw_str.startswith("\\\\") or raw_str.startswith("//"):
            raise PathSecurityError("UNC network paths are forbidden.")

        candidate_input = Path(raw_str)
        if candidate_input.is_absolute() or candidate_input.drive:
            raise PathSecurityError("Absolute or cross-drive paths are forbidden inside vault.")

        resolved = (self.root_dir / candidate_input).resolve(strict=False)
        try:
            resolved.relative_to(self.root_dir)
        except ValueError as exc:
            raise PathSecurityError(
                "Path traversal attempt outside JOBOS_DATA_DIR rejected.",
                details={"requested": raw_str},
            ) from exc
        return resolved

    def initialize_workspace(self) -> list[str]:
        """Create the top-level JOBOS_DATA_DIR skeleton without dummy files."""
        self.root_dir.mkdir(parents=True, exist_ok=True)
        created: list[str] = []
        for rel in CORE_WORKSPACE_DIRS:
            target = self.resolve_safe_path(rel)
            if not target.exists():
                target.mkdir(parents=True, exist_ok=True)
                created.append(rel)
        return created

    def ensure_dir(self, relative_dir: str | Path) -> Path:
        """Safely ensure a directory exists within the workspace."""
        target = self.resolve_safe_path(relative_dir)
        target.mkdir(parents=True, exist_ok=True)
        return target

    def career_vault_dir(self, section: str) -> Path:
        """Return and ensure a specific Career_Vault section directory."""
        if section not in CAREER_VAULT_SECTIONS:
            raise BadRequestError(
                f"Unknown Career Vault section: {section!r}",
                details={"valid_sections": sorted(CAREER_VAULT_SECTIONS)},
            )
        return self.ensure_dir(Path("Career_Vault") / section)

    def ensure_company_workspace(
        self,
        company_name: str,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a dedicated Companies/<Slug>/ folder tree and company.json on demand."""
        slug = slugify_company_name(company_name)
        company_rel = Path("Companies") / slug
        company_root = self.ensure_dir(company_rel)
        for sub in COMPANY_SUBDIRS:
            self.ensure_dir(company_rel / sub)

        meta_path = self.resolve_safe_path(company_rel / "company.json")
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "name": company_name.strip(),
            "slug": slug,
            "updated_at": now_iso,
            **(metadata or {}),
        }
        if meta_path.is_file():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and "created_at" in existing:
                    payload.setdefault("created_at", existing["created_at"])
            except (OSError, json.JSONDecodeError):
                pass
        payload.setdefault("created_at", now_iso)
        self._atomic_write_bytes(
            meta_path,
            (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )
        return {
            "slug": slug,
            "workspace_dir": str(company_root),
            "relative_dir": company_rel.as_posix(),
            "company_json_path": str(meta_path),
        }

    def list_directory(self, relative_dir: str | Path = ".") -> list[VaultEntry]:
        """List direct children of a confined workspace directory."""
        target = self.resolve_safe_path(relative_dir)
        if not target.exists():
            raise NotFoundError(f"Directory not found in workspace: {relative_dir}")
        if not target.is_dir():
            raise BadRequestError(f"Target is not a directory: {relative_dir}")

        entries: list[VaultEntry] = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            resolved_child = child.resolve(strict=False)
            try:
                rel = resolved_child.relative_to(self.root_dir).as_posix()
            except ValueError as exc:
                raise PathSecurityError(
                    "Directory entry resolves outside JOBOS_DATA_DIR."
                ) from exc
            stat = resolved_child.stat()
            entries.append(
                VaultEntry(
                    name=resolved_child.name,
                    relative_path=rel,
                    is_dir=resolved_child.is_dir(),
                    size_bytes=0 if resolved_child.is_dir() else int(stat.st_size),
                    modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
                )
            )
        return entries

    def write_file_bytes(
        self,
        relative_dir: str | Path,
        filename: str,
        content: bytes,
        *,
        allowed_extensions: frozenset[str] | None = None,
    ) -> Path:
        """Safely validate filename, extension, size, and write bytes atomically inside vault."""
        safe_name = sanitize_filename(filename, allowed_extensions=allowed_extensions)
        if len(content) > self.max_file_bytes:
            raise BadRequestError(
                f"File size ({len(content)} bytes) exceeds limit ({self.max_file_bytes} bytes)."
            )
        parent = self.ensure_dir(relative_dir)
        target = self.resolve_safe_path(Path(relative_dir) / safe_name)
        if target.parent != parent:
            raise PathSecurityError("Resolved target parent mismatch.")
        self._atomic_write_bytes(target, content)
        return target

    def read_text_file(self, relative_path: str | Path) -> str:
        """Read a UTF-8 text file safely from inside JOBOS_DATA_DIR."""
        target = self.resolve_safe_path(relative_path)
        if not target.is_file():
            raise NotFoundError(f"File not found in workspace: {relative_path}")
        return target.read_text(encoding="utf-8")

    def delete_file(self, relative_path: str | Path) -> None:
        """Delete a regular file safely inside JOBOS_DATA_DIR (never directories)."""
        target = self.resolve_safe_path(relative_path)
        if target == self.root_dir:
            raise PathSecurityError("Cannot delete workspace root.")
        if not target.exists():
            raise NotFoundError(f"File not found in workspace: {relative_path}")
        if target.is_dir():
            raise BadRequestError("Refusing to delete a directory via delete_file.")
        target.unlink()

    @staticmethod
    def _atomic_write_bytes(target: Path, content: bytes) -> None:
        tmp = target.with_name(f".{target.name}.tmp")
        tmp.write_bytes(content)
        os.replace(tmp, target)
