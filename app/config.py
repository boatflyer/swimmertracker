from __future__ import annotations

import argparse
import getpass
import os
from dataclasses import dataclass, field
from pathlib import Path

from werkzeug.security import generate_password_hash


@dataclass
class AppConfig:
    results_db_path: Path = Path("results/fmc_swimcloud.sqlite")
    hy3_db_path: Path = Path("results/hy3_swimmers.sqlite")
    standards_db_path: Path = Path("standards/standards.sqlite")
    secret_key: str = field(default_factory=lambda: os.getenv("SWIMRESULTS_SECRET_KEY", "swimresults-local-dev-secret"))
    coach_email: str = field(default_factory=lambda: os.getenv("COACH_LOGIN_EMAIL", "example@example.com").strip().lower())
    coach_password_hash: str = field(default_factory=lambda: os.getenv("COACH_LOGIN_PASSWORD_HASH", generate_password_hash("1234")).strip())
    session_lifetime_hours: int = 12
    hy3_upload_dir: Path = Path("results/hy3_uploads")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Utility commands for swimresults application config.")
    parser.add_argument(
        "--generate-hash",
        action="store_true",
        help="Generate a scrypt password hash for COACH_LOGIN_PASSWORD_HASH.",
    )
    parser.add_argument(
        "--password",
        default="",
        help="Plaintext password to hash. If omitted, prompt securely.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not args.generate_hash:
        parser.print_help()
        return 0

    password = args.password
    if not password:
        password = getpass.getpass("Password to hash: ")
    if not password:
        print("Password cannot be empty.")
        return 2

    print(generate_password_hash(password))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
