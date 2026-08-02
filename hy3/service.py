from __future__ import annotations

import logging
import os
import sqlite3
import stat
import threading
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from werkzeug.utils import secure_filename


logger = logging.getLogger(__name__)
MAX_HY3_FILES_PER_UPLOAD = 20
DEFAULT_HY3_STORED_FILE_LIMIT = 2_000
DEFAULT_HY3_STORAGE_LIMIT_BYTES = 512 * 1024 * 1024
MAX_HY3_ZIP_ENTRIES = 100
MAX_HY3_ZIP_MEMBER_BYTES = 16 * 1024 * 1024
MAX_HY3_ZIP_UNCOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_HY3_ZIP_COMPRESSION_RATIO = 250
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
    candidates: list[tuple[str, Any, str, str]] = []
    archives: list[ZipFile] = []
    named_uploads = [uploaded_file for uploaded_file in uploaded_files if (uploaded_file.filename or "").strip()]
    if len(named_uploads) > max_files:
        raise ValueError(f"Upload no more than {max_files} HY3 files or ZIP archives at a time.")

    try:
        for uploaded_file in named_uploads:
            original_name = (uploaded_file.filename or "").strip()
            safe_name = secure_filename(Path(original_name).name)
            if not safe_name:
                raise ValueError(f"Upload '{original_name}' does not have a usable filename.")
            suffix = Path(safe_name).suffix.lower()
            if suffix == ".hy3":
                safe_stem = Path(safe_name).stem[:160] or "upload"
                candidates.append(("direct", uploaded_file, original_name, f"{safe_stem}.hy3"))
                continue
            if suffix != ".zip":
                raise ValueError(f"Unsupported upload '{original_name}'. Choose .hy3 files or a .zip containing HY3 files.")

            stream = getattr(uploaded_file, "stream", uploaded_file)
            try:
                stream.seek(0)
                archive = ZipFile(stream)
                archives.append(archive)
                entries = _safe_hy3_zip_entries(archive)
            except (BadZipFile, OSError, RuntimeError, NotImplementedError) as error:
                raise ValueError(f"Upload '{original_name}' is not a readable ZIP archive.") from error
            if not entries:
                raise ValueError(f"ZIP archive '{original_name}' does not contain any .hy3 files.")
            for entry in entries:
                member_name = secure_filename(Path(entry.filename).name)
                safe_stem = Path(member_name).stem[:160] or "upload"
                candidates.append(("archive", (archive, entry), entry.filename, f"{safe_stem}.hy3"))

        if not candidates:
            raise ValueError("Choose at least one .hy3 file or a .zip containing HY3 files.")
        if len(candidates) > max_files:
            raise ValueError(f"Upload no more than {max_files} HY3 files at a time, including files inside ZIP archives.")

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
                archive_written_bytes: dict[ZipFile, int] = {}
                for index, (source_kind, source, original_name, safe_name) in enumerate(candidates, start=1):
                    target_path = upload_dir / f"{timestamp}-{index:02d}-{uuid4().hex[:12]}-{safe_name}"
                    written_bytes = 0
                    try:
                        if source_kind == "archive":
                            archive, entry = source
                            source_context = archive.open(entry, "r")
                        else:
                            stream = getattr(source, "stream", source)
                            stream.seek(0)
                            source_context = nullcontext(stream)
                        with source_context as input_stream:
                            descriptor = os.open(target_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                            try:
                                with os.fdopen(descriptor, "wb") as handle:
                                    descriptor = -1
                                    while True:
                                        chunk = input_stream.read(_COPY_CHUNK_BYTES)
                                        if not chunk:
                                            break
                                        written_bytes += len(chunk)
                                        if source_kind == "archive" and written_bytes > MAX_HY3_ZIP_MEMBER_BYTES:
                                            raise ValueError(f"Archived HY3 file '{original_name}' expands beyond the 16 MB safety limit.")
                                        if source_kind == "archive":
                                            archive_bytes = archive_written_bytes.get(archive, 0) + len(chunk)
                                            if archive_bytes > MAX_HY3_ZIP_UNCOMPRESSED_BYTES:
                                                raise ValueError("ZIP archive expands beyond the 64 MB safety limit.")
                                            archive_written_bytes[archive] = archive_bytes
                                        if existing_bytes + batch_bytes + written_bytes > storage_limit_bytes:
                                            raise ValueError("This club's HY3 upload storage limit has been reached.")
                                        handle.write(chunk)
                            finally:
                                if descriptor >= 0:
                                    os.close(descriptor)
                        if written_bytes == 0:
                            raise ValueError(f"Upload '{original_name}' is empty.")
                    except (BadZipFile, RuntimeError, NotImplementedError) as error:
                        target_path.unlink(missing_ok=True)
                        raise ValueError(f"Archived HY3 file '{original_name}' could not be read safely.") from error
                    except Exception:
                        target_path.unlink(missing_ok=True)
                        raise
                    saved_paths.append(target_path)
                    batch_bytes += written_bytes
            except Exception:
                for saved_path in saved_paths:
                    saved_path.unlink(missing_ok=True)
                raise
    finally:
        for archive in archives:
            archive.close()

    logger.info("saved hy3 uploads count=%s directory=%s", len(saved_paths), upload_dir)
    return saved_paths


def _safe_hy3_zip_entries(archive: ZipFile) -> list[ZipInfo]:
    entries = archive.infolist()
    if len(entries) > MAX_HY3_ZIP_ENTRIES:
        raise ValueError(f"ZIP archives are limited to {MAX_HY3_ZIP_ENTRIES} entries.")

    total_size = 0
    hy3_entries: list[ZipInfo] = []
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise ValueError("Encrypted ZIP archives are not supported.")
        if entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
            raise ValueError("ZIP archives must use standard stored or deflated compression.")
        if stat.S_ISLNK((entry.external_attr >> 16) & 0xFFFF):
            raise ValueError("ZIP archives containing symbolic links are not supported.")
        if entry.is_dir():
            continue
        if Path(entry.filename).suffix.lower() == ".zip":
            raise ValueError("ZIP archives cannot contain another ZIP archive.")
        if Path(entry.filename).suffix.lower() != ".hy3":
            continue
        if entry.file_size <= 0:
            raise ValueError(f"Archived HY3 file '{entry.filename}' is empty.")
        if entry.file_size > MAX_HY3_ZIP_MEMBER_BYTES:
            raise ValueError(f"Archived HY3 file '{entry.filename}' expands beyond the 16 MB safety limit.")
        total_size += int(entry.file_size)
        if total_size > MAX_HY3_ZIP_UNCOMPRESSED_BYTES:
            raise ValueError("ZIP archive expands beyond the 64 MB safety limit.")
        if entry.file_size >= 2 * 1024 * 1024:
            ratio = entry.file_size / max(1, entry.compress_size)
            if ratio > MAX_HY3_ZIP_COMPRESSION_RATIO:
                raise ValueError("ZIP archive has an unsafe compression ratio.")
        hy3_entries.append(entry)
    return hy3_entries
