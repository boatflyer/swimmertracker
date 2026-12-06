from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from swimresults.shared.standard_tables import AchievementAppearance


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
        _catalog.cache_clear()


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


def load_national_standards(*, gender=None, event=None, course=None, read_only=False):
    from flask import has_request_context, g
    from swimresults.results.standards.cache import active_collection, copy_national, request_snapshot

    key = (gender, event, course)
    scoped = key != (None, None, None)
    in_request = has_request_context()
    if in_request or active_collection() is not None:
        snapshot = request_snapshot()
        lookup = snapshot.dimensions.get(key, {}) if scoped else snapshot.national
        if read_only:
            return lookup
        if not in_request:
            return copy_national(lookup)
        if scoped:
            if "national_standard_row_groups" not in g:
                g.national_standard_row_groups = {}
            if key not in g.national_standard_row_groups:
                g.national_standard_row_groups[key] = copy_national(lookup)
            return g.national_standard_row_groups[key]
        if "national_standard_lookup" not in g:
            g.national_standard_lookup = copy_national(lookup)
        return g.national_standard_lookup
    lookup = _national(_active_path())
    if scoped:
        return {dimensions: rows for dimensions, rows in lookup.items() if dimensions[1:] == key}
    return lookup


def load_illinois_standards():
    from flask import has_request_context
    from swimresults.results.standards.cache import active_collection, request_snapshot

    if has_request_context() or active_collection() is not None:
        return request_snapshot().illinois
    return _illinois(_active_path())


def load_catalog_events():
    from flask import has_request_context
    from swimresults.results.standards.cache import active_collection, request_collection

    if has_request_context() or active_collection() is not None:
        return request_collection().catalog_events
    return _catalog(_active_path())


def catalog_event_keys(rows):
    return frozenset(
        (row["age_group"], row["gender"], row["event"], row["course"])
        for row in rows if row["family"] == "national"
    )


@lru_cache(maxsize=8)
def _catalog(path):
    from swimresults.results.standards.repository import read_rows

    return catalog_event_keys(read_rows(path, "national"))


@lru_cache(maxsize=8)
def _national(path):
    from swimresults.results.standards.repository import read_rows

    return _national_rows(read_rows(path, "national"))


def _national_rows(rows):
    standards = {}
    appearances = {}
    for row in sorted(rows, key=lambda row: (float(row["seconds"]), row["standard"])):
        key = (row["age_group"], row["gender"], row["event"], row["course"])
        standards.setdefault(key, []).append(
            {
                "label": row["standard"],
                "time": row["time"],
                "seconds": float(row["seconds"]),
                "appearance": _row_appearance(row, row["standard"], appearances),
                **({"custom": True} if row.get("custom") else {}),
            }
        )
    return standards


def _row_appearance(row, label, defaults):
    if row.get("appearance") is not None:
        return AchievementAppearance.from_value(dict(row["appearance"]), label).as_dict()
    if label not in defaults:
        defaults[label] = AchievementAppearance.for_label(label).as_dict()
    return defaults[label].copy()


@lru_cache(maxsize=8)
def _illinois(path):
    from swimresults.results.standards.cache import immutable_row
    from swimresults.results.standards.repository import read_rows

    return MappingProxyType({
        key: immutable_row(row) for key, row in _illinois_rows(read_rows(path, "illinois")).items()
    })


def _illinois_rows(rows):
    standards = {}
    appearances = {}
    for row in rows:
        level = row["meet_level"]
        key = (row["age_group"], row["gender"], row["event"], row["course"], level)
        label = (
            row.get("standard")
            if row.get("custom")
            else ILLINOIS_MEET_LABELS.get(level, str(level).replace("_", " ").title())
        )
        standards[key] = {
            "label": label,
            **({"custom": True} if row.get("custom") else {}),
            "appearance": _row_appearance(row, ILLINOIS_MEET_LABELS.get(level, label), appearances),
            "meet_level": level,
            "time": row["time"],
            "seconds": float(row["seconds"]),
        }
    return standards
