import sqlite3
from contextlib import contextmanager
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


def reference_rows(connection, source=None):
    condition = " WHERE source=?" if source is not None else ""
    args = (source,) if source is not None else ()
    cursor = connection.execute(
        "SELECT * FROM main.time_standards"
        + condition
        + " ORDER BY family,source,age_group,gender,event,course,seconds",
        args,
    )
    columns = tuple(column[0] for column in cursor.description)
    return [dict(zip(columns, row)) for row in cursor]


def reference_sets(connection):
    return [
        dict(row)
        for row in connection.execute(
            "SELECT family,source,source_season,source_url,MIN(meet_level) AS meet_level FROM main.time_standards GROUP BY source,source_season,source_url ORDER BY family,source"
        )
    ]


def standard_sets(connection):
    return [
        dict(row)
        for row in connection.execute(
            "SELECT * FROM standard_sets ORDER BY name,standard_set_id"
        )
    ]


def standard_tables(connection, standard_set_id=None):
    sql = "SELECT * FROM standard_tables"
    args = ()
    if standard_set_id is not None:
        sql += " WHERE standard_set_id=?"
        args = (standard_set_id,)
    return [
        dict(row)
        for row in connection.execute(sql + " ORDER BY age_group,gender,course", args)
    ]


def insert_set(connection, item):
    connection.execute(
        "INSERT INTO standard_sets(standard_set_id,name,reference_source,replaces_standard_set_id,enabled,removed,revision) VALUES(?,?,?,?,?,?,?)",
        tuple(
            item[key]
            for key in (
                "standard_set_id",
                "name",
                "reference_source",
                "replaces_standard_set_id",
                "enabled",
                "removed",
                "revision",
            )
        ),
    )


def update_set(connection, item):
    connection.execute(
        "UPDATE standard_sets SET name=?,enabled=?,removed=?,revision=? WHERE standard_set_id=?",
        tuple(
            item[key]
            for key in ("name", "enabled", "removed", "revision", "standard_set_id")
        ),
    )


def replace_tables(connection, standard_set_id, tables):
    import json

    connection.execute(
        "DELETE FROM standard_tables WHERE standard_set_id=?", (standard_set_id,)
    )
    connection.executemany(
        "INSERT INTO standard_tables(standard_set_id,age_group,gender,course,rows_json) VALUES(?,?,?,?,?)",
        [
            (
                standard_set_id,
                tab["age_group"],
                tab["gender"],
                tab["course"],
                json.dumps(tab["rows"]),
            )
            for tab in tables
        ],
    )


def delete_set(connection, standard_set_id):
    connection.execute(
        "DELETE FROM standard_sets WHERE standard_set_id=?", (standard_set_id,)
    )


@contextmanager
def standards_read(connection):
    if connection.in_transaction:
        yield False
        return
    connection.execute("SAVEPOINT standards_snapshot")
    try:
        yield True
    except BaseException:
        connection.execute("ROLLBACK TO standards_snapshot")
        raise
    finally:
        connection.execute("RELEASE standards_snapshot")


def standards_identity(connection):
    row = connection.execute(
        "SELECT database_uuid,epoch,club_id FROM main.standards_state CROSS JOIN temp.current_club WHERE singleton=1"
    ).fetchone()
    path = next(row[2] for row in connection.execute("PRAGMA database_list") if row[1] == "main")
    return (*row, path)
