from __future__ import annotations

import argparse
import csv
import hashlib
import re
import sqlite3
import sys
import zlib
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable, Iterable, TextIO


STROKE_LETTER_TO_INT = {"A": 1, "B": 2, "C": 3, "D": 4, "E": 5}
STROKE_LETTER_TO_CODE = {"A": "FR", "B": "BK", "C": "BR", "D": "FL", "E": "IM"}
ROUND_LETTER_TO_NAME = {"P": "Prelims", "F": "Finals", "S": "Swim-off"}
COURSE_LETTER_TO_CODE = {"Y": "Y", "S": "S", "L": "L", "M": "S"}
UNAFFILIATED_TEAM_CODE = "UN0"


@dataclass(frozen=True)
class Hy3MeetInfo:
    name: str
    venue: str
    start_date: str
    end_date: str
    canonical_course: str | None = None


@dataclass(frozen=True)
class Hy3Event:
    member_number: str
    team_code: str
    distance: int
    stroke_letter: str


@dataclass(frozen=True)
class Hy3Result:
    member_number: str
    team_code: str
    distance: int
    stroke_letter: str
    course: str
    round_letter: str
    time_seconds: float
    swimmer_age: int | None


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
DEFAULT_ALLOWED_TEAM_CODES = frozenset({"FMC", "ILFMC"})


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


def normalize_text(value: str) -> str:
    return " ".join(value.split())


def normalize_name_key(value: str) -> str:
    cleaned = "".join(character.lower() if character.isalnum() else " " for character in (value or ""))
    return " ".join(cleaned.split())


def normalize_team_code(value: str) -> str:
    return "".join(character for character in (value or "").upper() if character.isalnum())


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
        candidate = f"{text[4:8]}-{text[0:2]}-{text[2:4]}"
        try:
            datetime.fromisoformat(candidate)
        except ValueError:
            return None
        return candidate
    return None


def normalize_usaswimming_id(raw_value: str) -> str | None:
    text = "".join(character for character in (raw_value or "").upper() if character.isalnum() or character == "*")
    if not text:
        return None
    if USASWIMMING_ID_RE.fullmatch(text):
        return text
    return None


def extract_usaswimming_id(padded_d1_record: str) -> tuple[str | None, str]:
    # HY3 exports use one of two D1 layouts:
    #   "legacy" — USAS ID occupies [71:85]; age lives at [69:71], DOB at [87:95]
    #   "hex"    — USAS ID occupies [69:83]; age lives at [97:99], DOB at [88:96]
    # Return the parsed id plus a layout tag so the rest of parse_d1_line
    # knows where to look for age and DOB.
    legacy = normalize_usaswimming_id(padded_d1_record[71:85])
    if legacy:
        return legacy, "legacy"
    hex_form = normalize_usaswimming_id(padded_d1_record[69:83])
    if hex_form:
        return hex_form, "hex"
    return None, "legacy"


def swimmer_display_name(swimmer: Hy3Swimmer) -> str:
    return " ".join(part for part in [swimmer.preferred_name or swimmer.first_name, swimmer.last_name] if part)


def build_member_key(swimmer: Hy3Swimmer, *, fmc_swimmer_id: int | None = None) -> str:
    if swimmer.usaswimming_id:
        return swimmer.usaswimming_id
    if fmc_swimmer_id is not None:
        return f"FMC-{fmc_swimmer_id}"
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


def parse_c1_team_code(line: str) -> str:
    # C1 records carry the 4-character team code at offset [2:6]; every D1 that
    # follows belongs to that team until the next C1 (or EOF) resets it.
    record = line.rstrip("\r\n")
    if not record.startswith("C1"):
        return ""
    return normalize_text(record.ljust(130)[2:6])


def format_hy3_date(raw_value: str) -> str:
    text = raw_value.strip()
    if len(text) == 8 and text.isdigit():
        return f"{text[4:8]}-{text[0:2]}-{text[2:4]}"
    return ""


def parse_b1_meet(line: str) -> Hy3MeetInfo | None:
    record = line.rstrip("\r\n")
    if not record.startswith("B1"):
        return None
    padded = record.ljust(130)
    return Hy3MeetInfo(
        name=normalize_text(padded[2:47]),
        venue=normalize_text(padded[47:92]),
        start_date=format_hy3_date(padded[92:100]),
        end_date=format_hy3_date(padded[100:108]),
    )


