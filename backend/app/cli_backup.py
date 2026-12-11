"""Standalone Local CLI Backup Command for Manual or Windows Task Scheduler Execution.

Does NOT silently create OS scheduled tasks. Can be scheduled manually via Windows Task Scheduler:
    D:\\JobOS\\backend\\.venv\\Scripts\\python.exe -m app.cli_backup
"""

from __future__ import annotations

import json
import sys

from app.core.config import get_settings
from app.db.connection import DatabaseManager
from app.db.migrator import apply_migrations
from app.schemas.system_hardening import BackupCreateRequest
from app.services.backup_service import create_atomic_backup
from app.services.vault import WorkspaceVaultManager


def main() -> int:
    settings = get_settings()
    db = DatabaseManager(settings.sqlite_db_path)
    apply_migrations(db)
    vault = WorkspaceVaultManager(settings.jobos_data_dir)
    vault.initialize_workspace()
    result = create_atomic_backup(
        db,
        vault,
        BackupCreateRequest(trigger_mode="cli_scheduled", apply_retention=True),
    )
    print(json.dumps(result.model_dump(), indent=2))
    return 0 if result.status == "verified" else 1


if __name__ == "__main__":
    sys.exit(main())
