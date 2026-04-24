from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sqlite3
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterable, TextIO


DEFAULT_DB_PATH = Path("results/hy3_swimmers.sqlite")
CSV_HEADERS = [
    "source_file",
    "line_number",
    "member_key",
    "usaswimming_id",
    "hy3_member_number",
    "gender",
    "last_name",
    "first_name",
    "preferred_name",
    "middle_initial",
    "age",
    "dob",
    "team_code",
]
USASWIMMING_ID_RE = re.compile(r"^[A-Z0-9*]{14}$")


@dataclass(frozen=True)
class Hy3Swimmer:
    source_file: str
    line_number: int
    gender: str
    hy3_member_number: str
    last_name: str
    first_name: str
    preferred_name: str
    middle_initial: str
    age: int | None
    usaswimming_id: str | None
    dob: str | None
    team_code: str
    raw_record: str


@dataclass(frozen=True)
class FmcMatch:
    swimmer_id: int
    name: str
    gender: str


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def normalize_name_key(value: str) -> str:
    cleaned = "".join(character.lower() if character.isalnum() else " " for character in (value or ""))
    return " ".join(cleaned.split())


def parse_age(raw_value: str) -> int | None:
    text = raw_value.strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_dob(raw_value: str) -> str | None:
    text = raw_value.strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        return f"{text[4:8]}-{text[0:2]}-{text[2:4]}"
    return text


def normalize_usaswimming_id(raw_value: str) -> str | None:
    text = "".join(character for character in (raw_value or "").upper() if character.isalnum() or character == "*")
    if not text:
        return None
    if USASWIMMING_ID_RE.fullmatch(text):
        return text
    return None


def extract_usaswimming_id(padded_d1_record: str) -> str | None:
    # HY3 exports are inconsistent about the 14-char ID offset in D1 rows.
    # Prefer the legacy slice first, then fall back to the newer offset.
    for start, end in ((71, 85), (69, 83)):
        candidate = normalize_usaswimming_id(padded_d1_record[start:end])
        if candidate:
            return candidate
    return None


def swimmer_display_name(swimmer: Hy3Swimmer) -> str:
    return " ".join(part for part in [swimmer.preferred_name or swimmer.first_name, swimmer.last_name] if part)


def find_fmc_match(connection: sqlite3.Connection, swimmer: Hy3Swimmer) -> FmcMatch | None:
    try:
        rows = connection.execute(
            """
            SELECT swimmer_id, name, gender
            FROM swimmers
            WHERE gender = ?
            """,
            (swimmer.gender,),
        ).fetchall()
    except sqlite3.OperationalError:
        return None

    target_names = {
        normalize_name_key(swimmer_display_name(swimmer)),
        normalize_name_key(f"{swimmer.first_name} {swimmer.last_name}"),
    }
    matches = [
        FmcMatch(swimmer_id=row["swimmer_id"], name=row["name"], gender=row["gender"])
        for row in rows
        if normalize_name_key(row["name"]) in target_names
    ]
    if len(matches) == 1:
        return matches[0]
    return None


def build_member_key(swimmer: Hy3Swimmer, *, fmc_match: FmcMatch | None = None) -> str:
    if swimmer.usaswimming_id:
        return swimmer.usaswimming_id
    if fmc_match is not None:
        return f"FMC-{fmc_match.swimmer_id}"
    fallback_parts = [
        swimmer.gender,
        swimmer.last_name,
        swimmer.first_name,
        swimmer.preferred_name,
        swimmer.middle_initial,
        swimmer.dob or "",
        swimmer.team_code,
    ]
    digest = hashlib.sha1("|".join(normalize_text(part).upper() for part in fallback_parts).encode("utf-8")).hexdigest()
    return f"HY3-{digest[:16].upper()}"


def parse_d1_line(line: str, *, source_file: str, line_number: int) -> Hy3Swimmer | None:
    record = line.rstrip("\r\n")
    if not record.startswith("D1"):
        return None

    padded = record.ljust(130)
    return Hy3Swimmer(
        source_file=source_file,
        line_number=line_number,
        gender=normalize_text(padded[2:3]),
        hy3_member_number=normalize_text(padded[3:8]),
        last_name=normalize_text(padded[8:28]),
        first_name=normalize_text(padded[28:48]),
        preferred_name=normalize_text(padded[48:68]),
        middle_initial=normalize_text(padded[68:69]),
        age=parse_age(padded[69:71]),
        usaswimming_id=extract_usaswimming_id(padded),
        dob=parse_dob(padded[87:95]),
        team_code=normalize_text(padded[95:100]),
        raw_record=record,
    )


