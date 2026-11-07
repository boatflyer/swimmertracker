from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

_VERSION_FILE_RE = re.compile(r"^(?P<label>\d+\.\d+\.\d+)\+(?P<version>\d{3})_.*\.sql$")


def _version_match(path: Path) -> re.Match[str] | None:
    return _VERSION_FILE_RE.match(path.name)


def _semantic_key(label: str) -> tuple[int, int, int]:
    major, minor, patch = (int(part) for part in label.split("."))
    return major, minor, patch


def migration_files(migrations_dir: Path) -> list[tuple[int, Path]]:
    migrations_root = Path(migrations_dir)
    if not migrations_root.exists() or not migrations_root.is_dir():
        return []
    files: list[tuple[int, Path]] = []
    semantic_versions: dict[int, tuple[int, int, int]] = {}
    for path in migrations_root.glob("*.sql"):
        match = _version_match(path)
        if match is None:
            raise RuntimeError(
                f"Migration filename must use MAJOR.MINOR.PATCH+NNN_description.sql: {path.name}"
            )
        version = int(match.group("version"))
        files.append((version, path))
        semantic_versions[version] = _semantic_key(match.group("label"))
    files.sort(key=lambda item: item[0])
    versions = [version for version, _path in files]
    if len(versions) != len(set(versions)):
        raise RuntimeError("Database migration versions must be unique.")
    labels = [semantic_versions[version] for version in versions]
    if labels != sorted(labels) or len(labels) != len(set(labels)):
        raise RuntimeError(
            "Database migration semantic versions must be unique and increase with ledger order."
        )
    return files


def latest_migration_version(migrations_dir: Path) -> int:
    files = migration_files(migrations_dir)
    return files[-1][0] if files else 0


def migration_label(path: Path) -> str:
    match = _version_match(path)
    if match is None:
        raise ValueError(f"Invalid migration filename: {path.name}")
    return match.group("label")


def migration_label_for_version(migrations_dir: Path, version: int) -> str:
    for ledger_version, path in migration_files(migrations_dir):
        if ledger_version == version:
            return migration_label(path)
    return f"legacy-{version}"


def latest_migration_label(migrations_dir: Path) -> str:
    files = migration_files(migrations_dir)
    return migration_label(files[-1][1]) if files else "0.0.0"


def read_schema_version(connection: sqlite3.Connection) -> int:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
    ).fetchone()
    if exists is None:
        return 0
    row = connection.execute(
        "SELECT MAX(version) AS version FROM schema_version"
    ).fetchone()
    if not row or row[0] is None:
        return 0
    return int(row[0])


def get_schema_version(connection: sqlite3.Connection) -> int:
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_version (
            version INTEGER NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    return read_schema_version(connection)


def set_schema_version(connection: sqlite3.Connection, version: int) -> None:
    _insert_schema_version(connection, version)
    connection.commit()


def _insert_schema_version(connection: sqlite3.Connection, version: int) -> None:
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


def _split_sql_statements(sql_text: str) -> list[str]:
    statements: list[str] = []
    current = ""
    for line in sql_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        current += line + "\n"
        if sqlite3.complete_statement(current):
            cleaned = current.strip()
            if cleaned:
                statements.append(cleaned)
            current = ""
    if current.strip():
        raise ValueError("Migration contains an incomplete SQL statement")
    return statements


def _execute_migration_sql(
    connection: sqlite3.Connection, sql_text: str, version: int
) -> None:
    from swimresults.shared.public_ids import stable_public_id
    from swimresults.platform.age_functions import install_age_functions

    install_age_functions(connection)

    connection.create_function(
        "stable_public_id", 2, stable_public_id, deterministic=True
    )
    statements = _split_sql_statements(sql_text)
    connection.execute("BEGIN IMMEDIATE")
    try:
        for statement in statements:
            connection.execute(statement)
        _insert_schema_version(connection, version)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.create_function("stable_public_id", 2, None)


def run_migrations(
    connection: sqlite3.Connection,
    migrations_dir: Path,
    *,
    through_version: int | None = None,
) -> int:
    current_version = get_schema_version(connection)
    applied = 0

    for version, path in migration_files(migrations_dir):
        if version <= current_version or (
            through_version is not None and version > through_version
        ):
            continue
        _execute_migration_sql(connection, path.read_text(encoding="utf-8"), version)
        current_version = version
        applied += 1

    return applied
