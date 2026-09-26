from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

from swimresults.platform.database import configure_sqlite_runtime
from swimresults.platform.schema import (
    LATEST_SCHEMA_LABEL,
    LATEST_SCHEMA_VERSION,
    migrate_database,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Install the current Swimresults database schema."
    )
    parser.add_argument("--db", default="results/swimresults.sqlite")
    parser.add_argument(
        "--standards",
        type=Path,
        help="Offline standards reference to install or refresh",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    try:
        applied = migrate_database(connection, standards_path=args.standards)
    finally:
        connection.close()
    print(
        f"schema_version={LATEST_SCHEMA_LABEL} "
        f"ledger_version={LATEST_SCHEMA_VERSION} applied={applied}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
