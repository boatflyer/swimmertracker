import re
from enum import Enum

from swimresults.platform.shared_schema import SPECS, STORAGE, FACT_COLUMNS, quote
from swimresults.platform.transactions import transaction


class NamespaceAccessMode(Enum):
    READ_ONLY = "read_only"
    READ_WRITE = "read_write"


def normalize_club_slug(club_slug):
    return (
        re.sub(
            r"[^a-z0-9_]+", "_", (club_slug or "").strip().lower().replace("-", "_")
        ).strip("_")
        or "default"
    )


def _drop(connection, name):
    connection.execute(f"DROP VIEW IF EXISTS temp.{quote(name)}")


def _trigger(connection, name, operation, body):
    connection.execute(
        f"CREATE TEMP TRIGGER {quote(name + '_club_' + operation.lower())} INSTEAD OF {operation} ON {quote(name)} BEGIN {body} END"
    )


def _generic_alias(connection, spec, club_id, access_mode):
    from dataclasses import replace

    name, table = spec.base_name, STORAGE[spec.base_name]
    info = {
        r[1]: r for r in connection.execute(f"PRAGMA main.table_info({quote(table)})")
    }
    _drop(connection, name)
    if not info and name == "standard_revisions":
        from swimresults.platform.migrations import get_schema_version
        if get_schema_version(connection) < 42:
            return
    spec = replace(
        spec, columns=tuple(column for column in spec.columns if column in info)
    )
    columns = ", ".join(map(quote, spec.columns))
    select = f"SELECT {columns} FROM main.{quote(table)} WHERE club_id={club_id}"
    if name == "swimmer_meets":
        select += f""" UNION SELECT ca.swimmer_id, mk.meet_id, cm.name, cm.start_date, '', 'transfer://' || g.transfer_id
            FROM main.result_grants g JOIN main.result_facts f USING(result_id)
            JOIN main.club_athletes ca ON ca.athlete_id=f.athlete_id AND ca.club_id=g.club_id
            JOIN main.meet_keys mk ON mk.canonical_meet_id=f.canonical_meet_id AND mk.club_id=g.club_id
            JOIN main.canonical_meets cm USING(canonical_meet_id) WHERE g.club_id={club_id}
            AND NOT EXISTS(SELECT 1 FROM main.meet_participants p WHERE p.club_id=g.club_id AND p.swimmer_id=ca.swimmer_id AND p.meet_id=mk.meet_id)"""
    connection.execute(f"CREATE TEMP VIEW {quote(name)} AS {select}")
    if access_mode is NamespaceAccessMode.READ_WRITE:
        _generic_write_triggers(connection, spec, club_id, info, columns)


def _generic_write_triggers(connection, spec, club_id, info, columns):
    name, table = spec.base_name, STORAGE[spec.base_name]
    expressions = dict(zip(spec.insert_columns or (), spec.insert_expressions or ()))
    values = []
    for col in spec.columns:
        expr = expressions.get(col, f"NEW.{quote(col)}")
        if (
            len(spec.pk_columns) == 1
            and col in spec.pk_columns
            and info[col][2] == "INTEGER"
        ):
            expr = f"COALESCE(NEW.{quote(col)}, (SELECT COALESCE(MAX({quote(col)}),0)+1 FROM {quote(table)} WHERE club_id={club_id}))"
        elif info[col][4] is not None:
            expr = f"COALESCE({expr},{info[col][4]})"
        values.append(expr)
    before = (
        _meet_mapping(
            club_id,
            "NEW.meet_id",
            f"'club:{club_id}:meet:' || NEW.meet_id",
            "NEW.meet_name",
            "NEW.meet_date",
        )
        if name == "swimmer_meets"
        else ""
    )
    _trigger(
        connection,
        name,
        "INSERT",
        before
        + f"INSERT INTO {quote(table)} (club_id,{columns}) VALUES ({club_id},{', '.join(values)});",
    )
    where = f"club_id={club_id} AND " + " AND ".join(
        f"{quote(col)} IS OLD.{quote(col)}" for col in spec.pk_columns
    )
    assignments = ", ".join(f"{quote(col)}=NEW.{quote(col)}" for col in spec.columns)
    _trigger(
        connection,
        name,
        "UPDATE",
        f"UPDATE {quote(table)} SET {assignments} WHERE {where};",
    )
    _trigger(connection, name, "DELETE", f"DELETE FROM {quote(table)} WHERE {where};")


