import sqlite3
from contextlib import contextmanager
from pathlib import Path

from swimresults.platform.table_specs import TIME_STANDARDS
from swimresults.shared.standard_applicability import StandardApplicability


COLUMNS = tuple(column for column in TIME_STANDARDS.columns if column != "standard_id")


def create_schema(connection, *, include_applicability=True):
    sql = TIME_STANDARDS.create_sql.format(table="time_standards")
    if not include_applicability:
        sql = "\n".join(line for line in sql.splitlines() if "applies_" not in line).rstrip().removesuffix(",") + ")"
    connection.execute(sql)
    connection.execute(
        "CREATE INDEX IF NOT EXISTS standards_lookup ON time_standards(family,age_group,gender,event,course,seconds)"
    )


def insert_rows(connection, rows):
    rows = list(rows)
    for row in rows:
        StandardApplicability.from_value(row)
    available = {row[1] for row in connection.execute("PRAGMA table_info(time_standards)")}
    columns = tuple(column for column in COLUMNS if column in available)
    connection.executemany(
        "INSERT INTO time_standards ("
        + ",".join(columns)
        + ") VALUES ("
        + ",".join("?" for _ in columns)
        + ")",
        [tuple(row.get(c) for c in columns) for row in rows],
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
            "SELECT family,source,source_season,source_url,applies_from_season,applies_through_season,MIN(meet_level) AS meet_level FROM main.time_standards GROUP BY source,source_season,source_url,applies_from_season,applies_through_season ORDER BY family,source"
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
        "INSERT INTO standard_sets(standard_set_id,name,reference_source,replaces_standard_set_id,enabled,removed,revision,applies_from_season,applies_through_season) VALUES(?,?,?,?,?,?,?,?,?)",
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
                "applies_from_season",
                "applies_through_season",
            )
        ),
    )


def update_set(connection, item):
    connection.execute(
        "UPDATE standard_sets SET name=?,enabled=?,removed=?,revision=?,applies_from_season=?,applies_through_season=? WHERE standard_set_id=?",
        tuple(
            item[key]
            for key in ("name", "enabled", "removed", "revision", "applies_from_season", "applies_through_season", "standard_set_id")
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


def record_revision(connection, item, action, actor):
    import json
    from datetime import UTC, datetime

    snapshot = {key: item[key] for key in (
        "standard_set_id", "name", "reference_source", "replaces_standard_set_id", "enabled", "removed",
        "revision", "applies_from_season", "applies_through_season",
    )}
    snapshot["tables"] = item.get("tables", [])
    connection.execute(
        "INSERT INTO standard_revisions(standard_set_id,revision,action,actor,created_at,snapshot_json) VALUES(?,?,?,?,?,?)",
        (item["standard_set_id"], item["revision"], action, actor,
         datetime.now(UTC).isoformat(), json.dumps(snapshot)),
    )


def revision_history(connection, standard_set_id):
    return [dict(row) for row in connection.execute(
        "SELECT revision,action,actor,created_at,snapshot_json FROM standard_revisions WHERE standard_set_id=? ORDER BY revision DESC",
        (standard_set_id,),
    )]


def revision_summaries(connection, standard_set_id):
    return [dict(row) for row in connection.execute(
        "SELECT revision,action,actor,created_at,"
        "json_extract(snapshot_json,'$.applies_from_season') AS applies_from_season,"
        "json_extract(snapshot_json,'$.applies_through_season') AS applies_through_season "
        "FROM standard_revisions WHERE standard_set_id=? ORDER BY revision DESC",
        (standard_set_id,),
    )]
