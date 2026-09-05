from pathlib import Path
from typing import Any

from imports.upload import (
    DEFAULT_STORAGE_LIMIT_BYTES,
    DEFAULT_STORED_FILE_LIMIT,
    MAX_BATCH_UPLOAD_BYTES,
    MAX_FILES_PER_UPLOAD,
    save_uploaded_meet_files,
)


MAX_HY3_FILES_PER_UPLOAD = MAX_FILES_PER_UPLOAD
DEFAULT_HY3_STORED_FILE_LIMIT = DEFAULT_STORED_FILE_LIMIT
DEFAULT_HY3_STORAGE_LIMIT_BYTES = DEFAULT_STORAGE_LIMIT_BYTES


def save_uploaded_hy3_files(
    upload_dir: Path,
    uploaded_files: list[Any],
    *,
    max_files: int = MAX_HY3_FILES_PER_UPLOAD,
    max_batch_bytes: int = MAX_BATCH_UPLOAD_BYTES,
    stored_file_limit: int = DEFAULT_HY3_STORED_FILE_LIMIT,
    storage_limit_bytes: int = DEFAULT_HY3_STORAGE_LIMIT_BYTES,
) -> list[Path]:
    return save_uploaded_meet_files(
        upload_dir,
        uploaded_files,
        max_files=max_files,
        max_batch_bytes=max_batch_bytes,
        stored_file_limit=stored_file_limit,
        storage_limit_bytes=storage_limit_bytes,
    )
