from __future__ import annotations

import logging
import os
import re
import stat
import threading
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from werkzeug.utils import secure_filename

from swimresults.shared.upload_limits import (
    MAX_MEET_FILES_PER_UPLOAD,
    MAX_MEET_UPLOAD_BYTES,
)


logger = logging.getLogger(__name__)
MAX_FILES_PER_UPLOAD = MAX_MEET_FILES_PER_UPLOAD
MAX_BATCH_UPLOAD_BYTES = MAX_MEET_UPLOAD_BYTES
DEFAULT_STORED_FILE_LIMIT = 2_000
DEFAULT_STORAGE_LIMIT_BYTES = 512 * 1024 * 1024
MAX_ZIP_ENTRIES = 100
MAX_HY3_MEMBER_BYTES = 16 * 1024 * 1024
MAX_MDB_MEMBER_BYTES = 64 * 1024 * 1024
MAX_ZIP_UNCOMPRESSED_BYTES = MAX_BATCH_UPLOAD_BYTES
MAX_ZIP_COMPRESSION_RATIO = 250
_COPY_CHUNK_BYTES = 1024 * 1024
_UPLOAD_LOCK = threading.Lock()


def _byte_limit_label(value: int) -> str:
    if value < 1024 * 1024:
        return f"{value} bytes"
    return f"{value / (1024 * 1024):g} MB"


def _archive_version(archive: ZipFile) -> str | None:
    metadata = next(
        (
            entry
            for entry in archive.infolist()
            if PurePosixPath(entry.filename).name.lower() == "hybackup.txt"
        ),
        None,
    )
    if metadata is None or metadata.file_size > 64 * 1024:
        return None
    try:
        text = archive.read(metadata).decode("latin-1", "replace")
    except (BadZipFile, RuntimeError, NotImplementedError):
        return None
    match = re.search(r"WIN-MM\s+([6-8])(?:\.|\s)", text, re.IGNORECASE)
    return match.group(1) if match else None


def _unsafe_member_path(filename: str) -> bool:
    path = PurePosixPath(filename.replace("\\", "/"))
    return path.is_absolute() or ".." in path.parts


def _safe_archive_entries(archive: ZipFile) -> tuple[str, list[ZipInfo], str | None]:
    entries = archive.infolist()
    if len(entries) > MAX_ZIP_ENTRIES:
        raise ValueError(f"ZIP archives are limited to {MAX_ZIP_ENTRIES} entries.")
    total_size = 0
    hy3_entries: list[ZipInfo] = []
    mdb_entries: list[ZipInfo] = []
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise ValueError("Encrypted ZIP archives are not supported.")
        if entry.compress_type not in {ZIP_STORED, ZIP_DEFLATED}:
            raise ValueError(
                "ZIP archives must use standard stored or deflated compression."
            )
        if stat.S_ISLNK((entry.external_attr >> 16) & 0xFFFF):
            raise ValueError(
                "ZIP archives containing symbolic links are not supported."
            )
        if _unsafe_member_path(entry.filename):
            raise ValueError("ZIP archives cannot contain unsafe paths.")
        if entry.is_dir():
            continue
        suffix = PurePosixPath(entry.filename).suffix.lower()
        if suffix == ".zip":
            raise ValueError("ZIP archives cannot contain another ZIP archive.")
        if suffix not in {".hy3", ".mdb"}:
            continue
        limit = MAX_MDB_MEMBER_BYTES if suffix == ".mdb" else MAX_HY3_MEMBER_BYTES
        if entry.file_size <= 0:
            raise ValueError(f"Archived meet file '{entry.filename}' is empty.")
        if entry.file_size > limit:
            label = "64 MB" if suffix == ".mdb" else "16 MB"
            raise ValueError(
                f"Archived meet file '{entry.filename}' expands beyond the {label} safety limit."
            )
        total_size += int(entry.file_size)
        if total_size > MAX_ZIP_UNCOMPRESSED_BYTES:
            raise ValueError(
                "Upload cannot be imported because the ZIP expands beyond the "
                f"{_byte_limit_label(MAX_ZIP_UNCOMPRESSED_BYTES)} limit."
            )
        if (
            entry.file_size >= 2 * 1024 * 1024
            and entry.file_size / max(1, entry.compress_size)
            > MAX_ZIP_COMPRESSION_RATIO
        ):
            raise ValueError("ZIP archive has an unsafe compression ratio.")
        (mdb_entries if suffix == ".mdb" else hy3_entries).append(entry)
    if hy3_entries and mdb_entries:
        raise ValueError(
            "ZIP archives cannot mix HY3 files and Meet Manager databases."
        )
    if len(mdb_entries) > 1:
        raise ValueError(
            "A Meet Manager backup must contain exactly one .mdb database."
        )
    if mdb_entries:
        return "mdb", mdb_entries, _archive_version(archive)
    if hy3_entries:
        return "hy3", hy3_entries, None
    raise ValueError(
        "ZIP archive does not contain HY3 files or a Meet Manager .mdb database."
    )


