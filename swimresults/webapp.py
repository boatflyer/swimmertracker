from __future__ import annotations

import argparse
import csv
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any

from flask import Flask, jsonify, render_template, request

try:
    from .fmc import init_db
except ImportError:  # pragma: no cover - script fallback.
    from fmc import init_db


DEFAULT_DB_PATH = Path("results/fmc_swimcloud.sqlite")
NATIONAL_STANDARDS_PATH = Path("national_standards.csv")
ILLINOIS_STANDARDS_PATH = Path("illinois_standards.csv")
AGE_GROUPS = ["10 & under", "11-12", "13-14", "15-16", "17-18"]
STANDARD_LABEL_ORDER = ["B", "BB", "A", "AA", "AAA", "AAAA"]
SPREADSHEET_COURSE_CODE = "Y"
SPREADSHEET_COURSE = "SCY"


def connect_db(db_path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    init_db(connection)
    return connection


def compute_status(*, result_count: int, last_error: str | None) -> str:
    if last_error:
        return "error"
    if result_count > 0:
        return "ready"
    return "empty"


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


@lru_cache(maxsize=1)
def load_national_standards() -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
    standards: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
    with NATIONAL_STANDARDS_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = (row["age_group"], row["gender"], row["event"], row["course"])
            standards.setdefault(key, []).append(
                {
                    "label": row["standard"],
                    "time": row["time"],
                    "seconds": float(row["seconds"]),
                }
            )
    for key, values in standards.items():
        standards[key] = sorted(values, key=lambda item: item["seconds"])
    return standards


@lru_cache(maxsize=1)
def load_illinois_standards() -> dict[tuple[str, str, str, str, str], dict[str, Any]]:
    standards: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    with ILLINOIS_STANDARDS_PATH.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            event = normalize_illinois_event_name(row["event"])
            if event is None:
                continue
            key = (
                row["age_group"],
                row["gender"],
                event,
                row["course"],
                row["meet_level"],
            )
            standards[key] = {
                "label": "Age Groups" if row["meet_level"] == "age_group_champs" else "Regionals",
                "meet_level": row["meet_level"],
                "time": row["time"],
                "seconds": float(row["seconds"]),
            }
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
    return {"standard_label": label, "standard_class": standard_class, "age_group": age_group}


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

    athletes: dict[int, dict[str, Any]] = {}
    season_meets: dict[int, dict[str, Any]] = {}
    column_set = set(columns)
    for row in rows:
        current_age_group = age_group_for_age(row.get("current_swimmer_age"))
        if row.get("last_error") or current_age_group != age_group:
            continue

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


def create_app(db_path: Path = DEFAULT_DB_PATH) -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["DB_PATH"] = str(db_path)

    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/spreadsheet")
    def spreadsheet() -> str:
        return render_template("spreadsheet.html")

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        connection = connect_db(Path(app.config["DB_PATH"]))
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
        connection = connect_db(Path(app.config["DB_PATH"]))
        try:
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
        connection = connect_db(Path(app.config["DB_PATH"]))
        try:
            payload = build_spreadsheet_payload(
                connection,
                season_id=request.args.get("season_id", ""),
                gender=request.args.get("gender", ""),
                age_group=request.args.get("age_group", ""),
            )
            return jsonify(payload)
        finally:
            connection.close()

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        connection = connect_db(Path(app.config["DB_PATH"]))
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

    return app


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Serve a local FMC results web app.")
    parser.add_argument("--db", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7614)
    parser.add_argument("--debug", action="store_true")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    app = create_app(Path(args.db))
    app.run(host=args.host, port=args.port, debug=args.debug)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
