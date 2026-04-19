from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from flask import Flask, current_app, jsonify

from .migrations import get_schema_version
from .request_db import get_hy3_db, get_results_db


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


def register_health_routes(app: Flask) -> None:
    @app.get("/health")
    def health() -> Any:
        results_db_path = Path(current_app.config["RESULTS_DB_PATH"])
        hy3_db_path = Path(current_app.config["HY3_DB_PATH"])
        standards_db_path = Path(current_app.config["STANDARDS_DB_PATH"])

        results_connection = get_results_db()
        results_schema_version = get_schema_version(results_connection)
        swimmer_count = _safe_count(results_connection, "SELECT COUNT(*) FROM swimmers")

        hy3_connection = get_hy3_db()
        hy3_schema_version = get_schema_version(hy3_connection)
        hy3_member_count = _safe_count(hy3_connection, "SELECT COUNT(*) FROM hy3_members")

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
