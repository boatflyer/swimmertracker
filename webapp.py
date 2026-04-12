from __future__ import annotations

import argparse
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from flask import Flask, Response, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from intake.fmc import init_db as init_results_db
from intake.hy3tosqlite import export_csv as export_hy3_csv
from intake.hy3tosqlite import fetch_import_rows, fetch_member_records, fetch_member_summaries, import_hy3_paths, init_db as init_hy3_db
from intake.standards import connect_standards_db, import_legacy_csv_to_sqlite, init_standards_db


DEFAULT_DB_PATH = Path("results/fmc_swimcloud.sqlite")
DEFAULT_HY3_DB_PATH = Path("results/hy3_swimmers.sqlite")
DEFAULT_STANDARDS_DB_PATH = Path("standards/standards.sqlite")
LEGACY_NATIONAL_STANDARDS_PATH = Path("national_standards.csv")
LEGACY_ILLINOIS_STANDARDS_PATH = Path("illinois_standards.csv")
AGE_GROUPS = ["10 & under", "11-12", "13-14", "15-16", "17-18"]
STANDARD_LABEL_ORDER = ["B", "BB", "A", "AA", "AAA", "AAAA"]
SPREADSHEET_COURSE_CODE = "Y"
SPREADSHEET_COURSE = "SCY"
HY3_UPLOAD_DIR = Path("results/hy3_uploads")
MEET_STANDARD_RULES: tuple[dict[str, Any], ...] = (
    {
        "profile": "illinois_age_group_champs",
        "label": "Age Groups",
        "meet_level": "age_group_champs",
        "patterns": (
            re.compile(r"\bspeedo\b.*\bage\s*group\b", re.IGNORECASE),
            re.compile(r"\bage\s*group\b.*\b(speedo|champ\w*|state)\b", re.IGNORECASE),
        ),
    },
    {
        "profile": "illinois_regional",
        "label": "Regionals",
        "meet_level": "regional",
        "patterns": (
            re.compile(r"\bspeedo\b.*\bregional", re.IGNORECASE),
            re.compile(r"\bregionals?\b", re.IGNORECASE),
        ),
    },
)

FMC_2526_11_12_MEET_FILTERS: tuple[dict[str, Any], ...] = (
    {"tokens": ("hpac sprint fest",), "dates": {"09-27", "09-28"}},
    {
        "tokens": (
            "josh church race me",
            "speedo roundup swim meet",
            "duel meet",
        ),
        "dates": {"10-25", "10-26"},
    },
    {"tokens": ("mac november invitational",), "dates": {"11-07", "11-08", "11-09"}},
    {"tokens": ("speedo classic",), "dates": {"11-21", "11-22", "11-23"}},
    {"tokens": ("cwac rise mid season challenge",), "dates": {"12-06", "12-07"}},
    {
        "tokens": (
            "fg pst 35th annual winter championship",
            "fox holiday classic",
            "florida",
        ),
        "dates": {"12-11", "12-12", "12-13", "12-14"},
    },
    {"tokens": ("mid d tt",), "dates": {"12-30"}},
    {"tokens": ("hosc polar plunge", "hornets"), "dates": {"01-09", "01-10", "01-11"}},
    {
        "tokens": ("circle city classic", "lwsa", "circle city"),
        "dates": {"01-23", "01-24", "01-25"},
    },
    {"tokens": ("px3 go for the cut", "px3"), "dates": {"02-07", "02-08"}},
    {"tokens": ("feed the fire",), "dates": {"02-21", "02-22"}},
    {
        "tokens": ("winter isi regionals", "regionals hosted by bsc", "regionals"),
        "dates": {"02-27", "02-28", "03-01"},
    },
    {
        "tokens": ("illinois lsc 11 14 championship", "state"),
        "dates": {"03-12", "03-13", "03-14", "03-15"},
    },
)
FMC_2526_MANUAL_MEET_FILTERS: dict[str, tuple[dict[str, Any], ...]] = {
    "11-12": FMC_2526_11_12_MEET_FILTERS,
}
FMC_TEAM_MEET_MIN_SWIMMERS = 2
FMC_TEAM_MEET_KEYWORDS: tuple[str, ...] = (
    "regional",
    "regionals",
    "championship",
    "state",
    "speedo classic",
    "feed the fire",
    "go for the cut",
    "circle city",
    "polar plunge",
    "hpac",
    "mid season challenge",
    "winter championship",
    "holiday classic",
)

_ACTIVE_STANDARDS_DB_PATH = DEFAULT_STANDARDS_DB_PATH

COACH_LOGIN_EMAIL = "example@example.com"
COACH_LOGIN_PASSWORD = "1234"
COACH_LOGIN_PASSWORD_HASH = generate_password_hash(COACH_LOGIN_PASSWORD)
SHARE_LINK_DEFAULT_HOURS = 168
SHARE_LINK_DEFAULT_LABEL = "Parent Full Access"
PARENT_SHARE_SCOPE_RESULTS_PAGE = "results_page"
PARENT_SHARE_SCOPE_SPREADSHEET = "spreadsheet_all"
PARENT_SHARE_SCOPE_SPREADSHEET_GROUP = "spreadsheet_group"
PARENT_SHARE_SCOPES = {
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
}


def hash_share_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def is_expired(iso_timestamp: str | None) -> bool:
    if not iso_timestamp:
        return True
    return datetime.fromisoformat(iso_timestamp) <= datetime.now(UTC)