def save_uploaded_meet_files(
    upload_dir: Path,
    uploaded_files: list[Any],
    *,
    max_files: int = MAX_FILES_PER_UPLOAD,
    max_batch_bytes: int = MAX_BATCH_UPLOAD_BYTES,
    stored_file_limit: int = DEFAULT_STORED_FILE_LIMIT,
    storage_limit_bytes: int = DEFAULT_STORAGE_LIMIT_BYTES,
) -> list[Path]:
    candidates: list[tuple[str, Any, str, str, int]] = []
    archives: list[ZipFile] = []
    named_uploads = [item for item in uploaded_files if (item.filename or "").strip()]
    if len(named_uploads) > max_files:
        raise ValueError(
            f"Upload cannot be imported because it contains {len(named_uploads)} selected files; "
            f"the limit is {max_files}."
        )
    uploaded_bytes = 0
    for uploaded_file in named_uploads:
        stream = getattr(uploaded_file, "stream", uploaded_file)
        try:
            position = stream.tell()
            stream.seek(0, os.SEEK_END)
            uploaded_bytes += int(stream.tell())
            stream.seek(position)
        except (AttributeError, OSError, ValueError):
            continue
    if uploaded_bytes > max_batch_bytes:
        uploaded_mb = uploaded_bytes / (1024 * 1024)
        limit_mb = max_batch_bytes // (1024 * 1024)
        raise ValueError(
            f"Upload cannot be imported because the selected files total {uploaded_mb:.1f} MB; "
            f"the limit is {limit_mb} MB."
        )
    try:
        for uploaded_file in named_uploads:
            original_name = (uploaded_file.filename or "").strip()
            safe_name = secure_filename(Path(original_name).name)
            if not safe_name:
                raise ValueError(
                    f"Upload '{original_name}' does not have a usable filename."
                )
            suffix = Path(safe_name).suffix.lower()
            if suffix in {".hy3", ".mdb"}:
                limit = (
                    MAX_MDB_MEMBER_BYTES if suffix == ".mdb" else MAX_HY3_MEMBER_BYTES
                )
                candidates.append(
                    ("direct", uploaded_file, original_name, safe_name[:200], limit)
                )
                continue
            if suffix != ".zip":
                raise ValueError(
                    f"Unsupported upload '{original_name}'. Choose an HY3, MDB, or ZIP meet file."
                )
            stream = getattr(uploaded_file, "stream", uploaded_file)
            try:
                stream.seek(0)
                archive = ZipFile(stream)
                archives.append(archive)
                kind, entries, version = _safe_archive_entries(archive)
            except (BadZipFile, OSError, RuntimeError, NotImplementedError) as error:
                raise ValueError(
                    f"Upload '{original_name}' is not a readable ZIP archive."
                ) from error
            for entry in entries:
                member_name = secure_filename(PurePosixPath(entry.filename).name)
                stem = Path(member_name).stem[:150] or "upload"
                version_tag = f"-mm{version}-" if kind == "mdb" and version else ""
                extension = ".mdb" if kind == "mdb" else ".hy3"
                limit = MAX_MDB_MEMBER_BYTES if kind == "mdb" else MAX_HY3_MEMBER_BYTES
                candidates.append(
                    (
                        "archive",
                        (archive, entry),
                        entry.filename,
                        f"{stem}{version_tag}{extension}",
                        limit,
                    )
                )
        if not candidates:
            raise ValueError("Choose at least one HY3, MDB, or ZIP meet file.")
        if len(candidates) > max_files:
            raise ValueError(
                f"Upload cannot be imported because it expands to {len(candidates)} meet files; "
                f"the limit is {max_files}, including files inside ZIP archives."
            )

        saved_paths: list[Path] = []
        with _UPLOAD_LOCK:
            upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            upload_dir.parent.chmod(0o700)
            upload_dir.chmod(0o700)
            existing_paths = [
                path
                for path in upload_dir.iterdir()
                if not path.is_symlink() and path.is_file()
            ]
            existing_bytes = sum(path.stat().st_size for path in existing_paths)
            for path in existing_paths:
                path.chmod(0o600)
            if len(existing_paths) + len(candidates) > stored_file_limit:
                raise ValueError(
                    "This club's retained meet-file limit has been reached."
                )
            timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
            batch_bytes = 0
            archive_written_bytes: dict[ZipFile, int] = {}
            try:
                for index, (
                    source_kind,
                    source,
                    original_name,
                    safe_name,
                    file_limit,
                ) in enumerate(candidates, start=1):
                    target = (
                        upload_dir
                        / f"{timestamp}-{index:02d}-{uuid4().hex[:12]}-{safe_name}"
                    )
                    written = 0
                    if source_kind == "archive":
                        archive, entry = source
                        source_context = archive.open(entry, "r")
                    else:
                        stream = getattr(source, "stream", source)
                        stream.seek(0)
                        source_context = nullcontext(stream)
                    try:
                        with source_context as input_stream:
                            descriptor = os.open(
                                target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600
                            )
                            with os.fdopen(descriptor, "wb") as output:
                                while chunk := input_stream.read(_COPY_CHUNK_BYTES):
                                    written += len(chunk)
                                    if written > file_limit:
                                        label = (
                                            "64 MB"
                                            if target.suffix == ".mdb"
                                            else "16 MB"
                                        )
                                        raise ValueError(
                                            f"Meet file '{original_name}' exceeds the {label} safety limit."
                                        )
                                    if source_kind == "archive":
                                        archive_bytes = archive_written_bytes.get(
                                            archive, 0
                                        ) + len(chunk)
                                        if archive_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                                            raise ValueError(
                                                "Upload cannot be imported because the ZIP expands beyond the "
                                                f"{_byte_limit_label(MAX_ZIP_UNCOMPRESSED_BYTES)} limit."
                                            )
                                        archive_written_bytes[archive] = archive_bytes
                                    if batch_bytes + written > max_batch_bytes:
                                        limit_mb = max_batch_bytes // (1024 * 1024)
                                        raise ValueError(
                                            f"Upload cannot be imported because extracted meet files exceed the {limit_mb} MB batch limit."
                                        )
                                    if (
                                        existing_bytes + batch_bytes + written
                                        > storage_limit_bytes
                                    ):
                                        raise ValueError(
                                            "This club's meet-file storage limit has been reached."
                                        )
                                    output.write(chunk)
                        if written == 0:
                            raise ValueError(f"Upload '{original_name}' is empty.")
                    except Exception:
                        target.unlink(missing_ok=True)
                        raise
                    saved_paths.append(target)
                    batch_bytes += written
            except Exception:
                for path in saved_paths:
                    path.unlink(missing_ok=True)
                raise
    finally:
        for archive in archives:
            archive.close()
    logger.info(
        "saved meet uploads count=%s directory=%s", len(saved_paths), upload_dir
    )
    return saved_paths