def _meet_mapping(club_id, meet_id, key, name="'Unknown meet'", date="NULL"):
    return f"""INSERT OR IGNORE INTO canonical_meets(identity_key,name,start_date)
        SELECT {key},{name},{date} WHERE {meet_id} IS NOT NULL
        AND NOT EXISTS(SELECT 1 FROM meet_keys WHERE club_id={club_id} AND meet_id={meet_id});
        INSERT OR IGNORE INTO meet_keys(club_id,meet_id,canonical_meet_id)
        SELECT {club_id},{meet_id},canonical_meet_id FROM canonical_meets
        WHERE {meet_id} IS NOT NULL AND identity_key={key};"""


def _results_alias(connection, club_id, access_mode):
    spec = next(s for s in SPECS if s.base_name == "results")
    _drop(connection, "results")
    fact_storage_columns = {
        str(row[1])
        for row in connection.execute("PRAGMA main.table_info(result_facts)")
    }
    if "origin" not in fact_storage_columns:
        _legacy_results_alias(connection, club_id, spec, access_mode)
        return
    columns = ",".join(
        "s." + quote(c)
        if c in {"swimmer_id", "meet_id", "source_url", "result_url"}
        else "f." + quote(c)
        for c in spec.columns
    )
    columns += ",f.origin,s.created_at,s.created_by,s.updated_at,s.updated_by"
    granted = ",".join(
        {
            "swimmer_id": "ca.swimmer_id",
            "meet_id": "mk.meet_id",
            "source_url": "'transfer://' || g.transfer_id",
            "result_url": "'result://' || f.result_id",
        }.get(c, "f." + quote(c))
        for c in spec.columns
    )
    granted += ",f.origin,NULL,NULL,NULL,NULL"
    connection.execute(f"""CREATE TEMP VIEW results AS SELECT {columns} FROM main.result_sources s
        JOIN main.result_facts f USING(result_id) WHERE s.club_id={club_id}
        UNION SELECT {granted} FROM main.result_grants g JOIN main.result_facts f USING(result_id)
        JOIN main.club_athletes ca ON ca.athlete_id=f.athlete_id AND ca.club_id=g.club_id
        JOIN main.meet_keys mk ON mk.canonical_meet_id=f.canonical_meet_id AND mk.club_id=g.club_id
        WHERE g.club_id={club_id} AND f.origin='official'
        AND NOT EXISTS(SELECT 1 FROM main.result_sources s WHERE s.club_id=g.club_id AND s.result_id=g.result_id)""")
    if access_mode is NamespaceAccessMode.READ_WRITE:
        _results_write_triggers(connection, club_id, spec)


