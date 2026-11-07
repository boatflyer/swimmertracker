from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path
from typing import Callable

from flask import Flask

from swimresults.shared.upload_limits import (
    MAX_MEET_FILES_PER_UPLOAD,
    MAX_MEET_UPLOAD_BYTES,
    MEBIBYTE,
    UPLOAD_MULTIPART_OVERHEAD_BYTES,
    UPLOAD_THROTTLE_BYTES_PER_SECOND,
)


_DEV_SECRET_FALLBACK = "swimresults-local-dev-secret"
_SECRET_KEY_LINE = 4  # 1-indexed line in mylogin.txt that holds the Flask secret key
_ENV_LOADED = False


def load_env_file() -> None:
    """Load key-value pairs from .env into os.environ if unset.

    Supports simple dotenv lines of the form KEY=VALUE and ignores blanks,
    comments, and malformed lines. Existing environment variables always win.
    """

    global _ENV_LOADED
    if _ENV_LOADED:
        return

    env_path = Path((os.getenv("SWIMRESULTS_ENV_FILE") or ".env").strip()).expanduser()
    if not env_path.is_file():
        _ENV_LOADED = True
        return

    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if not key:
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
                value = value[1:-1]
            os.environ.setdefault(key, value)
    except OSError:
        # Fail open for local/dev ergonomics; production should provide env vars
        # explicitly via systemd or process manager.
        pass

    _ENV_LOADED = True


def _is_local_run() -> bool:
    """Heuristic for "this is a developer running locally" used to relax
    a couple of security checks (default secret key, insecure cookies).
    Production runs (waitress on a non-loopback host) must opt out by
    setting the relevant env vars explicitly."""
    flag = (os.getenv("SWIMRESULTS_LOCAL_DEV") or "").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    if flag in {"0", "false", "no"}:
        return False
    return False


def _read_secret_key_from_login_file() -> str:
    """Read the Flask secret key from line 4 of `mylogin.txt`.

    The same file holds admin email/password-hash entries for `auth.admin_login`,
    so we keep both secrets in one place that systemd can deploy as a single
    unit. Lines 1–3 are conventionally:

        1: <admin email>:<password hash>
        2: # comment or another admin
        3: # blank or comment
        4: <secret key>

    Lines past 4 are ignored (free for additional admin entries).
    """
    from swimresults.access.admin_login import admin_login_file_path

    path = admin_login_file_path()
    if not path.is_file():
        return ""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    if len(lines) < _SECRET_KEY_LINE:
        return ""
    return lines[_SECRET_KEY_LINE - 1].strip()


def configure_runtime_app(
    app: Flask,
    *,
    db_path: Path,
    standards_db_path: Path,
    set_active_standards_db_path_fn: Callable[[Path], None],
    ensure_standards_db_fn: Callable[[Path], None],
) -> None:
    load_env_file()
    secret_key = os.getenv("SWIMRESULTS_SECRET_KEY", "").strip()
    if not secret_key or secret_key == _DEV_SECRET_FALLBACK:
        # Fall back to line 4 of `mylogin.txt`, which is where production
        # stores the secret key (alongside the admin login file). The env
        # var still wins so local dev / CI / containers can override.
        secret_key = _read_secret_key_from_login_file()
    if not secret_key or secret_key == _DEV_SECRET_FALLBACK:
        if not _is_local_run():
            raise SystemExit(
                "SWIMRESULTS_SECRET_KEY must be set (env var or line 4 of mylogin.txt) "
                "to a strong secret for production. Set SWIMRESULTS_LOCAL_DEV=1 only "
                "for local development."
            )
        secret_key = _DEV_SECRET_FALLBACK
    app.secret_key = secret_key

    insecure_cookies_env = (
        (os.getenv("SWIMRESULTS_INSECURE_COOKIES") or "").strip().lower()
    )
    insecure_cookies = insecure_cookies_env in {"1", "true", "yes"} or _is_local_run()
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = not insecure_cookies
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=7)
    app.config["DB_PATH"] = str(db_path)
    app.config["RESULTS_DB_PATH"] = str(db_path)
    app.config["STANDARDS_DB_PATH"] = str(standards_db_path)
    try:
        max_upload_mb = max(
            1, min(100, int(os.getenv("SWIMRESULTS_MAX_UPLOAD_MB", "100")))
        )
    except ValueError:
        max_upload_mb = MAX_MEET_UPLOAD_BYTES // MEBIBYTE
    app.config["MAX_UPLOAD_BYTES"] = max_upload_mb * MEBIBYTE
    app.config["MAX_CONTENT_LENGTH"] = (
        app.config["MAX_UPLOAD_BYTES"] + UPLOAD_MULTIPART_OVERHEAD_BYTES
    )
    try:
        max_hy3_files = max(
            1,
            min(
                MAX_MEET_FILES_PER_UPLOAD,
                int(os.getenv("SWIMRESULTS_MAX_HY3_FILES", "100")),
            ),
        )
    except ValueError:
        max_hy3_files = MAX_MEET_FILES_PER_UPLOAD
    try:
        upload_rate_mbps = max(
            1, min(5, int(os.getenv("SWIMRESULTS_UPLOAD_RATE_MBPS", "5")))
        )
    except ValueError:
        upload_rate_mbps = UPLOAD_THROTTLE_BYTES_PER_SECOND // MEBIBYTE
    try:
        hy3_storage_mb = max(1, int(os.getenv("SWIMRESULTS_HY3_STORAGE_MB", "512")))
    except ValueError:
        hy3_storage_mb = 512
    try:
        hy3_stored_file_limit = max(
            1, int(os.getenv("SWIMRESULTS_HY3_STORAGE_FILES", "2000"))
        )
    except ValueError:
        hy3_stored_file_limit = 2_000
    app.config["MAX_HY3_FILES"] = max_hy3_files
    app.config["UPLOAD_RATE_BYTES_PER_SECOND"] = upload_rate_mbps * MEBIBYTE
    app.config["HY3_STORED_FILE_LIMIT"] = hy3_stored_file_limit
    app.config["HY3_STORAGE_LIMIT_BYTES"] = hy3_storage_mb * 1024 * 1024

    set_active_standards_db_path_fn(Path(app.config["STANDARDS_DB_PATH"]))
    ensure_standards_db_fn(Path(app.config["STANDARDS_DB_PATH"]))
