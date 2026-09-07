from __future__ import annotations

import sqlite3
from pathlib import Path

from swimresults.platform.club_namespace import install_club_namespace
from swimresults.platform.schema import assert_schema_current


def configure_sqlite_runtime(connection: sqlite3.Connection) -> None:
    # Tuned defaults reduce lock contention and enforce FK checks.
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA foreign_keys=ON")


def connect_results_db(
    db_path: Path,
    *,
    club_slug: str | None = None,
) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        configure_sqlite_runtime(connection)
        assert_schema_current(connection)
        if club_slug:
            install_club_namespace(
                connection,
                club_slug,
                include_results_tables=True,
                include_hy3_tables=True,
            )
    except BaseException:
        connection.close()
        raise
    return connection
