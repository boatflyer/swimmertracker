from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from swimresults.platform.health import _probe_database


def test_probe_database_reads_the_sqlite_schema_without_writing(tmp_path: Path) -> None:
    path = tmp_path / "valid.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE sample (sample_id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()
    before = path.stat().st_mtime_ns

    _probe_database(path)

    assert path.stat().st_mtime_ns == before


def test_probe_database_rejects_a_non_sqlite_file(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.sqlite"
    path.write_bytes(b"not a sqlite database")

    with pytest.raises(sqlite3.DatabaseError):
        _probe_database(path)
