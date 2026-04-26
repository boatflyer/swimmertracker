#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from werkzeug.security import generate_password_hash


def _parse_env_lines(lines: list[str]) -> tuple[dict[str, str], list[tuple[str, str]]]:
    values: dict[str, str] = {}
    ordered: list[tuple[str, str]] = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        values[key] = value
        ordered.append((key, value))
    return values, ordered


def _render_env_with_updates(
    original_lines: list[str],
    *,
    replacements: dict[str, str],
    removals: set[str],
) -> list[str]:
    updated: list[str] = []
    seen: set[str] = set()

    for raw in original_lines:
        if "=" not in raw or raw.strip().startswith("#"):
            updated.append(raw)
            continue

        key, _ = raw.split("=", 1)
        key = key.strip()
        if key in removals:
            seen.add(key)
            continue
        if key in replacements:
            value = replacements[key].replace('"', '\\"')
            updated.append(f'{key}="{value}"\n')
            seen.add(key)
            continue

        updated.append(raw)
        seen.add(key)

    for key, value in replacements.items():
        if key in seen:
            continue
        escaped = value.replace('"', '\\"')
        updated.append(f'{key}="{escaped}"\n')

    return updated


def migrate_env_file(
    env_file: Path,
    *,
    plaintext_key: str,
    hash_keys: tuple[str, ...],
    pepper_key: str,
    backup: bool,
) -> tuple[bool, str]:
    if not env_file.exists():
        return False, f"Env file not found: {env_file}"

    original_lines = env_file.read_text(encoding="utf-8").splitlines(keepends=True)
    values, _ = _parse_env_lines(original_lines)

    plaintext = (values.get(plaintext_key) or "").strip()
    if not plaintext:
        return False, f"{plaintext_key} is empty or missing; nothing to migrate."

    pepper = (values.get(pepper_key) or "").strip()
    if not pepper:
        return False, f"{pepper_key} is empty or missing; cannot build peppered hash."

    password_material = f"{plaintext}{pepper}"
    password_hash = generate_password_hash(password_material)

    replacements = {key: password_hash for key in hash_keys}
    removals = {plaintext_key}
    rendered = _render_env_with_updates(
        original_lines,
        replacements=replacements,
        removals=removals,
    )

    if backup:
        ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        backup_path = env_file.with_name(f"{env_file.name}.bak.{ts}")
        backup_path.write_text("".join(original_lines), encoding="utf-8")

    env_file.write_text("".join(rendered), encoding="utf-8")
    return True, "Migrated plaintext admin password to peppered hash and removed plaintext key."


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Migrate plaintext ADMIN_PASSWORD in .env to hashed ADMIN_PASSWORD_HASH values."
    )
    parser.add_argument("--env-file", default=".env", help="Path to env file (default: .env)")
    parser.add_argument("--plaintext-key", default="ADMIN_PASSWORD", help="Plaintext password key")
    parser.add_argument(
        "--hash-key",
        action="append",
        default=["ADMIN_PASSWORD_HASH", "SWIMRESULTS_ADMIN_PASSWORD_HASH"],
        help="Hash key to set (can be repeated)",
    )
    parser.add_argument(
        "--pepper-key",
        default="SWIMRESULTS_SECRET_KEY",
        help="Secret key env var used as pepper",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        help="Do not write timestamped .env backup",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    hash_keys = tuple(dict.fromkeys(args.hash_key))
    changed, message = migrate_env_file(
        Path(args.env_file),
        plaintext_key=args.plaintext_key,
        hash_keys=hash_keys,
        pepper_key=args.pepper_key,
        backup=not args.no_backup,
    )
    print(message)
    return 0 if changed else 2


if __name__ == "__main__":
    raise SystemExit(main())
