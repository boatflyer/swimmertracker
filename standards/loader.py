from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from intake.standards import connect_standards_db, import_legacy_csv_to_sqlite, init_standards_db


DEFAULT_STANDARDS_DB_PATH = Path("standards/standards.sqlite")
LEGACY_NATIONAL_STANDARDS_PATH = Path("national_standards.csv")
LEGACY_ILLINOIS_STANDARDS_PATH = Path("illinois_standards.csv")

_ACTIVE_STANDARDS_DB_PATH = DEFAULT_STANDARDS_DB_PATH

ILLINOIS_MEET_LABELS = {
    "regional": "Regionals",
    "age_group_champs": "Age Groups",
    "winter_senior_regional": "Winter Regionals",
    "winter_senior_champs": "Winter Championships",
    "summer_senior_regional": "Summer Regionals",
    "summer_senior_champs": "Summer Championships",
}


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
                "label": ILLINOIS_MEET_LABELS.get(row["meet_level"], str(row["meet_level"]).replace("_", " ").title()),
                "meet_level": row["meet_level"],
                "time": row["time"],
                "seconds": float(row["seconds"]),
            }
    finally:
        connection.close()
    return standards