def parse_e1_line(line: str, *, team_code: str = "") -> Hy3Event | None:
    record = line.rstrip("\r\n")
    if not record.startswith("E1"):
        return None
    padded = record.ljust(130)
    member = normalize_text(padded[3:8])
    # The distance occupies a 6-char right-justified field at [15:21]; strokes
    # are a single letter at [21:22]. Older notes referenced a 3-char field
    # at [18:21] which silently truncates 1650 into "650".
    dist_str = padded[15:21].strip()
    stroke = padded[21:22]
    if not member or not dist_str:
        return None
    if stroke not in STROKE_LETTER_TO_INT:
        return None
    try:
        distance = int(dist_str)
    except ValueError:
        return None
    if distance <= 0:
        return None
    return Hy3Event(
        member_number=member,
        team_code=normalize_team_code(team_code),
        distance=distance,
        stroke_letter=stroke,
    )


def parse_e2_line(line: str, *, event: Hy3Event, swimmer_age: int | None = None) -> Hy3Result | None:
    record = line.rstrip("\r\n")
    if not record.startswith("E2"):
        return None
    padded = record.ljust(130)
    round_letter = padded[2:3]
    if round_letter not in ROUND_LETTER_TO_NAME:
        return None
    time_token = padded[3:11].strip()
    course_letter = padded[11:12]
    if course_letter not in COURSE_LETTER_TO_CODE:
        return None
    try:
        time_seconds = float(time_token)
    except ValueError:
        return None
    if time_seconds <= 0:
        return None
    return Hy3Result(
        member_number=event.member_number,
        team_code=event.team_code,
        distance=event.distance,
        stroke_letter=event.stroke_letter,
        course=COURSE_LETTER_TO_CODE[course_letter],
        round_letter=round_letter,
        time_seconds=time_seconds,
        swimmer_age=swimmer_age,
    )


def format_time_text(time_seconds: float) -> str:
    if time_seconds >= 60:
        minutes = int(time_seconds) // 60
        remaining = time_seconds - minutes * 60
        return f"{minutes}:{remaining:05.2f}"
    return f"{time_seconds:.2f}"


def derive_season_id(iso_date: str) -> int | None:
    # US short-course season runs September → August. A meet in January–August
    # belongs to the season that started the previous calendar year.
    if not iso_date or len(iso_date) < 7:
        return None
    try:
        year = int(iso_date[0:4])
        month = int(iso_date[5:7])
    except ValueError:
        return None
    start_year = year if month >= 9 else year - 1
    return start_year - 1996


def build_event_id(*, stroke_letter: str, distance: int, course: str, num_legs: int = 1) -> str:
    stroke_int = STROKE_LETTER_TO_INT.get(stroke_letter, 0)
    return f"{stroke_int}|{distance}|{course}|{num_legs}"


def build_event_name(*, stroke_letter: str, distance: int) -> str:
    stroke_code = STROKE_LETTER_TO_CODE.get(stroke_letter, "")
    return f"{distance} {stroke_code}".strip()


def build_meet_id(meet: Hy3MeetInfo) -> int:
    key = f"{meet.name}|{meet.start_date}".encode("utf-8")
    return zlib.crc32(key)


def parse_d1_line(
    line: str,
    *,
    source_file: str,
    line_number: int,
    team_code: str,
) -> Hy3Swimmer | None:
    record = line.rstrip("\r\n")
    if not record.startswith("D1"):
        return None

    padded = record.ljust(130)
    usaswimming_id, layout = extract_usaswimming_id(padded)
    if layout == "hex":
        age = parse_age(padded[97:99])
        dob = parse_dob(padded[88:96])
    else:
        age = parse_age(padded[69:71])
        dob = parse_dob(padded[87:95])
    return Hy3Swimmer(
        source_file=source_file,
        line_number=line_number,
        gender=normalize_text(padded[2:3]),
        hy3_member_number=normalize_text(padded[3:8]),
        last_name=normalize_text(padded[8:28]),
        first_name=normalize_text(padded[28:48]),
        preferred_name=normalize_text(padded[48:68]),
        middle_initial=normalize_text(padded[68:69]),
        age=age,
        usaswimming_id=usaswimming_id,
        dob=dob,
        team_code=team_code,
        raw_record=record,
    )


