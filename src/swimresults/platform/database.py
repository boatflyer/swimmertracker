from __future__ import annotations

import sqlite3
from pathlib import Path

from swimresults.platform.club_namespace import NamespaceAccessMode, install_club_namespace
from swimresults.platform.schema import assert_schema_current


def configure_sqlite_runtime(connection: sqlite3.Connection) -> None:
    from swimresults.platform.age_functions import install_age_functions
    install_age_functions(connection)
    journal_mode = connection.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    if journal_mode == "wal":
        connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute("PRAGMA temp_store=MEMORY")
    connection.execute("PRAGMA busy_timeout=5000")
    connection.execute("PRAGMA foreign_keys=ON")


def connect_results_db(
    db_path: Path,
    *,
    club_slug: str | None = None,
    access_mode: NamespaceAccessMode = NamespaceAccessMode.READ_WRITE,
) -> sqlite3.Connection:
    access_mode = NamespaceAccessMode(access_mode)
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
                access_mode=access_mode,
            )
        elif access_mode is NamespaceAccessMode.READ_ONLY:
            connection.execute("PRAGMA query_only=ON")
    except BaseException:
        connection.close()
        raise
    return connection
