from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from werkzeug.utils import secure_filename


logger = logging.getLogger(__name__)


def hy3_display_name(row: dict[str, Any]) -> str:
    return " ".join(part for part in [row.get("preferred_name") or row.get("first_name"), row.get("last_name")] if part)


def hy3_summary_counts(connection: sqlite3.Connection) -> dict[str, int]:
    member_count = connection.execute("SELECT COUNT(*) FROM hy3_members").fetchone()[0]
    record_count = connection.execute("SELECT COUNT(*) FROM hy3_swimmer_records").fetchone()[0]
    source_count = connection.execute("SELECT COUNT(*) FROM hy3_imports").fetchone()[0]
    return {
        "member_count": member_count,
        "record_count": record_count,
        "source_count": source_count,
    }


def save_uploaded_hy3_files(upload_dir: Path, uploaded_files: list[Any]) -> list[Path]:
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    for index, uploaded_file in enumerate(uploaded_files, start=1):
        original_name = (uploaded_file.filename or "").strip()
        if not original_name:
            continue
        safe_name = secure_filename(Path(original_name).name)
        if not safe_name or not safe_name.lower().endswith(".hy3"):
            raise ValueError(f"Unsupported upload '{original_name}'. Only .hy3 files are accepted.")
        target_path = upload_dir / f"{timestamp}-{index:02d}-{safe_name}"
        uploaded_file.save(target_path)
        saved_paths.append(target_path)
    if not saved_paths:
        raise ValueError("Choose at least one .hy3 file to upload.")
    logger.info("saved hy3 uploads count=%s directory=%s", len(saved_paths), upload_dir)
    return saved_paths