def parse_hy3_stream(stream: TextIO, *, source_file: str) -> list[Hy3Swimmer]:
    swimmers, _meet, _results = _parse_hy3_stream_full(stream, source_file=source_file)
    return swimmers


def _parse_hy3_stream_full(
    stream: TextIO,
    *,
    source_file: str,
) -> tuple[list[Hy3Swimmer], Hy3MeetInfo | None, list[Hy3Result]]:
    swimmers: list[Hy3Swimmer] = []
    current_team_code = ""
    last_event: Hy3Event | None = None
    last_swimmer: Hy3Swimmer | None = None
    meet: Hy3MeetInfo | None = None
    results: list[Hy3Result] = []
    for line_number, line in enumerate(stream, start=1):
        prefix = line[:2]
        if prefix == "B1" and meet is None:
            meet = parse_b1_meet(line)
            continue
        if prefix == "C1":
            current_team_code = parse_c1_team_code(line)
            last_swimmer = None
            continue
        if prefix == "D1":
            swimmer = parse_d1_line(
                line,
                source_file=source_file,
                line_number=line_number,
                team_code=current_team_code,
            )
            last_swimmer = swimmer
            if swimmer is not None:
                swimmers.append(swimmer)
            continue
        if prefix == "E1":
            last_event = parse_e1_line(line, team_code=current_team_code)
            continue
        if prefix == "E2":
            if last_event is None:
                continue
            swimmer_age = last_swimmer.age if last_swimmer is not None else None
            result = parse_e2_line(line, event=last_event, swimmer_age=swimmer_age)
            if result is not None:
                results.append(result)
            continue
    result_courses = {result.course for result in results}
    if meet is not None and len(result_courses) == 1:
        meet = replace(meet, canonical_course=next(iter(result_courses)))
    return swimmers, meet, results


def parse_hy3_file(input_path: Path) -> list[Hy3Swimmer]:
    source_file = str(input_path.resolve())
    with input_path.open("r", encoding="latin-1") as handle:
        return parse_hy3_stream(handle, source_file=source_file)


def parse_hy3_file_full(
    input_path: Path,
) -> tuple[list[Hy3Swimmer], Hy3MeetInfo | None, list[Hy3Result]]:
    source_file = str(input_path.resolve())
    with input_path.open("r", encoding="latin-1") as handle:
        return _parse_hy3_stream_full(handle, source_file=source_file)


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


def upsert_swimmer_profile(
    roster_connection: sqlite3.Connection,
    swimmer: Hy3Swimmer,
    *,
    imported_at: str,
) -> int | None:
    # Create or update a row in the `swimmers` roster, keyed by USA Swimming ID.
    # Returns the swimmer_id of the upserted row, or None when the swimmer has
    # no USA Swimming ID (those should be filtered out by the caller).
    if not swimmer.usaswimming_id:
        return None

    display_name = swimmer_display_name(swimmer) or f"{swimmer.first_name} {swimmer.last_name}".strip()
    if not display_name:
        return None

    existing = roster_connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
        (swimmer.usaswimming_id,),
    ).fetchone()

    if existing is not None:
        swimmer_id = int(existing["swimmer_id"])
        roster_connection.execute(
            """
            UPDATE swimmers
            SET name = ?,
                gender = ?,
                swimmer_age = COALESCE(?, swimmer_age),
                last_seen_at = ?,
                last_synced_at = ?,
                last_error = NULL
            WHERE swimmer_id = ?
            """,
            (
                display_name,
                swimmer.gender,
                swimmer.age,
                imported_at,
                imported_at,
                swimmer_id,
            ),
        )
        return swimmer_id

    roster_connection.execute(
        """
        INSERT INTO swimmers (
            name, gender, hometown, swimmer_age,
            roster_page, roster_url, swimmer_url,
            last_seen_at, last_synced_at, last_error, usaswimming_id
        ) VALUES (?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL, ?)
        """,
        (
            display_name,
            swimmer.gender,
            swimmer.age,
            f"hy3://{swimmer.usaswimming_id}",
            f"hy3://{swimmer.usaswimming_id}",
            imported_at,
            imported_at,
            swimmer.usaswimming_id,
        ),
    )
    # The `swimmers` view in multi-tenant mode routes INSERTs through an
    # INSTEAD OF trigger, so cursor.lastrowid is not reliable. Look the row
    # back up by the unique key we just wrote.
    row = roster_connection.execute(
        "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
        (swimmer.usaswimming_id,),
    ).fetchone()
    if row is None:
        return None
    return int(row["swimmer_id"])


