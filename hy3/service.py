from __future__ import annotations

import logging
import os
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from werkzeug.utils import secure_filename


logger = logging.getLogger(__name__)
MAX_HY3_FILES_PER_UPLOAD = 20
DEFAULT_HY3_STORED_FILE_LIMIT = 2_000
DEFAULT_HY3_STORAGE_LIMIT_BYTES = 512 * 1024 * 1024
_COPY_CHUNK_BYTES = 1024 * 1024
_UPLOAD_LOCK = threading.Lock()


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


def save_uploaded_hy3_files(
    upload_dir: Path,
    uploaded_files: list[Any],
    *,
    max_files: int = MAX_HY3_FILES_PER_UPLOAD,
    stored_file_limit: int = DEFAULT_HY3_STORED_FILE_LIMIT,
    storage_limit_bytes: int = DEFAULT_HY3_STORAGE_LIMIT_BYTES,
) -> list[Path]:
    candidates: list[tuple[Any, str, str]] = []
    for uploaded_file in uploaded_files:
        original_name = (uploaded_file.filename or "").strip()
        if not original_name:
            continue
        safe_name = secure_filename(Path(original_name).name)
        if not safe_name or not safe_name.lower().endswith(".hy3"):
            raise ValueError(f"Unsupported upload '{original_name}'. Only .hy3 files are accepted.")
        safe_stem = Path(safe_name).stem[:160] or "upload"
        candidates.append((uploaded_file, original_name, f"{safe_stem}.hy3"))

    if not candidates:
        raise ValueError("Choose at least one .hy3 file to upload.")
    if len(candidates) > max_files:
        raise ValueError(f"Upload no more than {max_files} HY3 files at a time.")

    saved_paths: list[Path] = []
    with _UPLOAD_LOCK:
        upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        upload_dir.parent.chmod(0o700)
        upload_dir.chmod(0o700)
        existing_bytes = 0
        existing_file_count = 0
        for existing_path in upload_dir.iterdir():
            if existing_path.is_symlink() or not existing_path.is_file():
                continue
            existing_path.chmod(0o600)
            existing_bytes += existing_path.stat().st_size
            existing_file_count += 1
        if existing_file_count + len(candidates) > stored_file_limit:
            raise ValueError("This club's retained HY3 file limit has been reached.")

        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        try:
            batch_bytes = 0
            for index, (uploaded_file, original_name, safe_name) in enumerate(candidates, start=1):
                target_path = upload_dir / f"{timestamp}-{index:02d}-{uuid4().hex[:12]}-{safe_name}"
                descriptor = os.open(target_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                written_bytes = 0
                try:
                    stream = getattr(uploaded_file, "stream", uploaded_file)
                    with os.fdopen(descriptor, "wb") as handle:
                        while True:
                            chunk = stream.read(_COPY_CHUNK_BYTES)
                            if not chunk:
                                break
                            written_bytes += len(chunk)
                            if existing_bytes + batch_bytes + written_bytes > storage_limit_bytes:
                                raise ValueError("This club's HY3 upload storage limit has been reached.")
                            handle.write(chunk)
                    if written_bytes == 0:
                        raise ValueError(f"Upload '{original_name}' is empty.")
                except Exception:
                    target_path.unlink(missing_ok=True)
                    raise
                saved_paths.append(target_path)
                batch_bytes += written_bytes
        except Exception:
            for saved_path in saved_paths:
                saved_path.unlink(missing_ok=True)
            raise

    logger.info("saved hy3 uploads count=%s directory=%s", len(saved_paths), upload_dir)
    return saved_paths
