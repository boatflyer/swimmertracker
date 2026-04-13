from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify

from .migrations import get_schema_version


def _db_size_bytes(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _safe_count(connection: sqlite3.Connection, query: str) -> int:
    try:
        row = connection.execute(query).fetchone()
    except sqlite3.Error:
        return 0
    if not row or row[0] is None:
        return 0
    return int(row[0])


def register_health_routes(
    app: Flask,
    *,
    connect_results_db_fn: Callable[[Path], sqlite3.Connection],
    connect_hy3_db_fn: Callable[[Path], sqlite3.Connection],
) -> None:
    @app.get("/health")
    def health() -> Any:
        results_db_path = Path(app.config["RESULTS_DB_PATH"])
        hy3_db_path = Path(app.config["HY3_DB_PATH"])
        standards_db_path = Path(app.config["STANDARDS_DB_PATH"])

        results_connection = connect_results_db_fn(results_db_path)
        try:
            results_schema_version = get_schema_version(results_connection)
            swimmer_count = _safe_count(results_connection, "SELECT COUNT(*) FROM swimmers")
        finally:
            results_connection.close()

        hy3_connection = connect_hy3_db_fn(hy3_db_path)
        try:
            hy3_schema_version = get_schema_version(hy3_connection)
            hy3_member_count = _safe_count(hy3_connection, "SELECT COUNT(*) FROM hy3_members")
        finally:
            hy3_connection.close()

        payload = {
            "status": "ok",
            "schema_version": {
                "results": results_schema_version,
                "hy3": hy3_schema_version,
            },
            "db_size_bytes": {
                "results": _db_size_bytes(results_db_path),
                "hy3": _db_size_bytes(hy3_db_path),
                "standards": _db_size_bytes(standards_db_path),
            },
            "swimmer_count": swimmer_count,
            "hy3_member_count": hy3_member_count,
        }
        return jsonify(payload)
