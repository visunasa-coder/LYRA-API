from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from dotenv import set_key

from lyra_api.config import Settings
from lyra_api.database import Database
from lyra_api.secret_store import SecretStore
from lyra_api.security import APIKeyService


DESKTOP_SOURCE = "lyra-desktop"
DESKTOP_SCOPES = [
    "chat:write",
    "knowledge:read",
    "knowledge:write",
    "memory:read",
    "memory:write",
    "provider:write",
    "realtime:write",
    "message:read",
    "message:write",
]


def backup_database(source: Path, destination: Path) -> None:
    with sqlite3.connect(source) as source_connection:
        with sqlite3.connect(destination) as destination_connection:
            source_connection.backup(destination_connection)


def migrate(
    *,
    api_root: Path,
    desktop_root: Path,
    local_data: Path,
) -> dict[str, object]:
    settings = Settings(_env_file=api_root / ".env")
    database_path = (
        settings.database_path
        if settings.database_path.is_absolute()
        else (api_root / settings.database_path).resolve()
    )
    gemini_secret_path = (
        settings.gemini_secret_path
        if settings.gemini_secret_path.is_absolute()
        else (api_root / settings.gemini_secret_path).resolve()
    )
    source_memory = local_data / "memory.db"
    source_gemini_key = local_data / "gemini-key.dpapi"
    desktop_api_key_path = local_data / "lyra-api-key.dpapi"
    desktop_env = desktop_root / ".env"

    if not source_memory.exists():
        raise FileNotFoundError(f"Desktop memory database not found: {source_memory}")
    if not source_gemini_key.exists():
        raise FileNotFoundError(
            f"Desktop Gemini credential not found: {source_gemini_key}"
        )

    legacy_gemini_key = SecretStore(source_gemini_key).get()
    if not legacy_gemini_key:
        raise RuntimeError("The desktop Gemini credential could not be decrypted.")

    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = api_root / "migration-backups" / timestamp
    backup_dir.mkdir(parents=True, exist_ok=False)
    backup_database(source_memory, backup_dir / "desktop-memory.db")
    shutil.copy2(source_gemini_key, backup_dir / "desktop-gemini-key.dpapi")
    if desktop_env.exists():
        shutil.copy2(desktop_env, backup_dir / "desktop.env")

    database = Database(database_path)
    database.initialize()
    api_keys = APIKeyService(database, settings)
    desktop_key = api_keys.create_key(
        tenant_name="LYRA Personal",
        key_name=f"desktop-{timestamp}",
        scopes=DESKTOP_SCOPES,
    )
    SecretStore(
        desktop_api_key_path,
        "LYRA desktop API key",
    ).set(desktop_key.api_key)
    SecretStore(
        gemini_secret_path,
        "LYRA Gemini provider API key",
    ).set(legacy_gemini_key)

    with sqlite3.connect(source_memory) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, content, tags, created_at, updated_at
            FROM memories
            ORDER BY id
            """
        ).fetchall()

    for row in rows:
        database.upsert_memory(
            tenant_id=desktop_key.tenant_id,
            content=row["content"],
            tags=json.loads(row["tags"]),
            source=DESKTOP_SOURCE,
            external_id=str(row["id"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    desktop_env.touch(exist_ok=True)
    set_key(str(desktop_env), "LYRA_API_URL", "http://127.0.0.1:8000")
    set_key(str(desktop_env), "LYRA_API_AUTO_START", "true")
    set_key(str(desktop_env), "LYRA_API_PROJECT_PATH", str(api_root))

    return {
        "memories_migrated": len(rows),
        "tenant_id": desktop_key.tenant_id,
        "desktop_api_key_file": str(desktop_api_key_path),
        "gemini_provider_key_file": str(gemini_secret_path),
        "backup_directory": str(backup_dir),
        "legacy_files_preserved": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Migrate LYRA Desktop credentials and memory into LYRA-API."
    )
    default_api_root = Path(__file__).resolve().parent.parent
    default_desktop_root = default_api_root.parent / "LYRA"
    default_local_data = Path(
        os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")
    ) / "LYRA"
    parser.add_argument("--api-root", type=Path, default=default_api_root)
    parser.add_argument("--desktop-root", type=Path, default=default_desktop_root)
    parser.add_argument("--local-data", type=Path, default=default_local_data)
    args = parser.parse_args()

    result = migrate(
        api_root=args.api_root.resolve(),
        desktop_root=args.desktop_root.resolve(),
        local_data=args.local_data.resolve(),
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
