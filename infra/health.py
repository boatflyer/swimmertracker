from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any
from urllib.parse import quote

from flask import Flask, current_app, jsonify


def _probe_database(path: Path) -> None:
    database_uri = f"file:{quote(str(path.resolve()), safe='/')}?mode=ro"
    connection = sqlite3.connect(database_uri, uri=True, timeout=1)
    try:
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA schema_version").fetchone()
    finally:
        connection.close()


def register_health_routes(app: Flask) -> None:
    @app.get("/health")
    def health() -> Any:
        database_paths = {
            Path(current_app.config["RESULTS_DB_PATH"]),
            Path(current_app.config["HY3_DB_PATH"]),
        }
        for path in database_paths:
            _probe_database(path)
        return jsonify({"status": "ok"})