def replace_source_swimmers(
    connection: sqlite3.Connection,
    *,
    source_file: str,
    swimmers: Iterable[Hy3Swimmer],
    imported_at: str,
    roster_connection: sqlite3.Connection | None = None,
    allowed_team_codes: Iterable[str] | None = None,
    include_all_teams: bool = False,
    identity_resolver_fn: Callable[[sqlite3.Connection, Hy3Swimmer], tuple[int | None, str]] | None = None,
    resolution_counts: dict[str, int] | None = None,
) -> int:
    swimmer_rows = list(swimmers)
    allowed_codes = {
        normalize_team_code(code)
        for code in (() if include_all_teams else (allowed_team_codes or DEFAULT_ALLOWED_TEAM_CODES))
        if normalize_team_code(code)
    }
    connection.execute("DELETE FROM hy3_swimmer_records WHERE source_file = ?", (source_file,))
    member_rows: dict[str, tuple[object, ...]] = {}
    swimmer_record_rows: list[tuple[object, ...]] = []
    roster = roster_connection or connection
    for swimmer in swimmer_rows:
        swimmer_team_code = normalize_team_code(swimmer.team_code)
        if allowed_codes and swimmer_team_code not in allowed_codes:
            continue
        if identity_resolver_fn is not None:
            fmc_swimmer_id, resolution_status = identity_resolver_fn(roster, swimmer)
            if resolution_counts is not None:
                resolution_counts[resolution_status] = resolution_counts.get(resolution_status, 0) + 1
        else:
            if not swimmer.usaswimming_id:
                continue
            fmc_swimmer_id = upsert_swimmer_profile(roster, swimmer, imported_at=imported_at)
        member_key = build_member_key(swimmer, fmc_swimmer_id=fmc_swimmer_id)
        member_rows[member_key] = (
            member_key,
            swimmer.usaswimming_id,
            fmc_swimmer_id,
            swimmer_display_name(swimmer),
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
                fmc_swimmer_id,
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
    if roster is not connection:
        roster.commit()
    return len(swimmer_record_rows)


def write_meet_results(
    roster_connection: sqlite3.Connection,
    *,
    source_file: str,
    meet: Hy3MeetInfo,
    swimmer_ids_by_member: dict[tuple[str, str], int],
    hy3_results: Iterable[Hy3Result],
) -> int:
    meet_id = build_meet_id(meet)
    season_id = derive_season_id(meet.start_date)

    # Refresh rows for this meet so re-imports produce a clean slate.
    roster_connection.execute(
        "DELETE FROM results WHERE meet_id = ? AND source_url = ?",
        (meet_id, source_file),
    )
    roster_connection.execute(
        "DELETE FROM swimmer_meets WHERE meet_id = ? AND source_url = ?",
        (meet_id, source_file),
    )

    written = 0
    swimmer_meet_seen: set[int] = set()
    for result in hy3_results:
        swimmer_id = swimmer_ids_by_member.get(
            (normalize_team_code(result.team_code), result.member_number)
        )
        if swimmer_id is None:
            continue
        event_id = build_event_id(
            stroke_letter=result.stroke_letter,
            distance=result.distance,
            course=result.course,
        )
        event_name = build_event_name(
            stroke_letter=result.stroke_letter,
            distance=result.distance,
        )
        time_text = format_time_text(result.time_seconds)
        round_name = ROUND_LETTER_TO_NAME[result.round_letter]
        result_url = f"hy3://{swimmer_id}/{meet_id}/{event_id}/{round_name}"

        if swimmer_id not in swimmer_meet_seen:
            roster_connection.execute(
                """
                INSERT OR REPLACE INTO swimmer_meets
                    (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    swimmer_id,
                    meet_id,
                    meet.name or f"Meet {meet_id}",
                    meet.start_date or None,
                    f"hy3://{meet_id}",
                    source_file,
                ),
            )
            swimmer_meet_seen.add(swimmer_id)

        roster_connection.execute(
            """
            INSERT OR REPLACE INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance, event_stroke,
                num_legs, round_name, time_text, time_seconds,
                place_text, improvement_text, flags, result_url, source_url
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                swimmer_id,
                meet_id,
                season_id,
                result.swimmer_age,
                None,
                event_id,
                event_name,
                result.course,
                result.distance,
                str(STROKE_LETTER_TO_INT.get(result.stroke_letter, "")),
                1,
                round_name,
                time_text,
                result.time_seconds,
                None,
                None,
                None,
                result_url,
                source_file,
            ),
        )
        written += 1
    return written


