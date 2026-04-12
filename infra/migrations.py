from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

_VERSION_FILE_RE = re.compile(r"^(?P<version>\d+)_.*\.sql$")


def get_schema_version(connection: sqlite3.Connection) -> int:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    row = connection.execute("SELECT MAX(version) AS version FROM schema_version").fetchone()
    if not row or row[0] is None:
        return 0
    return int(row[0])


def set_schema_version(connection: sqlite3.Connection, version: int) -> None:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
        (int(version), datetime.now(UTC).isoformat()),
    )
    connection.commit()


def _split_sql_statements(sql_text: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        current.append(line)
    joined = "\n".join(current)
    for statement in joined.split(";"):
        cleaned = statement.strip()
        if cleaned:
            statements.append(cleaned)
    return statements


def _execute_migration_sql(connection: sqlite3.Connection, sql_text: str) -> None:
    statements = _split_sql_statements(sql_text)
    connection.execute("BEGIN IMMEDIATE")
    try:
        for statement in statements:
            try:
                connection.execute(statement)
            except sqlite3.OperationalError as error:
                # Backfill migrations may attempt to add columns that already exist.
                lowered = str(error).lower()
                if "duplicate column name" in lowered:
                    continue
                if "no such table" in lowered:
                    continue
                raise
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def run_migrations(connection: sqlite3.Connection, migrations_dir: Path) -> int:
    migrations_root = Path(migrations_dir)
    if not migrations_root.exists() or not migrations_root.is_dir():
        return 0

    migration_files: list[tuple[int, Path]] = []
    for path in migrations_root.glob("*.sql"):
        match = _VERSION_FILE_RE.match(path.name)
        if not match:
            continue
        migration_files.append((int(match.group("version")), path))

    migration_files.sort(key=lambda item: item[0])
    current_version = get_schema_version(connection)
    applied = 0

    for version, path in migration_files:
        if version <= current_version:
            continue
        _execute_migration_sql(connection, path.read_text(encoding="utf-8"))
        set_schema_version(connection, version)
        current_version = version
        applied += 1

    return applied
