"""Admin authentication using a flat file of `email:password_hash` lines.

`mylogin.txt` (or whatever `SWIMRESULTS_ADMIN_LOGIN_FILE` points at) is the
bootstrap source for admin sign-in. Each non-empty, non-comment line:

    admin@example.com:scrypt:32768:8:1$...$...

Generate the hash with `werkzeug.security.generate_password_hash(password)`
or via `python -m app.config --generate-coach-hash` (existing CLI helper).

The file is reloaded on every login attempt so a freshly added line takes
effect without restarting the app. Admins promoted via the UI live in the
DB (`coach_accounts.role IN ('admin', 'owner')`) and don't need an entry here.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from werkzeug.security import check_password_hash

from auth.service import is_bounded_auth_password

logger = logging.getLogger(__name__)


DEFAULT_ADMIN_LOGIN_FILE = "mylogin.txt"


def admin_login_file_path() -> Path:
    raw = (os.getenv("SWIMRESULTS_ADMIN_LOGIN_FILE") or DEFAULT_ADMIN_LOGIN_FILE).strip()
    return Path(raw).expanduser()


def _parse_admin_login_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    entries: dict[str, str] = {}
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if ":" not in line:
                continue
            email, password_hash = line.split(":", 1)
            email = email.strip().lower()
            password_hash = password_hash.strip()
            if email and password_hash:
                entries[email] = password_hash
    except OSError as exc:
        logger.warning("admin login file unreadable: %s", exc)
        return {}
    return entries


def _admin_entries_from_env() -> dict[str, str]:
    email = (
        (os.getenv("SWIMRESULTS_ADMIN_EMAIL") or "").strip().lower()
        or (os.getenv("ADMIN_LOGIN") or "").strip().lower()
    )
    password_hash = (
        (os.getenv("SWIMRESULTS_ADMIN_PASSWORD_HASH") or "").strip()
        or (os.getenv("ADMIN_PASSWORD_HASH") or "").strip()
    )
    if not email or not password_hash:
        return {}
    return {email: password_hash}


def _combined_admin_entries() -> dict[str, str]:
    entries = _parse_admin_login_file(admin_login_file_path())
    entries.update(_admin_entries_from_env())
    return entries


def _password_candidates(password: str) -> list[str]:
    candidates = [password]
    pepper = (os.getenv("SWIMRESULTS_SECRET_KEY") or "").strip()
    if pepper:
        candidates.append(f"{password}{pepper}")
    return candidates


def verify_password_with_optional_pepper(password_hash: str, password: str) -> bool:
    """Verify password against hash, supporting optional secret-key pepper.

    If `SWIMRESULTS_SECRET_KEY` is set, this accepts hashes generated from
    either `password` or `password + secret_key`.
    """

    if not password_hash or not is_bounded_auth_password(password):
        return False
    try:
        for candidate in _password_candidates(password):
            if check_password_hash(password_hash, candidate):
                return True
    except ValueError:
        logger.warning("Invalid admin password hash format")
        return False
    return False


def verify_admin_credentials(email: str, password: str) -> bool:
    """Return True if (email, password) matches a line in the admin login file."""
    if not email or not password:
        return False
    entries = _combined_admin_entries()
    expected_hash = entries.get(email.strip().lower())
    if not expected_hash:
        return False
    return verify_password_with_optional_pepper(expected_hash, password)


def admin_login_file_emails() -> list[str]:
    """Return the list of admin emails listed in the file (for the UI)."""
    return sorted(_combined_admin_entries().keys())


def admin_login_password_hash(email: str) -> str | None:
    """Return the stored password hash for `email`, or None if absent.
    Used to materialize a DB owner row that mirrors the file entry."""
    entries = _combined_admin_entries()
    return entries.get(email.strip().lower())
