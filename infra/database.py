from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable

from .club_namespace import install_club_namespace
from .migrations import run_migrations


_MIGRATIONS_ROOT = Path(__file__).resolve().parent.parent / "migrations"
_RESULTS_MIGRATIONS_DIR = _MIGRATIONS_ROOT / "results"
_HY3_MIGRATIONS_DIR = _MIGRATIONS_ROOT / "hy3"


def _configure_sqlite_runtime(connection: sqlite3.Connection) -> None:
    # Tuned defaults reduce lock contention and enforce FK checks.
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA foreign_keys=ON")


def connect_results_db(
    db_path: Path,
    *,
    init_results_db_fn: Callable[[sqlite3.Connection], None],
    init_auth_db_fn: Callable[[sqlite3.Connection], None],
    init_hy3_db_fn: Callable[[sqlite3.Connection], None] | None = None,
    run_results_migrations: bool = True,
    run_hy3_migrations: bool = False,
    club_slug: str | None = None,
    bootstrap_from_legacy: bool = True,
) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    _configure_sqlite_runtime(connection)
    init_results_db_fn(connection)
    init_auth_db_fn(connection)
    if run_results_migrations:
        run_migrations(connection, _RESULTS_MIGRATIONS_DIR)

    if init_hy3_db_fn is not None:
        init_hy3_db_fn(connection)
        if run_hy3_migrations:
            run_migrations(connection, _HY3_MIGRATIONS_DIR)

    if club_slug:
        install_club_namespace(
            connection,
            club_slug,
            include_results_tables=True,
            include_hy3_tables=init_hy3_db_fn is not None,
            bootstrap_from_legacy=bootstrap_from_legacy,
        )

    return connection


def connect_hy3_db(
    db_path: Path,
    *,
    init_hy3_db_fn: Callable[[sqlite3.Connection], None],
    run_hy3_migrations: bool = True,
    club_slug: str | None = None,
    bootstrap_from_legacy: bool = True,
) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    _configure_sqlite_runtime(connection)
    init_hy3_db_fn(connection)
    if run_hy3_migrations:
        run_migrations(connection, _HY3_MIGRATIONS_DIR)

    if club_slug:
        install_club_namespace(
            connection,
            club_slug,
            include_results_tables=False,
            include_hy3_tables=True,
            bootstrap_from_legacy=bootstrap_from_legacy,
        )

    return connection


def migrate_hy3_tables(
    *,
    results_db_path: Path,
    hy3_db_path: Path,
    connect_hy3_db_fn: Callable[[Path], sqlite3.Connection],
) -> None:
    if results_db_path == hy3_db_path:
        return

    target = connect_hy3_db_fn(hy3_db_path)
    target.close()
    results_db_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(results_db_path)
    source.row_factory = sqlite3.Row
    _configure_sqlite_runtime(source)
    try:
        source_tables = {row["name"] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        hy3_tables = {"hy3_imports", "hy3_members", "hy3_swimmer_records"}
        if not hy3_tables.issubset(source_tables):
            return
        source_count = source.execute("SELECT COUNT(*) FROM hy3_swimmer_records").fetchone()[0]
        target = connect_hy3_db_fn(hy3_db_path)
        try:
            if source_count > 0:
                target.executemany(
                    "INSERT OR REPLACE INTO hy3_imports (source_file, imported_at, row_count) VALUES (?, ?, ?)",
                    source.execute("SELECT source_file, imported_at, row_count FROM hy3_imports").fetchall(),
                )
                target.executemany(
                    """
                    INSERT OR REPLACE INTO hy3_members (
                        member_key, usaswimming_id, fmc_swimmer_id, fmc_name, gender, last_name, first_name,
                        preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    source.execute(
                        """
                        SELECT
                            member_key, usaswimming_id, fmc_swimmer_id, fmc_name, gender, last_name, first_name,
                            preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                        FROM hy3_members
                        """
                    ).fetchall(),
                )
                target.executemany(
                    """
                    INSERT OR REPLACE INTO hy3_swimmer_records (
                        source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id, hy3_member_number,
                        gender, last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
                        raw_record, imported_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    source.execute(
                        """
                        SELECT
                            source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id, hy3_member_number,
                            gender, last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
                            raw_record, imported_at
                        FROM hy3_swimmer_records
                        """
                    ).fetchall(),
                )
                target.commit()
            source.executescript(
                """
                DROP TABLE IF EXISTS hy3_swimmer_records;
                DROP TABLE IF EXISTS hy3_members;
                DROP TABLE IF EXISTS hy3_imports;
                """
            )
            source.commit()
        finally:
            target.close()
    finally:
        source.close()