def import_hy3_paths(
    connection: sqlite3.Connection,
    input_paths: Iterable[Path],
    *,
    imported_at: str | None = None,
    roster_connection: sqlite3.Connection | None = None,
    allowed_team_codes: Iterable[str] | None = None,
    include_all_teams: bool = False,
    identity_resolver_fn: Callable[[sqlite3.Connection, Hy3Swimmer], tuple[int | None, str]] | None = None,
) -> list[dict[str, object]]:
    timestamp = imported_at or datetime.now(UTC).isoformat()
    roster = roster_connection or connection
    results: list[dict[str, object]] = []
    for input_path in input_paths:
        resolved_input = Path(input_path)
        swimmers, meet, hy3_results = parse_hy3_file_full(resolved_input)
        source_file = str(resolved_input.resolve())
        source_count = len(swimmers)
        resolution_counts: dict[str, int] = {}
        imported_count = replace_source_swimmers(
            connection,
            source_file=source_file,
            swimmers=swimmers,
            imported_at=timestamp,
            roster_connection=roster_connection,
            allowed_team_codes=allowed_team_codes,
            include_all_teams=include_all_teams,
            identity_resolver_fn=identity_resolver_fn,
            resolution_counts=resolution_counts,
        )

        results_written = 0
        if meet is not None and imported_count > 0:
            swimmer_ids_by_member = _fetch_swimmer_ids_by_member_number(
                connection, source_file=source_file
            )
            results_written = write_meet_results(
                roster,
                source_file=source_file,
                meet=meet,
                swimmer_ids_by_member=swimmer_ids_by_member,
                hy3_results=hy3_results,
            )
            roster.commit()

        results.append(
            {
                "input_path": str(resolved_input),
                "source_file": source_file,
                "source_count": source_count,
                "imported_count": imported_count,
                "excluded_count": source_count - imported_count,
                "matched_count": resolution_counts.get("matched", 0),
                "created_profiles": resolution_counts.get("created", 0),
                "unresolved_count": resolution_counts.get("unresolved", 0),
                "identity_excluded_count": resolution_counts.get("excluded", 0) + resolution_counts.get("ignored", 0),
                "results_written": results_written,
                "meet_name": meet.name if meet else "",
            }
        )
    return results


def _fetch_swimmer_ids_by_member_number(
    connection: sqlite3.Connection,
    *,
    source_file: str,
) -> dict[tuple[str, str], int]:
    # hy3_swimmer_records is the canonical mapping from member_number (HY3
    # per-team ID on D1 rows) to the upserted swimmer profile.
    rows = connection.execute(
        """
        SELECT
            r.team_code,
            r.hy3_member_number AS member_number,
            m.fmc_swimmer_id AS swimmer_id
        FROM hy3_swimmer_records r
        JOIN hy3_members m ON m.member_key = r.member_key
        WHERE r.source_file = ?
          AND m.fmc_swimmer_id IS NOT NULL
        """,
        (source_file,),
    ).fetchall()
    mapping: dict[tuple[str, str], int] = {}
    for row in rows:
        member = row["member_number"]
        swimmer_id = row["swimmer_id"]
        if not member or swimmer_id is None:
            continue
        mapping[(normalize_team_code(row["team_code"]), str(member))] = int(swimmer_id)
    return mapping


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