def _results_write_triggers(connection, club_id, spec):
    athlete = f"(SELECT athlete_id FROM club_athletes WHERE club_id={club_id} AND swimmer_id=NEW.swimmer_id)"
    meet = f"(SELECT canonical_meet_id FROM meet_keys WHERE club_id={club_id} AND meet_id=NEW.meet_id)"
    fact_values = ",".join("NEW." + quote(c) for c in FACT_COLUMNS)
    origin = "COALESCE(NEW.origin,'official')"
    official_fact_key = f"json_array({athlete},{meet},{fact_values})"
    manual_fact_key = (
        f"json_array('manual',{club_id},{athlete},NEW.season_id,NEW.event_course,"
        "NEW.event_distance,NEW.event_stroke,NEW.time_text,NEW.time_seconds)"
    )
    fact_key = f"CASE WHEN {origin}='manual' THEN {manual_fact_key} ELSE {official_fact_key} END"
    official_source_key = (
        "json_array(" + ",".join("NEW." + quote(c) for c in spec.pk_columns) + ")"
    )
    manual_source_key = (
        "json_array('manual',NEW.swimmer_id,NEW.season_id,NEW.event_course,"
        "NEW.event_distance,NEW.event_stroke)"
    )
    source_key = f"CASE WHEN {origin}='manual' THEN {manual_source_key} ELSE {official_source_key} END"
    before = _meet_mapping(
        club_id, "NEW.meet_id", f"'club:{club_id}:meet:' || NEW.meet_id"
    )
    insert = (
        before
        + f"""SELECT CASE WHEN {athlete} IS NULL OR NEW.event_id IS NULL OR NEW.event_name IS NULL OR NEW.time_text IS NULL
            OR {origin} NOT IN ('official','manual')
            OR ({origin}='official' AND (NEW.meet_id IS NULL OR NEW.source_url IS NULL))
            OR ({origin}='manual' AND (NEW.meet_id IS NOT NULL OR NEW.source_url IS NOT NULL OR NEW.result_url IS NOT NULL))
            THEN RAISE(ABORT,'Incomplete club result') END;
        INSERT INTO result_facts(athlete_id,canonical_meet_id,fact_key,{",".join(map(quote, FACT_COLUMNS))},origin)
        SELECT {athlete},{meet},{fact_key},{fact_values},{origin}
        WHERE NOT EXISTS(SELECT 1 FROM result_facts WHERE fact_key={fact_key});
        INSERT INTO result_sources(club_id,swimmer_id,meet_id,result_id,source_url,result_url,source_key,
            created_at,created_by,updated_at,updated_by)
        SELECT {club_id},NEW.swimmer_id,NEW.meet_id,result_id,NEW.source_url,NEW.result_url,{source_key},
            NEW.created_at,NEW.created_by,NEW.updated_at,NEW.updated_by
        FROM result_facts WHERE fact_key={fact_key};"""
    )
    oldkey = source_key.replace("NEW.", "OLD.")
    delete = (
        f"DELETE FROM result_sources WHERE club_id={club_id} AND source_key={oldkey};"
        "DELETE FROM result_facts WHERE origin='manual' "
        "AND NOT EXISTS(SELECT 1 FROM result_sources WHERE result_sources.result_id=result_facts.result_id) "
        "AND NOT EXISTS(SELECT 1 FROM result_grants WHERE result_grants.result_id=result_facts.result_id);"
    )
    _trigger(connection, "results", "INSERT", insert)
    _trigger(connection, "results", "DELETE", delete)
    _trigger(connection, "results", "UPDATE", delete + insert)


def _legacy_results_alias(connection, club_id, spec, access_mode):
    columns = ",".join(
        "s." + quote(c)
        if c in {"swimmer_id", "meet_id", "source_url", "result_url"}
        else "f." + quote(c)
        for c in spec.columns
    )
    granted = ",".join(
        {
            "swimmer_id": "ca.swimmer_id",
            "meet_id": "mk.meet_id",
            "source_url": "'transfer://' || g.transfer_id",
            "result_url": "'result://' || f.result_id",
        }.get(c, "f." + quote(c))
        for c in spec.columns
    )
    connection.execute(f"""CREATE TEMP VIEW results AS SELECT {columns} FROM main.result_sources s
        JOIN main.result_facts f USING(result_id) WHERE s.club_id={club_id}
        UNION SELECT {granted} FROM main.result_grants g JOIN main.result_facts f USING(result_id)
        JOIN main.club_athletes ca ON ca.athlete_id=f.athlete_id AND ca.club_id=g.club_id
        JOIN main.meet_keys mk ON mk.canonical_meet_id=f.canonical_meet_id AND mk.club_id=g.club_id
        WHERE g.club_id={club_id} AND NOT EXISTS(SELECT 1 FROM main.result_sources s WHERE s.club_id=g.club_id AND s.result_id=g.result_id)""")
    if access_mode is NamespaceAccessMode.READ_WRITE:
        _legacy_results_write_triggers(connection, club_id, spec)


