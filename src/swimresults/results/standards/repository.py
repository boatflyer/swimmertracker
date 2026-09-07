import sqlite3
from pathlib import Path


COLUMNS = (
    "family",
    "source",
    "source_url",
    "source_season",
    "age_group",
    "gender",
    "event",
    "course",
    "standard",
    "meet_level",
    "section",
    "time",
    "seconds",
)
SCHEMA = """CREATE TABLE IF NOT EXISTS time_standards (
    standard_id INTEGER PRIMARY KEY, family TEXT NOT NULL CHECK(family IN ('national','illinois')),
    source TEXT NOT NULL, source_url TEXT NOT NULL, source_season TEXT NOT NULL DEFAULT '',
    age_group TEXT NOT NULL, gender TEXT NOT NULL, event TEXT NOT NULL, course TEXT NOT NULL,
    standard TEXT, meet_level TEXT, section TEXT, time TEXT NOT NULL, seconds REAL NOT NULL CHECK(seconds>0))"""


def create_schema(connection):
    connection.execute(SCHEMA)
    connection.execute(
        "CREATE INDEX IF NOT EXISTS standards_lookup ON time_standards(family,age_group,gender,event,course,seconds)"
    )


def insert_rows(connection, rows):
    connection.executemany(
        "INSERT INTO time_standards ("
        + ",".join(COLUMNS)
        + ") VALUES ("
        + ",".join("?" for _ in COLUMNS)
        + ")",
        [tuple(row.get(c) for c in COLUMNS) for row in rows],
    )


def copy_reference(connection, path):
    source = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    source.row_factory = sqlite3.Row
    try:
        if source.execute(
            "SELECT 1 FROM sqlite_master WHERE name='time_standards'"
        ).fetchone():
            rows = [dict(row) for row in source.execute("SELECT * FROM time_standards")]
        else:
            rows = [
                dict(row, family="national")
                for row in source.execute("SELECT * FROM national_standards")
            ]
            rows += [
                dict(
                    row,
                    family="illinois",
                    event=row["event_normalized"] or row["event"],
                )
                for row in source.execute("SELECT * FROM illinois_standards")
            ]
        if not rows:
            raise ValueError("The standards reference is empty.")
        connection.execute("DELETE FROM time_standards")
        insert_rows(connection, rows)
        return len(rows)
    finally:
        source.close()


def read_rows(path, family):
    from flask import has_request_context

    if has_request_context():
        from swimresults.platform.request_db import get_results_db

        return [
            dict(row)
            for row in get_results_db().execute(
                "SELECT * FROM main.time_standards WHERE family=? ORDER BY age_group,gender,event,course,seconds",
                (family,),
            )
        ]
    connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM time_standards WHERE family=? ORDER BY age_group,gender,event,course,seconds",
                (family,),
            )
        ]
    finally:
        connection.close()
