from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Callable

from flask import Flask


def configure_runtime_app(
    app: Flask,
    *,
    db_path: Path,
    hy3_db_path: Path,
    standards_db_path: Path,
    set_active_standards_db_path_fn: Callable[[Path], None],
    ensure_standards_db_fn: Callable[[Path], None],
    migrate_hy3_tables_fn: Callable[..., None],
) -> None:
    app.secret_key = os.getenv("SWIMRESULTS_SECRET_KEY", "swimresults-local-dev-secret")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = False
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
    app.config["DB_PATH"] = str(db_path)
    app.config["RESULTS_DB_PATH"] = str(db_path)
    app.config["HY3_DB_PATH"] = str(hy3_db_path)
    app.config["STANDARDS_DB_PATH"] = str(standards_db_path)

    set_active_standards_db_path_fn(Path(app.config["STANDARDS_DB_PATH"]))
    ensure_standards_db_fn(Path(app.config["STANDARDS_DB_PATH"]))
    migrate_hy3_tables_fn(
        results_db_path=Path(app.config["RESULTS_DB_PATH"]),
        hy3_db_path=Path(app.config["HY3_DB_PATH"]),
    )
