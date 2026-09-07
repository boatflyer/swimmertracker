from __future__ import annotations

from functools import lru_cache
from pathlib import Path


_ACTIVE_STANDARDS_DB_PATH = Path("results/swimresults.sqlite")

ILLINOIS_MEET_LABELS = {
    "regional": "Regionals",
    "age_group_champs": "Age Groups",
    "winter_senior_regional": "Regionals",
    "winter_senior_champs": "Championships",
    "summer_senior_regional": "Regionals",
    "summer_senior_champs": "Championships",
}


def set_active_standards_db_path(db_path: Path) -> None:
    global _ACTIVE_STANDARDS_DB_PATH
    resolved = Path(db_path)
    if resolved != _ACTIVE_STANDARDS_DB_PATH:
        _ACTIVE_STANDARDS_DB_PATH = resolved
        _national.cache_clear()
        _illinois.cache_clear()


def ensure_standards_db(db_path: Path) -> None:
    import sqlite3

    if not db_path.exists():
        raise FileNotFoundError(f"Standards database not found at '{db_path}'.")
    connection = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(time_standards)")
        }
        if not {
            "family",
            "source_season",
            "age_group",
            "gender",
            "event",
            "course",
            "seconds",
        }.issubset(columns):
            raise RuntimeError(
                "Standards schema is incomplete; run swimresults-migrate offline."
            )
    finally:
        connection.close()


def _active_path():
    from flask import has_app_context, current_app

    return str(
        Path(
            current_app.config["RESULTS_DB_PATH"]
            if has_app_context()
            else _ACTIVE_STANDARDS_DB_PATH
        ).resolve()
    )


def load_national_standards():
    return _national(_active_path())


def load_illinois_standards():
    return _illinois(_active_path())


@lru_cache(maxsize=8)
def _national(path):
    from swimresults.results.standards.repository import read_rows

    standards = {}
    for row in read_rows(path, "national"):
        key = (row["age_group"], row["gender"], row["event"], row["course"])
        standards.setdefault(key, []).append(
            {
                "label": row["standard"],
                "time": row["time"],
                "seconds": float(row["seconds"]),
            }
        )
    return standards


@lru_cache(maxsize=8)
def _illinois(path):
    from swimresults.results.standards.repository import read_rows

    standards = {}
    for row in read_rows(path, "illinois"):
        level = row["meet_level"]
        key = (row["age_group"], row["gender"], row["event"], row["course"], level)
        standards[key] = {
            "label": ILLINOIS_MEET_LABELS.get(
                level, str(level).replace("_", " ").title()
            ),
            "meet_level": level,
            "time": row["time"],
            "seconds": float(row["seconds"]),
        }
    return standards
