from __future__ import annotations

import argparse
import getpass

from werkzeug.security import generate_password_hash


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Swimresults website credential utilities."
    )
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