def init_auth_db(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS share_links (
            share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
            token_hash TEXT UNIQUE NOT NULL,
            label TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            last_used_at TEXT,
            use_count INTEGER NOT NULL DEFAULT 0,
            max_uses INTEGER,
            share_scope TEXT NOT NULL DEFAULT 'results_page',
            allowed_season_id INTEGER,
            allowed_gender TEXT,
            allowed_age_group TEXT,
            revoked_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_share_links_expires
        ON share_links (expires_at);
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(share_links)")}
    if "share_scope" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN share_scope TEXT NOT NULL DEFAULT 'results_page'")
    if "allowed_season_id" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_season_id INTEGER")
    if "allowed_gender" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_gender TEXT")
    if "allowed_age_group" not in columns:
        connection.execute("ALTER TABLE share_links ADD COLUMN allowed_age_group TEXT")
    connection.commit()


def fetch_share_link_by_id(connection: sqlite3.Connection, share_link_id: int) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            share_link_id,
            token_hash,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
            use_count,
            max_uses,
            share_scope,
            allowed_season_id,
            allowed_gender,
            allowed_age_group,
            revoked_at
        FROM share_links
        WHERE share_link_id = ?
        """,
        (share_link_id,),
    ).fetchone()
    return dict(row) if row else None


def fetch_share_link_by_token_hash(connection: sqlite3.Connection, token_hash: str) -> dict[str, Any] | None:
    row = connection.execute(
        """
        SELECT
            share_link_id,
            token_hash,
            label,
            created_by,
            created_at,
            expires_at,
            last_used_at,
            use_count,
            max_uses,
            share_scope,
            allowed_season_id,
            allowed_gender,
            allowed_age_group,
            revoked_at
        FROM share_links
        WHERE token_hash = ?
        """,
        (token_hash,),
    ).fetchone()
    return dict(row) if row else None


def is_share_link_active(row: dict[str, Any]) -> bool:
    if row.get("revoked_at"):
        return False
    if is_expired(row.get("expires_at")):
        return False
    return True


def can_activate_share_link(row: dict[str, Any]) -> bool:
    if not is_share_link_active(row):
        return False
    max_uses = row.get("max_uses")
    if max_uses is not None and int(row.get("use_count") or 0) >= int(max_uses):
        return False
    return True


def normalize_parent_share_scope(scope: str | None) -> str:
    value = (scope or "").strip()
    if value in PARENT_SHARE_SCOPES:
        return value
    return PARENT_SHARE_SCOPE_RESULTS_PAGE


def parent_share_scope_label(scope: str | None) -> str:
    mapping = {
        PARENT_SHARE_SCOPE_RESULTS_PAGE: "Results Page",
        PARENT_SHARE_SCOPE_SPREADSHEET: "Spreadsheet App",
        PARENT_SHARE_SCOPE_SPREADSHEET_GROUP: "Spreadsheet Group",
    }
    return mapping.get(normalize_parent_share_scope(scope), "Results Page")


def share_link_landing_path(row: dict[str, Any]) -> str:
    scope = normalize_parent_share_scope(row.get("share_scope"))
    if scope in {PARENT_SHARE_SCOPE_SPREADSHEET, PARENT_SHARE_SCOPE_SPREADSHEET_GROUP}:
        return "/spreadsheet"
    return "/"


def build_parent_permissions(row: dict[str, Any]) -> dict[str, Any]:
    allowed_season_id_raw = row.get("allowed_season_id")
    allowed_season_id = int(allowed_season_id_raw) if allowed_season_id_raw is not None else None
    return {
        "share_link_id": int(row["share_link_id"]),
        "scope": normalize_parent_share_scope(row.get("share_scope")),
        "allowed_season_id": allowed_season_id,
        "allowed_gender": row.get("allowed_gender") or "",
        "allowed_age_group": row.get("allowed_age_group") or "",
    }


def is_safe_next_path(value: str | None) -> bool:
    if not value:
        return False
    return value.startswith("/") and not value.startswith("//")


def verify_coach_credentials(email: str, password: str) -> bool:
    return hmac.compare_digest(email.strip().lower(), COACH_LOGIN_EMAIL) and check_password_hash(COACH_LOGIN_PASSWORD_HASH, password)


def connect_results_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    init_results_db(connection)
    init_auth_db(connection)
    return connection


def connect_hy3_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    init_hy3_db(connection)
    return connection


def set_active_standards_db_path(db_path: Path) -> None:
    global _ACTIVE_STANDARDS_DB_PATH
    resolved = Path(db_path)
    if resolved != _ACTIVE_STANDARDS_DB_PATH:
        _ACTIVE_STANDARDS_DB_PATH = resolved
        load_national_standards.cache_clear()
        load_illinois_standards.cache_clear()


def ensure_standards_db(db_path: Path) -> None:
    if db_path.exists():
        connection = connect_standards_db(db_path)
        try:
            init_standards_db(connection)
        finally:
            connection.close()
        return

    if LEGACY_NATIONAL_STANDARDS_PATH.exists() and LEGACY_ILLINOIS_STANDARDS_PATH.exists():
        import_legacy_csv_to_sqlite(
            db_path,
            LEGACY_NATIONAL_STANDARDS_PATH,
            LEGACY_ILLINOIS_STANDARDS_PATH,
        )
        return

    raise FileNotFoundError(
        f"Standards database not found at '{db_path}' and no legacy CSV files were available to bootstrap it."
    )


def migrate_hy3_tables(*, results_db_path: Path, hy3_db_path: Path) -> None:
    results_db_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(results_db_path)
    source.row_factory = sqlite3.Row
    try:
        source_tables = {row["name"] for row in source.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        hy3_tables = {"hy3_imports", "hy3_members", "hy3_swimmer_records"}
        if not hy3_tables.issubset(source_tables):
            return
        source_count = source.execute("SELECT COUNT(*) FROM hy3_swimmer_records").fetchone()[0]
        target = connect_hy3_db(hy3_db_path)
        try:
            if source_count > 0:
                target.executemany(
                    "INSERT OR REPLACE INTO hy3_imports (source_file, imported_at, row_count) VALUES (?, ?, ?)",
                    source.execute("SELECT source_file, imported_at, row_count FROM hy3_imports").fetchall(),
                )
                target.executemany(
                    """
                    INSERT OR REPLACE INTO hy3_members (
                        member_key, usaswimming_id, fmc_swimmer_id, fmc_name, gender, last_name, first_name,
                        preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    source.execute(
                        """
                        SELECT
                            member_key, usaswimming_id, fmc_swimmer_id, fmc_name, gender, last_name, first_name,
                            preferred_name, middle_initial, dob, latest_age, latest_team_code, last_imported_at
                        FROM hy3_members
                        """
                    ).fetchall(),
                )
                target.executemany(
                    """
                    INSERT OR REPLACE INTO hy3_swimmer_records (
                        source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id, hy3_member_number,
                        gender, last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
                        raw_record, imported_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    source.execute(
                        """
                        SELECT
                            source_file, line_number, member_key, usaswimming_id, fmc_swimmer_id, hy3_member_number,
                            gender, last_name, first_name, preferred_name, middle_initial, age, dob, team_code,
                            raw_record, imported_at
                        FROM hy3_swimmer_records
                        """
                    ).fetchall(),
                )
                target.commit()
            source.executescript(
                """
                DROP TABLE IF EXISTS hy3_swimmer_records;
                DROP TABLE IF EXISTS hy3_members;
                DROP TABLE IF EXISTS hy3_imports;
                """
            )
            source.commit()
        finally:
            target.close()
    finally:
        source.close()


def compute_status(*, result_count: int, last_error: str | None) -> str:
    if last_error:
        return "error"
    if result_count > 0:
        return "ready"
    return "empty"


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


def save_uploaded_hy3_files(upload_dir: Path, uploaded_files: list[Any]) -> list[Path]:
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: list[Path] = []
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    for index, uploaded_file in enumerate(uploaded_files, start=1):
        original_name = (uploaded_file.filename or "").strip()
        if not original_name:
            continue
        safe_name = secure_filename(Path(original_name).name)
        if not safe_name or not safe_name.lower().endswith(".hy3"):
            raise ValueError(f"Unsupported upload '{original_name}'. Only .hy3 files are accepted.")
        target_path = upload_dir / f"{timestamp}-{index:02d}-{safe_name}"
        uploaded_file.save(target_path)
        saved_paths.append(target_path)
    if not saved_paths:
        raise ValueError("Choose at least one .hy3 file to upload.")
    return saved_paths


def age_group_for_age(age: int | None) -> str | None:
    if age is None:
        return None
    if age <= 10:
        return "10 & under"
    if age <= 12:
        return "11-12"
    if age <= 14:
        return "13-14"
    if age <= 16:
        return "15-16"
    return "17-18"


def age_group_for_event_age(event_age: str | None) -> str | None:
    mapping = {
        "UN08": "10 & under",
        "0910": "10 & under",
        "10U": "10 & under",
        "1112": "11-12",
        "UN12": "11-12",
        "1314": "13-14",
        "UN14": "13-14",
        "1516": "15-16",
        "1718": "17-18",
    }
    return mapping.get((event_age or "").upper())


def standards_gender(gender: str) -> str | None:
    return {"M": "Male", "F": "Female"}.get(gender)


def standards_course(course: str | None) -> str | None:
    return {"Y": "SCY", "L": "LCM", "S": "SCM", "M": "SCM"}.get(course or "")


def standards_event_name(result: dict[str, Any]) -> str | None:
    stroke = {
        "1": "FR",
        "2": "BK",
        "3": "BR",
        "4": "FL",
        "5": "IM",
        "6": "FR-R",
        "7": "MED-R",
    }.get(str(result.get("event_stroke") or ""))
    distance = result.get("event_distance")
    if not stroke or distance in (None, ""):
        return None
    return f"{distance} {stroke}"


def normalize_illinois_event_name(event: str) -> str | None:
    text = " ".join((event or "").replace("-", " ").split()).title()
    if not text:
        return None
    try:
        distance_text, stroke_text = text.split(" ", 1)
        distance = int(distance_text)
    except ValueError:
        return None
    stroke = {
        "Free": "FR",
        "Back": "BK",
        "Breast": "BR",
        "Fly": "FL",
        "Im": "IM",
    }.get(stroke_text)
    if stroke is None:
        return None
    return f"{distance} {stroke}"


def illinois_age_label(age: int | None) -> str | None:
    if age is None:
        return None
    if age <= 9:
        return "9&U"
    if age <= 14:
        return str(age)
    return None


def season_label(season_id: int | str | None) -> str:
    if season_id in (None, ""):
        return ""
    numeric_season_id = int(season_id)
    start_year = 1996 + numeric_season_id
    end_year = start_year + 1
    return f"{str(start_year)[-2:]}-{str(end_year)[-2:]}"


def event_sort_key(event_name: str) -> tuple[int, int]:
    try:
        distance_text, stroke = event_name.split(" ", 1)
        distance = int(distance_text)
    except ValueError:
        return (99, 9999)
    stroke_order = {"FR": 0, "BK": 1, "BR": 2, "FL": 3, "IM": 4}
    return (stroke_order.get(stroke, 99), distance)


def normalize_match_text(value: str | None) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", (value or "").lower())
    return " ".join(text.split())


def manual_spreadsheet_meet_filters(*, season_id: int, age_group: str) -> tuple[dict[str, Any], ...]:
    if season_id != 29:
        return ()
    return FMC_2526_MANUAL_MEET_FILTERS.get(age_group, ())


def include_manual_spreadsheet_meet(
    *,
    filters: tuple[dict[str, Any], ...],
    meet_name: str | None,
    meet_date: str | None,
) -> bool:
    normalized_name = normalize_match_text(meet_name)
    if not normalized_name:
        return False

    date_suffix = (meet_date or "")[5:10] if meet_date else ""
    if not date_suffix:
        return False

    for rule in filters:
        if date_suffix not in rule["dates"]:
            continue
        if any(token in normalized_name for token in rule["tokens"]):
            return True
    return False


def likely_fmc_team_meet(meet_name: str | None) -> bool:
    normalized_name = normalize_match_text(meet_name)
    if not normalized_name:
        return False
    return any(keyword in normalized_name for keyword in FMC_TEAM_MEET_KEYWORDS)


def standard_context_text(result: dict[str, Any]) -> str:
    return " ".join(
        str(result.get(key) or "")
        for key in ("meet_name", "round_name", "event_name", "source_url", "result_url")
    )


def resolve_standard_rule(result: dict[str, Any]) -> dict[str, Any] | None:
    context = standard_context_text(result)
    if not context.strip():
        return None
    for rule in MEET_STANDARD_RULES:
        if any(pattern.search(context) for pattern in rule["patterns"]):
            return rule
    return None


@lru_cache(maxsize=1)
def load_national_standards() -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    standards: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    ensure_standards_db(_ACTIVE_STANDARDS_DB_PATH)
    connection = connect_standards_db(_ACTIVE_STANDARDS_DB_PATH)
    try:
        rows = connection.execute(
            """
            SELECT age_group, gender, event, course, standard, time, seconds
            FROM national_standards
            ORDER BY age_group, gender, event, course, seconds ASC
            """
        ).fetchall()
        for row in rows:
            key = (row["age_group"], row["gender"], row["event"], row["course"])
            standards.setdefault(key, []).append(
                {
                    "label": row["standard"],
                    "time": row["time"],
                    "seconds": float(row["seconds"]),
                }
            )
    finally:
        connection.close()
    for key, values in standards.items():
        standards[key] = sorted(values, key=lambda item: item["seconds"])
    return standards


@lru_cache(maxsize=1)
def load_illinois_standards() -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    standards: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    ensure_standards_db(_ACTIVE_STANDARDS_DB_PATH)
    connection = connect_standards_db(_ACTIVE_STANDARDS_DB_PATH)
    try:
        rows = connection.execute(
            """
            SELECT
                age_group,
                gender,
                COALESCE(NULLIF(event_normalized, ''), event) AS lookup_event,
                course,
                meet_level,
                time,
                seconds
            FROM illinois_standards
            ORDER BY age_group, gender, lookup_event, course, meet_level, seconds ASC
            """
        ).fetchall()
        for row in rows:
            key = (
                row["age_group"],
                row["gender"],
                row["lookup_event"],
                row["course"],
                row["meet_level"],
            )
            standards[key] = {
                "label": "Age Groups" if row["meet_level"] == "age_group_champs" else "Regionals",
                "meet_level": row["meet_level"],
                "time": row["time"],
                "seconds": float(row["seconds"]),
            }
    finally:
        connection.close()
    return standards


def national_standards_payload() -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for (age_group, gender, event, course), values in load_national_standards().items():
        payload.append(
            {
                "age_group": age_group,
                "gender": gender,
                "event": event,
                "course": course,
                "standards": values,
            }
        )
    return payload


def classify_illinois_qualifiers(result: dict[str, Any], gender: str) -> dict[str, Any]:
    age = result.get("swimmer_age")
    if age is None:
        age = result.get("current_swimmer_age")
    age_label = illinois_age_label(age)
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if not age_label or not event_name or not course or not standards_gender_value or time_seconds in (None, ""):
        return {
            "illinois_age_label": age_label,
            "regional_cut": None,
            "regional_qualified": False,
            "age_group_cut": None,
            "age_group_qualified": False,
        }

    lookup = load_illinois_standards()
    regional = lookup.get((age_label, standards_gender_value, event_name, course, "regional"))
    age_group_cut = lookup.get((age_label, standards_gender_value, event_name, course, "age_group_champs"))
    numeric_time = float(time_seconds)
    return {
        "illinois_age_label": age_label,
        "regional_cut": regional["time"] if regional else None,
        "regional_qualified": bool(regional and numeric_time <= regional["seconds"]),
        "age_group_cut": age_group_cut["time"] if age_group_cut else None,
        "age_group_qualified": bool(age_group_cut and numeric_time <= age_group_cut["seconds"]),
    }


def spreadsheet_cut_rows(age: int | None, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    age_label = illinois_age_label(age)
    standards_gender_value = standards_gender(gender)
    if age_label is None or standards_gender_value is None:
        return []

    lookup = load_illinois_standards()
    rows: list[dict[str, Any]] = []
    for meet_level, label, style in (
        ("regional", "Regionals", "cutoff-regional"),
        ("age_group_champs", "Age Groups", "cutoff-age-group"),
    ):
        cells: dict[str, str | None] = {}
        has_value = False
        for event in columns:
            match = lookup.get((age_label, standards_gender_value, event, course, meet_level))
            value = match["time"] if match else None
            cells[event] = value
            has_value = has_value or value is not None
        if has_value:
            rows.append({"label": label, "style": style, "cells": cells})
    return rows


def spreadsheet_cell_payload(row: dict[str, Any], gender: str) -> dict[str, Any]:
    qualifiers = classify_illinois_qualifiers(row, gender)
    return {
        "time_text": row["time_text"],
        "time_seconds": row["time_seconds"],
        "regional_qualified": qualifiers["regional_qualified"],
        "age_group_qualified": qualifiers["age_group_qualified"],
    }


def classify_standard(result: dict[str, Any], gender: str) -> dict[str, Any]:
    rule = resolve_standard_rule(result)
    if rule is not None:
        age = result.get("swimmer_age")
        if age is None:
            age = result.get("current_swimmer_age")
        age_label = illinois_age_label(age)
        event_name = standards_event_name(result)
        course = standards_course(result.get("event_course"))
        standards_gender_value = standards_gender(gender)
        time_seconds = result.get("time_seconds")
        if age_label and event_name and course and standards_gender_value and time_seconds not in (None, ""):
            cut = load_illinois_standards().get(
                (age_label, standards_gender_value, event_name, course, rule["meet_level"])
            )
            if cut is not None and float(time_seconds) <= cut["seconds"]:
                return {
                    "standard_label": rule["label"],
                    "standard_class": "cutoff-age-group" if rule["meet_level"] == "age_group_champs" else "cutoff-regional",
                    "age_group": age_group_for_age(age),
                    "standard_profile": rule["profile"],
                }

    age_group = age_group_for_age(result.get("swimmer_age"))
    if age_group is None:
        age_group = age_group_for_age(result.get("current_swimmer_age"))
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if not age_group or not event_name or not course or not standards_gender_value or time_seconds in (None, ""):
        return {"standard_label": None, "standard_class": "standard-none", "age_group": age_group}

    key = (age_group, standards_gender_value, event_name, course)
    candidates = load_national_standards().get(key, [])
    label = None
    for candidate in candidates:
        if float(time_seconds) <= candidate["seconds"]:
            label = candidate["label"]
            break
    standard_class = f"standard-{(label or 'none').lower()}"
    return {
        "standard_label": label,
        "standard_class": standard_class,
        "age_group": age_group,
        "standard_profile": "usa_motivational",
    }


def available_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        {"id": row["season_id"], "label": season_label(row["season_id"])}
        for row in connection.execute(
            "SELECT DISTINCT season_id FROM results WHERE season_id IS NOT NULL ORDER BY season_id DESC"
        ).fetchall()
    ]


def spreadsheet_columns(age_group: str, gender: str, *, course: str = SPREADSHEET_COURSE) -> list[str]:
    if not age_group or not gender:
        return []
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    events = {
        event
        for (standard_age_group, standard_gender, event, standard_course) in load_national_standards().keys()
        if standard_age_group == age_group and standard_gender == standards_gender_value and standard_course == course
    }
    return sorted(events, key=event_sort_key)


def spreadsheet_standard_rows(age_group: str, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    lookup = load_national_standards()
    key_prefix = (age_group, standards_gender_value)
    rows: list[dict[str, Any]] = []
    for label in STANDARD_LABEL_ORDER:
        cells: dict[str, str | None] = {}
        for event in columns:
            matches = lookup.get((key_prefix[0], key_prefix[1], event, course), [])
            match = next((item for item in matches if item["label"] == label), None)
            cells[event] = match["time"] if match else None
        rows.append({"label": label, "cells": cells})
    return rows


def build_spreadsheet_payload(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
) -> dict[str, Any]:
    season_id_value = int(season_id) if season_id else None
    columns = spreadsheet_columns(age_group, gender)
    payload: dict[str, Any] = {
        "filters": {
            "season_id": season_id_value,
            "season_label": season_label(season_id_value),
            "gender": gender,
            "age_group": age_group,
            "course": SPREADSHEET_COURSE,
        },
        "columns": columns,
        "standard_rows": spreadsheet_standard_rows(age_group, gender, columns),
        "top_cut_rows": [],
        "athletes": [],
    }
    if season_id_value is None or not gender or not age_group or not columns:
        return payload

    rows = [
        dict(row)
        for row in connection.execute(
            """
            SELECT
                s.name,
                s.gender,
                s.swimmer_age AS current_swimmer_age,
                s.last_error,
                r.swimmer_id,
                r.season_id,
                r.swimmer_age,
                r.event_age,
                r.time_text,
                r.time_seconds,
                r.event_distance,
                r.event_stroke,
                r.event_course,
                r.event_name,
                r.meet_id,
                m.meet_name,
                m.meet_date
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.season_id = ?
              AND s.gender = ?
            ORDER BY
                r.swimmer_id ASC,
                m.meet_date ASC,
                m.meet_id ASC,
                r.time_seconds ASC
            """,
            (season_id_value, gender),
        ).fetchall()
    ]
    if not rows:
        return payload

    manual_filters = manual_spreadsheet_meet_filters(season_id=season_id_value, age_group=age_group)
    filtered_rows: list[dict[str, Any]] = []
    meet_swimmer_ids: dict[int, set[int]] = {}
    meet_meta: dict[int, dict[str, Any]] = {}

    for row in rows:
        current_age_group = age_group_for_age(row.get("current_swimmer_age"))
        if row.get("last_error") or current_age_group != age_group:
            continue
        if manual_filters and not include_manual_spreadsheet_meet(
            filters=manual_filters,
            meet_name=row.get("meet_name"),
            meet_date=row.get("meet_date"),
        ):
            continue

        filtered_rows.append(row)
        meet_id = row["meet_id"]
        meet_swimmer_ids.setdefault(meet_id, set()).add(row["swimmer_id"])
        meet_meta.setdefault(
            meet_id,
            {
                "meet_name": row.get("meet_name"),
                "meet_date": row.get("meet_date"),
            },
        )

    if not filtered_rows:
        return payload

    if manual_filters:
        allowed_meet_ids = set(meet_swimmer_ids.keys())
    else:
        allowed_meet_ids = {
            meet_id
            for meet_id, swimmer_ids in meet_swimmer_ids.items()
            if len(swimmer_ids) >= FMC_TEAM_MEET_MIN_SWIMMERS
            or likely_fmc_team_meet(meet_meta[meet_id].get("meet_name"))
        }
        if not allowed_meet_ids:
            allowed_meet_ids = set(meet_swimmer_ids.keys())

    athletes: dict[int, dict[str, Any]] = {}
    season_meets: dict[int, dict[str, Any]] = {}
    column_set = set(columns)
    for row in filtered_rows:
        if row["meet_id"] not in allowed_meet_ids:
            continue
        current_age_group = age_group_for_age(row.get("current_swimmer_age"))

        athlete = athletes.setdefault(
            row["swimmer_id"],
            {
                "swimmer_id": row["swimmer_id"],
                "name": row["name"],
                "swimmer_age": row.get("swimmer_age") or row.get("current_swimmer_age"),
                "age_group": current_age_group,
                "season_best": {},
                "meets": {},
                "participated_meet_ids": set(),
            },
        )
        if athlete["swimmer_age"] is None:
            athlete["swimmer_age"] = row.get("swimmer_age") or row.get("current_swimmer_age")
        athlete["participated_meet_ids"].add(row["meet_id"])
        season_meets[row["meet_id"]] = {
            "meet_id": row["meet_id"],
            "meet_name": row["meet_name"],
            "meet_date": row["meet_date"],
        }

        if row.get("event_course") != SPREADSHEET_COURSE_CODE:
            continue
        event = standards_event_name(row)
        if event not in column_set:
            continue
        existing_best = athlete["season_best"].get(event)
        if existing_best is None or (
            row["time_seconds"] is not None
            and existing_best["time_seconds"] is not None
            and row["time_seconds"] < existing_best["time_seconds"]
        ):
            athlete["season_best"][event] = spreadsheet_cell_payload(row, gender)

        meet = athlete["meets"].setdefault(
            row["meet_id"],
            {
                "meet_id": row["meet_id"],
                "meet_name": row["meet_name"],
                "meet_date": row["meet_date"],
                "cells": {},
                "participated": True,
            },
        )
        existing_meet_value = meet["cells"].get(event)
        if existing_meet_value is None or (
            row["time_seconds"] is not None
            and existing_meet_value["time_seconds"] is not None
            and row["time_seconds"] < existing_meet_value["time_seconds"]
        ):
            meet["cells"][event] = spreadsheet_cell_payload(row, gender)

    sorted_season_meets = sorted(season_meets.values(), key=lambda meet: (meet["meet_date"] or "", meet["meet_name"] or ""))
    payload["athletes"] = []
    for athlete in athletes.values():
        athlete_meets: list[dict[str, Any]] = []
        for meet in sorted_season_meets:
            athlete_meet = athlete["meets"].get(
                meet["meet_id"],
                {
                    "meet_id": meet["meet_id"],
                    "meet_name": meet["meet_name"],
                    "meet_date": meet["meet_date"],
                    "cells": {},
                    "participated": False,
                },
            )
            athlete_meet["participated"] = meet["meet_id"] in athlete["participated_meet_ids"]
            athlete_meets.append(athlete_meet)
        if athlete["season_best"] or athlete_meets:
            payload["athletes"].append(
                {
                    "swimmer_id": athlete["swimmer_id"],
                    "name": athlete["name"],
                    "swimmer_age": athlete["swimmer_age"],
                    "age_group": athlete["age_group"],
                    "season_best": athlete["season_best"],
                    "meets": athlete_meets,
                }
            )
    payload["athletes"].sort(key=lambda athlete: athlete["name"])
    distinct_ages = sorted(
        {
            athlete["swimmer_age"]
            for athlete in payload["athletes"]
            if athlete.get("swimmer_age") is not None and illinois_age_label(athlete["swimmer_age"]) is not None
        }
    )
    top_cut_rows: list[dict[str, Any]] = []
    for age in distinct_ages:
        age_label = illinois_age_label(age)
        if age_label is None:
            continue
        for row in spreadsheet_cut_rows(age, gender, columns):
            top_cut_rows.append(
                {
                    "label": f"{row['label']} {age_label}",
                    "style": row["style"],
                    "cells": row["cells"],
                }
            )
    payload["top_cut_rows"] = top_cut_rows
    return payload


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
) -> list[dict[str, Any]]:
    query = """
        WITH swimmer_summary AS (
            SELECT
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                s.last_synced_at,
                s.last_error,
                COUNT(r.rowid) AS result_count,
                COUNT(DISTINCT r.event_id) AS event_count,
                COUNT(DISTINCT r.meet_id) AS meet_count,
                MAX(m.meet_date) AS latest_meet_date,
                GROUP_CONCAT(DISTINCT r.event_course) AS courses
            FROM swimmers s
            LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE (? = '' OR s.name LIKE ?)
              AND (? = '' OR s.gender = ?)
            GROUP BY
                s.swimmer_id,
                s.name,
                s.gender,
                s.swimmer_age,
                s.last_synced_at,
                s.last_error
        )
        SELECT *
        FROM swimmer_summary
        ORDER BY
            CASE
                WHEN latest_meet_date IS NULL THEN 1
                ELSE 0
            END,
            latest_meet_date DESC,
            name ASC
    """
    like_search = f"%{search.strip()}%"
    rows = connection.execute(query, (search.strip(), like_search, gender, gender)).fetchall()

    summaries: list[dict[str, Any]] = []
    for row in rows:
        summary = dict(row)
        summary["courses"] = sorted(filter(None, (summary.get("courses") or "").split(",")))
        summary["status"] = compute_status(result_count=summary["result_count"], last_error=summary["last_error"])
        if summary["status"] != "ready":
            continue
        summary["age_group"] = age_group_for_age(summary.get("swimmer_age"))
        if age_group and summary["age_group"] != age_group:
            continue
        summaries.append(summary)
    return summaries


def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
) -> dict[str, Any] | None:
    swimmer_row = connection.execute(
        """
        SELECT
            s.swimmer_id,
            s.name,
            s.gender,
            s.swimmer_age,
            s.last_synced_at,
            s.last_error,
            COUNT(r.rowid) AS result_count,
            COUNT(DISTINCT r.event_id) AS event_count,
            COUNT(DISTINCT r.meet_id) AS meet_count
        FROM swimmers s
        LEFT JOIN results r ON r.swimmer_id = s.swimmer_id
        WHERE s.swimmer_id = ?
        GROUP BY s.swimmer_id, s.name, s.gender, s.swimmer_age, s.last_synced_at, s.last_error
        """,
        (swimmer_id,),
    ).fetchone()
    if swimmer_row is None:
        return None

    result_query = """
        SELECT
            r.meet_id,
            r.season_id,
            r.swimmer_age,
            s.swimmer_age AS current_swimmer_age,
            r.event_age,
            r.event_id,
            r.event_name,
            r.event_course,
            r.event_distance,
            r.event_stroke,
            r.num_legs,
            r.round_name,
            r.time_text,
            r.time_seconds,
            r.place_text,
            r.improvement_text,
            r.flags,
            r.result_url,
            r.source_url,
            m.meet_name,
            m.meet_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.swimmer_id = ?
          AND (? = '' OR r.event_name LIKE ?)
          AND (? = '' OR COALESCE(r.event_course, '') = ?)
          AND (? = '' OR CAST(r.season_id AS TEXT) = ?)
          AND (? = 0 OR INSTR(',' || COALESCE(r.flags, '') || ',', ',PB,') > 0)
        ORDER BY
            CASE
                WHEN m.meet_date IS NULL THEN 1
                ELSE 0
            END,
            m.meet_date DESC,
            r.event_name ASC,
            r.time_seconds ASC
    """
    like_event = f"%{event_search.strip()}%"
    results = [
        dict(row)
        for row in connection.execute(
            result_query,
            (swimmer_id, event_search.strip(), like_event, course, course, season_id, season_id, 1 if pb_only else 0),
        ).fetchall()
    ]

    available_courses = [
        row["event_course"]
        for row in connection.execute(
            "SELECT DISTINCT event_course FROM results WHERE swimmer_id = ? AND event_course IS NOT NULL ORDER BY event_course",
            (swimmer_id,),
        ).fetchall()
    ]
    available_seasons = [
        row["season_id"]
        for row in connection.execute(
            "SELECT DISTINCT season_id FROM results WHERE swimmer_id = ? AND season_id IS NOT NULL ORDER BY season_id DESC",
            (swimmer_id,),
        ).fetchall()
    ]

    swimmer = dict(swimmer_row)
    swimmer["status"] = compute_status(result_count=swimmer["result_count"], last_error=swimmer["last_error"])
    swimmer["age_group"] = age_group_for_age(swimmer.get("swimmer_age"))
    if swimmer["status"] != "ready":
        return None
    for result in results:
        result.update(classify_standard(result, swimmer["gender"]))
        result.update(classify_illinois_qualifiers(result, swimmer["gender"]))
    return {
        "swimmer": swimmer,
        "results": results,
        "available_courses": available_courses,
        "available_seasons": available_seasons,
        "available_age_groups": AGE_GROUPS,
    }


def create_app(
    db_path: Path = DEFAULT_DB_PATH,
    hy3_db_path: Path = DEFAULT_HY3_DB_PATH,
    standards_db_path: Path = DEFAULT_STANDARDS_DB_PATH,
) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = os.getenv("SWIMRESULTS_SECRET_KEY", "swimresults-local-dev-secret")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = False
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
    app.config["DB_PATH"] = str(db_path)
    app.config["RESULTS_DB_PATH"] = str(db_path)
    app.config["HY3_DB_PATH"] = str(hy3_db_path)
    app.config["STANDARDS_DB_PATH"] = str(standards_db_path)
    set_active_standards_db_path(Path(app.config["STANDARDS_DB_PATH"]))
    ensure_standards_db(Path(app.config["STANDARDS_DB_PATH"]))
    migrate_hy3_tables(results_db_path=Path(app.config["RESULTS_DB_PATH"]), hy3_db_path=Path(app.config["HY3_DB_PATH"]))

    public_endpoints = {"login", "logout", "share_access", "static"}
    coach_only_endpoints = {"test_upload", "hy3_import", "share_links", "share_link_revoke"}
    parent_results_endpoints = {"index", "swimmers", "swimmer_detail", "national_standards"}
    parent_spreadsheet_endpoints = {"spreadsheet", "spreadsheet_options", "spreadsheet_data", "national_standards"}

    def unauthorized_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Authentication required"}), 401
        next_target = request.full_path if request.query_string else request.path
        return redirect(url_for("login", next=next_target))

    def forbidden_response() -> Response | tuple[Response, int]:
        if request.path.startswith("/api/"):
            return jsonify({"error": "Forbidden"}), 403
        return Response("Forbidden", status=403)

    def is_coach_session() -> bool:
        return session.get("auth_role") == "coach" and session.get("coach_email") == COACH_LOGIN_EMAIL

    def parent_scope_allows_endpoint(permissions: dict[str, Any], endpoint: str) -> bool:
        scope = permissions["scope"]
        if scope == PARENT_SHARE_SCOPE_RESULTS_PAGE:
            return endpoint in parent_results_endpoints
        if scope in {PARENT_SHARE_SCOPE_SPREADSHEET, PARENT_SHARE_SCOPE_SPREADSHEET_GROUP}:
            return endpoint in parent_spreadsheet_endpoints
        return False

    def get_parent_session_permissions() -> dict[str, Any] | None:
        if session.get("auth_role") != "parent":
            return None
        share_link_id = session.get("share_link_id")
        if not isinstance(share_link_id, int):
            return None
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            row = fetch_share_link_by_id(connection, share_link_id)
            if row is None:
                return None
            if not is_share_link_active(row):
                return None
            return build_parent_permissions(row)
        finally:
            connection.close()

    @app.context_processor
    def auth_context() -> dict[str, Any]:
        role = session.get("auth_role")
        return {
            "auth_role": role,
            "is_coach": role == "coach",
            "is_parent": role == "parent",
            "show_nav": role != "parent",
            "coach_email": session.get("coach_email", ""),
        }

    @app.before_request
    def enforce_authentication() -> Response | tuple[Response, int] | None:
        endpoint = request.endpoint or ""
        if endpoint in public_endpoints:
            return None
        if is_coach_session():
            return None
        parent_permissions = get_parent_session_permissions()
        if parent_permissions is not None:
            g.parent_permissions = parent_permissions
            if endpoint in coach_only_endpoints or request.method != "GET":
                return forbidden_response()
            if not parent_scope_allows_endpoint(parent_permissions, endpoint):
                return forbidden_response()
            return None
        session.clear()
        return unauthorized_response()

    @app.route("/login", methods=["GET", "POST"])
    def login() -> str | Response:
        if is_coach_session():
            return redirect(url_for("index"))

        error = ""
        next_target = request.args.get("next", "")
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            next_target = request.form.get("next", "")
            if verify_coach_credentials(email, password):
                session.clear()
                session.permanent = True
                session["auth_role"] = "coach"
                session["coach_email"] = email
                if is_safe_next_path(next_target):
                    return redirect(next_target)
                return redirect(url_for("index"))
            error = "Invalid coach credentials."

        return render_template("login.html", error=error, next_target=next_target, default_email=COACH_LOGIN_EMAIL)

    @app.route("/logout", methods=["GET", "POST"])
    def logout() -> Response:
        session.clear()
        return redirect(url_for("login"))

    @app.get("/share/access/<token>")
    def share_access(token: str) -> str | Response:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            row = fetch_share_link_by_token_hash(connection, hash_share_token(token))
            if row is None or not can_activate_share_link(row):
                return Response("This share link is invalid or expired.", status=403)
            now = datetime.now(UTC).isoformat()
            connection.execute(
                "UPDATE share_links SET use_count = use_count + 1, last_used_at = ? WHERE share_link_id = ?",
                (now, row["share_link_id"]),
            )
            connection.commit()
            session.clear()
            session.permanent = True
            session["auth_role"] = "parent"
            session["share_link_id"] = row["share_link_id"]
            permissions = build_parent_permissions(row)
            session["parent_share_scope"] = permissions["scope"]
            session["parent_allowed_season_id"] = permissions["allowed_season_id"]
            session["parent_allowed_gender"] = permissions["allowed_gender"]
            session["parent_allowed_age_group"] = permissions["allowed_age_group"]
            return redirect(share_link_landing_path(row))
        finally:
            connection.close()

    @app.route("/share-links", methods=["GET", "POST"])
    def share_links() -> str | Response:
        if not is_coach_session():
            return forbidden_response()

        created_link_url = ""
        error = ""
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            season_rows = available_seasons(connection)
            available_season_ids = {int(row["id"]) for row in season_rows}
            if request.method == "POST":
                label = request.form.get("label", "").strip() or SHARE_LINK_DEFAULT_LABEL
                expires_hours_text = request.form.get("expires_hours", "").strip() or str(SHARE_LINK_DEFAULT_HOURS)
                max_uses_text = request.form.get("max_uses", "").strip()
                share_scope = normalize_parent_share_scope(request.form.get("share_scope", ""))
                allowed_season_text = request.form.get("allowed_season_id", "").strip()
                allowed_gender = request.form.get("allowed_gender", "").strip()
                allowed_age_group = request.form.get("allowed_age_group", "").strip()
                try:
                    expires_hours = int(expires_hours_text)
                    if expires_hours <= 0:
                        raise ValueError("hours")
                except ValueError:
                    error = "Expiration hours must be a positive integer."
                    expires_hours = SHARE_LINK_DEFAULT_HOURS

                max_uses: int | None = None
                if not error and max_uses_text:
                    try:
                        parsed_max_uses = int(max_uses_text)
                        if parsed_max_uses <= 0:
                            raise ValueError("uses")
                        max_uses = parsed_max_uses
                    except ValueError:
                        error = "Max uses must be a positive integer when provided."

                allowed_season_id: int | None = None
                if not error and share_scope == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                    try:
                        allowed_season_id = int(allowed_season_text)
                    except ValueError:
                        error = "Season is required for spreadsheet group sharing."
                    if not error and allowed_season_id not in available_season_ids:
                        error = "Selected season is not valid."
                    if not error and allowed_gender not in {"M", "F"}:
                        error = "Gender is required for spreadsheet group sharing."
                    if not error and allowed_age_group not in AGE_GROUPS:
                        error = "Age group is required for spreadsheet group sharing."

                if share_scope != PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                    allowed_season_id = None
                    allowed_gender = ""
                    allowed_age_group = ""

                if not error:
                    token = secrets.token_urlsafe(32)
                    now = datetime.now(UTC)
                    connection.execute(
                        """
                        INSERT INTO share_links (
                            token_hash,
                            label,
                            created_by,
                            created_at,
                            expires_at,
                            max_uses,
                            share_scope,
                            allowed_season_id,
                            allowed_gender,
                            allowed_age_group
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            hash_share_token(token),
                            label,
                            session.get("coach_email", COACH_LOGIN_EMAIL),
                            now.isoformat(),
                            (now + timedelta(hours=expires_hours)).isoformat(),
                            max_uses,
                            share_scope,
                            allowed_season_id,
                            allowed_gender,
                            allowed_age_group,
                        ),
                    )
                    connection.commit()
                    created_link_url = url_for("share_access", token=token, _external=True)

            rows = [
                dict(row)
                for row in connection.execute(
                    """
                    SELECT
                        share_link_id,
                        label,
                        created_by,
                        created_at,
                        expires_at,
                        last_used_at,
                        use_count,
                        max_uses,
                        share_scope,
                        allowed_season_id,
                        allowed_gender,
                        allowed_age_group,
                        revoked_at
                    FROM share_links
                    ORDER BY created_at DESC
                    """
                ).fetchall()
            ]
            for row in rows:
                row["is_active"] = bool(not row["revoked_at"] and not is_expired(row["expires_at"]))
                row["scope_label"] = parent_share_scope_label(row.get("share_scope"))
            return render_template(
                "share_links.html",
                links=rows,
                created_link_url=created_link_url,
                error=error,
                seasons=season_rows,
                age_groups=AGE_GROUPS,
            )
        finally:
            connection.close()

    @app.post("/share-links/<int:share_link_id>/revoke")
    def share_link_revoke(share_link_id: int) -> Response:
        if not is_coach_session():
            return forbidden_response()
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            connection.execute(
                "UPDATE share_links SET revoked_at = ? WHERE share_link_id = ?",
                (datetime.now(UTC).isoformat(), share_link_id),
            )
            connection.commit()
        finally:
            connection.close()
        return redirect(url_for("share_links"))

    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        return render_template("spreadsheet.html")

    @app.get("/test/")
    def test_sandbox() -> str:
        connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
        try:
            imports = [dict(row) for row in fetch_import_rows(connection)]
            source_file = request.args.get("source_file", "")
            members = [dict(row) for row in fetch_member_summaries(connection, search=request.args.get("search", ""), source_file=source_file)]
            for member in members:
                member["display_name"] = hy3_display_name(member)
            selected_member_key = request.args.get("member_key", "") or (members[0]["member_key"] if members else "")
            selected_member = next((member for member in members if member["member_key"] == selected_member_key), None)
            selected_records = [dict(row) for row in fetch_member_records(connection, selected_member_key)] if selected_member_key else []
            counts = hy3_summary_counts(connection)
            return render_template(
                "test.html",
                counts=counts,
                imports=imports,
                members=members,
                selected_member=selected_member,
                selected_records=selected_records,
                search=request.args.get("search", ""),
                source_file=source_file,
                selected_member_key=selected_member_key,
                upload_message=request.args.get("upload_message", ""),
            )
        finally:
            connection.close()

    @app.route("/test/upload/", methods=["GET", "POST"])
    def test_upload() -> str:
        errors: list[str] = []
        imports: list[dict[str, Any]] = []
        saved_paths: list[str] = []
        if request.method == "POST":
            uploaded_files = [item for item in request.files.getlist("hy3_files") if item is not None]
            try:
                paths = save_uploaded_hy3_files(HY3_UPLOAD_DIR, uploaded_files)
                connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
                roster_connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
                try:
                    imports = import_hy3_paths(connection, paths, roster_connection=roster_connection)
                finally:
                    roster_connection.close()
                    connection.close()
                saved_paths = [str(path) for path in paths]
                if imports:
                    imported_total = sum(int(item["imported_count"]) for item in imports)
                    excluded_total = sum(int(item["excluded_count"]) for item in imports)
                    return redirect(
                        url_for(
                            "test_sandbox",
                            upload_message=f"Imported {imported_total} FMC HY3 roster rows and filtered out {excluded_total} non-FMC rows.",
                            source_file=str(imports[-1]["source_file"]),
                        )
                    )
            except (OSError, ValueError) as error:
                errors.append(str(error))

        return render_template("test_upload.html", errors=errors, imports=imports, saved_paths=saved_paths)

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_summaries(
                connection,
                search=request.args.get("search", ""),
                gender=request.args.get("gender", ""),
                age_group=request.args.get("age_group", ""),
            )
            return jsonify({"swimmers": payload})
        finally:
            connection.close()

    @app.get("/api/national-standards")
    def national_standards() -> Any:
        return jsonify({"standards": national_standards_payload()})

    @app.get("/api/spreadsheet/options")
    def spreadsheet_options() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            parent_permissions = getattr(g, "parent_permissions", None)
            if parent_permissions and parent_permissions["scope"] == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                return jsonify(
                    {
                        "seasons": [
                            {
                                "id": parent_permissions["allowed_season_id"],
                                "label": season_label(parent_permissions["allowed_season_id"]),
                            }
                        ],
                        "genders": [
                            {
                                "value": parent_permissions["allowed_gender"],
                                "label": "Male" if parent_permissions["allowed_gender"] == "M" else "Female",
                            }
                        ],
                        "age_groups": [parent_permissions["allowed_age_group"]],
                    }
                )
            return jsonify(
                {
                    "seasons": available_seasons(connection),
                    "genders": [{"value": "M", "label": "Male"}, {"value": "F", "label": "Female"}],
                    "age_groups": AGE_GROUPS,
                }
            )
        finally:
            connection.close()

    @app.get("/api/spreadsheet")
    def spreadsheet_data() -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            parent_permissions = getattr(g, "parent_permissions", None)
            season_id = request.args.get("season_id", "")
            gender = request.args.get("gender", "")
            age_group = request.args.get("age_group", "")
            if parent_permissions and parent_permissions["scope"] == PARENT_SHARE_SCOPE_SPREADSHEET_GROUP:
                season_id = str(parent_permissions["allowed_season_id"])
                gender = parent_permissions["allowed_gender"]
                age_group = parent_permissions["allowed_age_group"]
            payload = build_spreadsheet_payload(
                connection,
                season_id=season_id,
                gender=gender,
                age_group=age_group,
            )
            return jsonify(payload)
        finally:
            connection.close()

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_detail(
                connection,
                swimmer_id,
                event_search=request.args.get("event_search", ""),
                course=request.args.get("course", ""),
                season_id=request.args.get("season_id", ""),
                pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
            )
            if payload is None:
                return jsonify({"error": "Swimmer not found"}), 404
            return jsonify(payload)
        finally:
            connection.close()

    @app.post("/api/hy3/import")
    def hy3_import() -> Any:
        payload = request.get_json(silent=True) or {}
        raw_paths = payload.get("paths")
        csv_path_raw = payload.get("csv_path")
        if not isinstance(raw_paths, list) or not raw_paths or any(not isinstance(item, str) or not item.strip() for item in raw_paths):
            return jsonify({"error": "Provide a JSON body with a non-empty 'paths' list."}), 400
        if csv_path_raw is not None and (not isinstance(csv_path_raw, str) or not csv_path_raw.strip()):
            return jsonify({"error": "If provided, 'csv_path' must be a non-empty string."}), 400

        connection = connect_hy3_db(Path(app.config["HY3_DB_PATH"]))
        roster_connection = connect_results_db(Path(app.config["RESULTS_DB_PATH"]))
        try:
            imports = import_hy3_paths(connection, [Path(item) for item in raw_paths], roster_connection=roster_connection)
            csv_exported = None
            if csv_path_raw:
                csv_path = Path(csv_path_raw)
                csv_exported = {
                    "path": str(csv_path),
                    "row_count": export_hy3_csv(
                        connection,
                        csv_path,
                        source_files=[str(item["source_file"]) for item in imports],
                    ),
                }
            return jsonify({"imports": imports, "csv_exported": csv_exported})
        except FileNotFoundError as error:
            return jsonify({"error": f"Input file not found: {error.filename}"}), 404
        except OSError as error:
            return jsonify({"error": str(error)}), 400
        finally:
            roster_connection.close()
            connection.close()

    return app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve a local FMC results web app.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--hy3-db", default=str(DEFAULT_HY3_DB_PATH))
    parser.add_argument("--standards-db", default=str(DEFAULT_STANDARDS_DB_PATH))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=80)
    parser.add_argument("--debug", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    app = create_app(Path(args.db), Path(args.hy3_db), Path(args.standards_db))
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