def _legacy_results_write_triggers(connection, club_id, spec):
    athlete = f"(SELECT athlete_id FROM club_athletes WHERE club_id={club_id} AND swimmer_id=NEW.swimmer_id)"
    meet = f"(SELECT canonical_meet_id FROM meet_keys WHERE club_id={club_id} AND meet_id=NEW.meet_id)"
    fact_values = ",".join("NEW." + quote(c) for c in FACT_COLUMNS)
    fact_key = f"json_array({athlete},{meet},{fact_values})"
    source_key = (
        "json_array(" + ",".join("NEW." + quote(c) for c in spec.pk_columns) + ")"
    )
    insert = (
        _meet_mapping(club_id, "NEW.meet_id", f"'club:{club_id}:meet:' || NEW.meet_id")
        + f"""SELECT CASE WHEN {athlete} IS NULL OR NEW.event_id IS NULL OR NEW.event_name IS NULL OR NEW.time_text IS NULL OR NEW.source_url IS NULL THEN RAISE(ABORT,'Incomplete club result') END;
        INSERT INTO result_facts(athlete_id,canonical_meet_id,fact_key,{",".join(map(quote, FACT_COLUMNS))})
        SELECT {athlete},{meet},{fact_key},{fact_values} WHERE NOT EXISTS(SELECT 1 FROM result_facts WHERE fact_key={fact_key});
        INSERT INTO result_sources(club_id,swimmer_id,meet_id,result_id,source_url,result_url,source_key)
        SELECT {club_id},NEW.swimmer_id,NEW.meet_id,result_id,NEW.source_url,NEW.result_url,{source_key}
        FROM result_facts WHERE fact_key={fact_key};"""
    )
    oldkey = source_key.replace("NEW.", "OLD.")
    delete = (
        f"DELETE FROM result_sources WHERE club_id={club_id} AND source_key={oldkey};"
    )
    _trigger(connection, "results", "INSERT", insert)
    _trigger(connection, "results", "DELETE", delete)
    _trigger(connection, "results", "UPDATE", delete + insert)


def install_club_namespace(
    connection, club_slug, *, include_results_tables, include_hy3_tables,
    access_mode: NamespaceAccessMode = NamespaceAccessMode.READ_WRITE,
):
    access_mode = NamespaceAccessMode(access_mode)
    namespace = normalize_club_slug(club_slug)
    row = connection.execute(
        "SELECT club_id FROM main.clubs WHERE namespace_slug=? AND retired_at IS NULL",
        (namespace,),
    ).fetchone()
    if not row:
        raise RuntimeError(
            "Club is not provisioned. Create it before opening a connection."
        )
    club_id = int(row[0])
    connection.execute("DROP VIEW IF EXISTS temp.current_club")
    connection.execute(f"CREATE TEMP VIEW current_club AS SELECT {club_id} AS club_id")
    for spec in SPECS:
        if spec.base_name == "results":
            _results_alias(connection, club_id, access_mode)
        else:
            _generic_alias(connection, spec, club_id, access_mode)
    connection.execute("DROP VIEW IF EXISTS temp.meet_display_contexts")
    connection.execute("""CREATE TEMP VIEW meet_display_contexts AS
        SELECT l.imported_meet_id AS meet_id, l.source_file AS source_url, m.name AS meet_name, m.planned_meet_id
        FROM (
            SELECT imported_meet_id, source_file, MIN(planned_meet_id) AS planned_meet_id
            FROM planned_meet_result_links GROUP BY imported_meet_id, source_file
            HAVING COUNT(*)=1
        ) l JOIN planned_meets m ON m.planned_meet_id=l.planned_meet_id""")
    if access_mode is NamespaceAccessMode.READ_ONLY:
        connection.execute("PRAGMA query_only=ON")
    return namespace


def clear_club_namespace(connection):
    connection.execute("DROP VIEW IF EXISTS temp.meet_display_contexts")
    for spec in SPECS:
        _drop(connection, spec.base_name)
    for legacy_name in (
        "hy3_imports",
        "hy3_members",
        "hy3_swimmer_records",
    ):
        _drop(connection, legacy_name)
    connection.execute("DROP VIEW IF EXISTS temp.current_club")


def provision_club_namespace(
    connection, club_slug, *, include_results_tables, include_hy3_tables
):
    namespace = normalize_club_slug(club_slug)
    with transaction(connection):
        install_club_namespace(
            connection, namespace, include_results_tables=True, include_hy3_tables=True
        )
        connection.execute("""INSERT OR IGNORE INTO age_refresh_state(singleton,completed_on) VALUES (1,'0001-01-01')""")
        connection.execute("""INSERT INTO team_rosters(name,roster_kind,season_id,course_type,owner_only,created_at,created_by,updated_at,updated_by)
            SELECT 'Archive','archive',NULL,NULL,1,strftime('%Y-%m-%dT%H:%M:%fZ','now'),'system',strftime('%Y-%m-%dT%H:%M:%fZ','now'),'system'
            WHERE NOT EXISTS(SELECT 1 FROM team_rosters WHERE roster_kind='archive')""")
    return namespace