def parse_hy3_stream(stream: TextIO, *, source_file: str) -> list[Hy3Swimmer]:
    swimmers: list[Hy3Swimmer] = []
    for line_number, line in enumerate(stream, start=1):
        swimmer = parse_d1_line(line, source_file=source_file, line_number=line_number)
        if swimmer is not None:
            swimmers.append(swimmer)
    return swimmers


def parse_hy3_file(input_path: Path) -> list[Hy3Swimmer]:
    source_file = str(input_path.resolve())
    with input_path.open("r", encoding="latin-1") as handle:
        return parse_hy3_stream(handle, source_file=source_file)


def connect_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS hy3_imports (
            source_file TEXT PRIMARY KEY,
            imported_at TEXT NOT NULL,
            row_count INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS hy3_members (
            member_key TEXT PRIMARY KEY,
            usaswimming_id TEXT,
            fmc_swimmer_id INTEGER,
            fmc_name TEXT,
            gender TEXT NOT NULL,
            last_name TEXT NOT NULL,
            first_name TEXT NOT NULL,
            preferred_name TEXT NOT NULL,
            middle_initial TEXT NOT NULL,
            dob TEXT,
            latest_age INTEGER,
            latest_team_code TEXT NOT NULL,
            last_imported_at TEXT NOT NULL
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_hy3_members_usaswimming_id
        ON hy3_members (usaswimming_id)
        WHERE usaswimming_id IS NOT NULL;

        CREATE INDEX IF NOT EXISTS idx_hy3_members_name
        ON hy3_members (last_name, first_name);

        CREATE TABLE IF NOT EXISTS hy3_swimmer_records (
            source_file TEXT NOT NULL,
            line_number INTEGER NOT NULL,
            member_key TEXT NOT NULL,
            usaswimming_id TEXT,
            fmc_swimmer_id INTEGER,
            hy3_member_number TEXT NOT NULL,
            gender TEXT NOT NULL,
            last_name TEXT NOT NULL,
            first_name TEXT NOT NULL,
            preferred_name TEXT NOT NULL,
            middle_initial TEXT NOT NULL,
            age INTEGER,
            dob TEXT,
            team_code TEXT NOT NULL,
            raw_record TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            PRIMARY KEY (source_file, line_number)
        );

        CREATE INDEX IF NOT EXISTS idx_hy3_swimmer_records_member_key
        ON hy3_swimmer_records (member_key);

        CREATE INDEX IF NOT EXISTS idx_hy3_swimmer_records_usaswimming_id
        ON hy3_swimmer_records (usaswimming_id);

        CREATE INDEX IF NOT EXISTS idx_hy3_swimmer_records_name
        ON hy3_swimmer_records (last_name, first_name);
        """
    )
    connection.commit()


def replace_source_swimmers(
    connection: sqlite3.Connection,
    *,
    source_file: str,
    swimmers: Iterable[Hy3Swimmer],
    imported_at: str,
    roster_connection: sqlite3.Connection | None = None,
) -> int:
    swimmer_rows = list(swimmers)
    connection.execute("DELETE FROM hy3_swimmer_records WHERE source_file = ?", (source_file,))
    member_rows: dict[str, tuple[object, ...]] = {}
    swimmer_record_rows: list[tuple[object, ...]] = []
    match_connection = roster_connection or connection
    for swimmer in swimmer_rows:
        fmc_match = find_fmc_match(match_connection, swimmer)
        if fmc_match is None:
            continue
        member_key = build_member_key(swimmer, fmc_match=fmc_match)
        member_rows[member_key] = (
            member_key,
            swimmer.usaswimming_id,
            fmc_match.swimmer_id,
            fmc_match.name,
            swimmer.gender,
            swimmer.last_name,
            swimmer.first_name,
            swimmer.preferred_name,
            swimmer.middle_initial,
            swimmer.dob,
            swimmer.age,
            swimmer.team_code,
            imported_at,
        )
        swimmer_record_rows.append(
            (
                swimmer.source_file,
                swimmer.line_number,
                member_key,
                swimmer.usaswimming_id,
                fmc_match.swimmer_id,
                swimmer.hy3_member_number,
                swimmer.gender,
                swimmer.last_name,
                swimmer.first_name,
                swimmer.preferred_name,
                swimmer.middle_initial,
                swimmer.age,
                swimmer.dob,
                swimmer.team_code,
                swimmer.raw_record,
                imported_at,
            )
        )

    for row in member_rows.values():
        (
            member_key,
            usaswimming_id,
            fmc_swimmer_id,
            fmc_name,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            dob,
            latest_age,
            latest_team_code,
            last_imported_at,
        ) = row

        existing = connection.execute(
            "SELECT 1 FROM hy3_members WHERE member_key = ?",
            (member_key,),
        ).fetchone()
        if existing:
            connection.execute(
                """
                UPDATE hy3_members
                SET
                    usaswimming_id = COALESCE(?, usaswimming_id),
                    fmc_swimmer_id = COALESCE(?, fmc_swimmer_id),
                    fmc_name = COALESCE(?, fmc_name),
                    gender = ?,
                    last_name = ?,
                    first_name = ?,
                    preferred_name = ?,
                    middle_initial = ?,
                    dob = COALESCE(?, dob),
                    latest_age = COALESCE(?, latest_age),
                    latest_team_code = ?,
                    last_imported_at = ?
                WHERE member_key = ?
                """,
                (
                    usaswimming_id,
                    fmc_swimmer_id,
                    fmc_name,
                    gender,
                    last_name,
                    first_name,
                    preferred_name,
                    middle_initial,
                    dob,
                    latest_age,
                    latest_team_code,
                    last_imported_at,
                    member_key,
                ),
            )
        else:
            connection.execute(
                """
                INSERT INTO hy3_members (
                    member_key, usaswimming_id, fmc_swimmer_id, fmc_name, gender, last_name, first_name,
                    preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
    connection.executemany(
        """
        INSERT INTO hy3_swimmer_records (
            source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id, hy3_member_number, gender,
            last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
            raw_record, imported_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        swimmer_record_rows,
    )
    existing_import = connection.execute(
        "SELECT 1 FROM hy3_imports WHERE source_file = ?",
        (source_file,),
    ).fetchone()
    if existing_import:
        connection.execute(
            "UPDATE hy3_imports SET imported_at = ?, row_count = ? WHERE source_file = ?",
            (imported_at, len(swimmer_rows), source_file),
        )
    else:
        connection.execute(
            "INSERT INTO hy3_imports (source_file, imported_at, row_count) VALUES (?, ?, ?)",
            (source_file, imported_at, len(swimmer_rows)),
        )
    connection.execute(
        """
        DELETE FROM hy3_members
        WHERE member_key NOT IN (
            SELECT DISTINCT member_key
            FROM hy3_swimmer_records
        )
        """
    )
    connection.commit()
    return len(swimmer_record_rows)


def import_hy3_paths(
    connection: sqlite3.Connection,
    input_paths: Iterable[Path],
    *,
    imported_at: str | None = None,
    roster_connection: sqlite3.Connection | None = None,
) -> list[dict[str, object]]:
    timestamp = imported_at or datetime.now(UTC).isoformat()
    results: list[dict[str, object]] = []
    for input_path in input_paths:
        resolved_input = Path(input_path)
        swimmers = parse_hy3_file(resolved_input)
        source_file = str(resolved_input.resolve())
        source_count = len(swimmers)
        imported_count = replace_source_swimmers(
            connection,
            source_file=source_file,
            swimmers=swimmers,
            imported_at=timestamp,
            roster_connection=roster_connection,
        )
        results.append(
            {
                "input_path": str(resolved_input),
                "source_file": source_file,
                "source_count": source_count,
                "imported_count": imported_count,
                "excluded_count": source_count - imported_count,
            }
        )
    return results


def fetch_swimmer_rows(
    connection: sqlite3.Connection,
    *,
    source_files: Iterable[str] | None = None,
) -> list[sqlite3.Row]:
    query = """
        SELECT
            source_file,
            line_number,
            member_key,
            usaswimming_id,
            fmc_swimmer_id,
            hy3_member_number,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            age,
            dob,
            team_code
        FROM hy3_swimmer_records
    """
    params: list[str] = []
    selected_files = list(source_files or [])
    if selected_files:
        placeholders = ",".join("?" for _ in selected_files)
        query += f" WHERE source_file IN ({placeholders})"
        params.extend(selected_files)
    query += " ORDER BY source_file, team_code, last_name, first_name, line_number"
    return connection.execute(query, params).fetchall()


def export_csv(
    connection: sqlite3.Connection,
    output_path: Path,
    *,
    source_files: Iterable[str] | None = None,
) -> int:
    rows = fetch_swimmer_rows(connection, source_files=source_files)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_HEADERS)
        for row in rows:
            writer.writerow([row[column] for column in CSV_HEADERS])
    return len(rows)


def fetch_member_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    source_file: str = "",
    limit: int = 200,
) -> list[sqlite3.Row]:
    like_search = f"%{search.strip()}%"
    return connection.execute(
        """
        SELECT
            m.member_key,
            m.usaswimming_id,
            m.fmc_swimmer_id,
            m.fmc_name,
            m.gender,
            m.last_name,
            m.first_name,
            m.preferred_name,
            m.middle_initial,
            m.dob,
            m.latest_age,
            m.latest_team_code,
            m.last_imported_at,
            COUNT(r.line_number) AS record_count,
            COUNT(DISTINCT r.source_file) AS source_count
        FROM hy3_members m
        LEFT JOIN hy3_swimmer_records r ON r.member_key = m.member_key
        WHERE (
            ? = ''
            OR m.last_name LIKE ?
            OR m.first_name LIKE ?
            OR m.preferred_name LIKE ?
            OR COALESCE(m.usaswimming_id, '') LIKE ?
            OR m.latest_team_code LIKE ?
        )
          AND (
            ? = ''
            OR EXISTS (
                SELECT 1
                FROM hy3_swimmer_records sr
                WHERE sr.member_key = m.member_key
                  AND sr.source_file = ?
            )
          )
        GROUP BY
            m.member_key,
            m.usaswimming_id,
            m.gender,
            m.last_name,
            m.first_name,
            m.preferred_name,
            m.middle_initial,
            m.dob,
            m.latest_age,
            m.latest_team_code,
            m.last_imported_at
        ORDER BY
            CASE WHEN m.usaswimming_id IS NULL OR m.usaswimming_id = '' THEN 1 ELSE 0 END,
            m.usaswimming_id ASC,
            m.last_name ASC,
            m.first_name ASC,
            m.member_key ASC
        LIMIT ?
        """,
        (
            search.strip(),
            like_search,
            like_search,
            like_search,
            like_search,
            like_search,
            source_file,
            source_file,
            limit,
        ),
    ).fetchall()


def fetch_member_records(connection: sqlite3.Connection, member_key: str) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT
            source_file,
            line_number,
            member_key,
            usaswimming_id,
            fmc_swimmer_id,
            hy3_member_number,
            gender,
            last_name,
            first_name,
            preferred_name,
            middle_initial,
            age,
            dob,
            team_code,
            imported_at,
            raw_record
        FROM hy3_swimmer_records
        WHERE member_key = ?
        ORDER BY imported_at DESC, source_file ASC, line_number ASC
        """,
        (member_key,),
    ).fetchall()


def fetch_import_rows(connection: sqlite3.Connection, *, limit: int = 25) -> list[sqlite3.Row]:
    return connection.execute(
        """
        SELECT source_file, imported_at, row_count
        FROM hy3_imports
        ORDER BY imported_at DESC, source_file ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Import HY3 swimmer roster rows (D1 records) into SQLite and optionally export CSV."
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Path(s) to input .hy3 file(s)")
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"SQLite output path (default: {DEFAULT_DB_PATH})",
    )
    parser.add_argument(
        "--csv",
        type=Path,
        help="Optional CSV export path for the rows imported in this run",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    try:
        connection = connect_db(args.db)
        init_db(connection)
        imports = import_hy3_paths(connection, args.inputs)
        imported_sources = [str(item["source_file"]) for item in imports]
        total_rows = 0

        for item in imports:
            imported_count = int(item["imported_count"])
            total_rows += imported_count
            print(
                f"Imported {imported_count} FMC swimmer rows from '{item['input_path']}' into '{args.db}' "
                f"and excluded {int(item['excluded_count'])} non-FMC rows."
            )

        if args.csv is not None:
            exported_count = export_csv(connection, args.csv, source_files=imported_sources)
            print(f"Exported {exported_count} swimmer rows to '{args.csv}'.")

        print(f"Done. Imported {total_rows} swimmer rows across {len(imported_sources)} file(s).")
        return 0
    except FileNotFoundError as error:
        print(f"Error: input file not found: {error.filename}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
