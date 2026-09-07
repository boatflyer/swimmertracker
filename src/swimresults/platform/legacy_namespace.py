from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from swimresults.platform.transactions import transaction

_SLUG_RE = re.compile(r"[^a-z0-9_]+")


@dataclass(frozen=True)
class TableSpec:
    base_name: str
    columns: tuple[str, ...]
    create_sql: str
    pk_columns: tuple[str, ...]
    insert_columns: tuple[str, ...] | None = None
    insert_expressions: tuple[str, ...] | None = None


_RESULTS_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        base_name="swimmers",
        columns=(
            "swimmer_id",
            "name",
            "gender",
            "hometown",
            "swimmer_age",
            "roster_page",
            "roster_url",
            "swimmer_url",
            "last_seen_at",
            "last_synced_at",
            "last_error",
            "usaswimming_id",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                swimmer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                gender TEXT NOT NULL,
                hometown TEXT,
                swimmer_age INTEGER,
                roster_page INTEGER NOT NULL,
                roster_url TEXT NOT NULL,
                swimmer_url TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                last_synced_at TEXT,
                last_error TEXT,
                usaswimming_id TEXT
            )
            """
        ),
        pk_columns=("swimmer_id",),
    ),
    TableSpec(
        base_name="swimmer_meets",
        columns=(
            "swimmer_id",
            "meet_id",
            "meet_name",
            "meet_date",
            "meet_url",
            "source_url",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                meet_name TEXT NOT NULL,
                meet_date TEXT,
                meet_url TEXT NOT NULL,
                source_url TEXT NOT NULL,
                PRIMARY KEY (swimmer_id, meet_id)
            )
            """
        ),
        pk_columns=("swimmer_id", "meet_id"),
    ),
    TableSpec(
        base_name="results",
        columns=(
            "swimmer_id",
            "meet_id",
            "season_id",
            "swimmer_age",
            "event_age",
            "event_id",
            "event_name",
            "event_course",
            "event_distance",
            "event_stroke",
            "num_legs",
            "round_name",
            "time_text",
            "time_seconds",
            "place_text",
            "improvement_text",
            "flags",
            "result_url",
            "source_url",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                swimmer_id INTEGER NOT NULL,
                meet_id INTEGER NOT NULL,
                season_id INTEGER,
                swimmer_age INTEGER,
                event_age TEXT,
                event_id TEXT NOT NULL,
                event_name TEXT NOT NULL,
                event_course TEXT,
                event_distance INTEGER,
                event_stroke TEXT,
                num_legs INTEGER,
                round_name TEXT,
                time_text TEXT NOT NULL,
                time_seconds REAL,
                place_text TEXT,
                improvement_text TEXT,
                flags TEXT,
                result_url TEXT,
                source_url TEXT NOT NULL,
                PRIMARY KEY (swimmer_id, meet_id, event_id, round_name, time_text, result_url)
            )
            """
        ),
        pk_columns=(
            "swimmer_id",
            "meet_id",
            "event_id",
            "round_name",
            "time_text",
            "result_url",
        ),
    ),
    TableSpec(
        base_name="swimmer_identity_profiles",
        columns=(
            "swimmer_id",
            "first_name",
            "last_name",
            "preferred_name",
            "birth_date",
            "updated_at",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                swimmer_id INTEGER PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                preferred_name TEXT,
                birth_date TEXT,
                updated_at TEXT NOT NULL
            )
            """
        ),
        pk_columns=("swimmer_id",),
    ),
    TableSpec(
        base_name="swimmer_identity_aliases",
        columns=(
            "alias_id",
            "source_kind",
            "source_key",
            "decision",
            "swimmer_id",
            "source_name",
            "source_gender",
            "source_birth_date",
            "source_team_code",
            "created_at",
            "created_by",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_kind TEXT NOT NULL,
                source_key TEXT NOT NULL,
                decision TEXT NOT NULL,
                swimmer_id INTEGER,
                source_name TEXT NOT NULL,
                source_gender TEXT,
                source_birth_date TEXT,
                source_team_code TEXT,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                UNIQUE (source_kind, source_key)
            )
            """
        ),
        pk_columns=("alias_id",),
        insert_columns=(
            "source_kind",
            "source_key",
            "decision",
            "swimmer_id",
            "source_name",
            "source_gender",
            "source_birth_date",
            "source_team_code",
            "created_at",
            "created_by",
        ),
        insert_expressions=tuple(
            f'NEW."{column}"'
            for column in (
                "source_kind",
                "source_key",
                "decision",
                "swimmer_id",
                "source_name",
                "source_gender",
                "source_birth_date",
                "source_team_code",
                "created_at",
                "created_by",
            )
        ),
    ),
    TableSpec(
        base_name="import_runs",
        columns=(
            "import_run_id",
            "source_kind",
            "source_file",
            "source_hash",
            "meet_name",
            "meet_start_date",
            "mode",
            "status",
            "planned_meet_id",
            "swimmer_rows",
            "matched_rows",
            "created_profiles",
            "excluded_rows",
            "results_written",
            "error_message",
            "created_at",
            "created_by",
            "completed_at",
            "review_json",
            "timings_json",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                import_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_kind TEXT NOT NULL,
                source_file TEXT NOT NULL,
                source_hash TEXT NOT NULL,
                meet_name TEXT,
                meet_start_date TEXT,
                mode TEXT NOT NULL,
                status TEXT NOT NULL,
                planned_meet_id INTEGER,
                swimmer_rows INTEGER NOT NULL DEFAULT 0,
                matched_rows INTEGER NOT NULL DEFAULT 0,
                created_profiles INTEGER NOT NULL DEFAULT 0,
                excluded_rows INTEGER NOT NULL DEFAULT 0,
                results_written INTEGER NOT NULL DEFAULT 0,
                error_message TEXT,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                completed_at TEXT,
                review_json TEXT NOT NULL DEFAULT '{{}}',
                timings_json TEXT NOT NULL DEFAULT '{{}}'
            )
            """
        ),
        pk_columns=("import_run_id",),
        insert_columns=tuple(
            column
            for column in (
                "source_kind",
                "source_file",
                "source_hash",
                "meet_name",
                "meet_start_date",
                "mode",
                "status",
                "planned_meet_id",
                "swimmer_rows",
                "matched_rows",
                "created_profiles",
                "excluded_rows",
                "results_written",
                "error_message",
                "created_at",
                "created_by",
                "completed_at",
                "review_json",
                "timings_json",
            )
        ),
        insert_expressions=tuple(
            f'NEW."{column}"'
            for column in (
                "source_kind",
                "source_file",
                "source_hash",
                "meet_name",
                "meet_start_date",
                "mode",
                "status",
                "planned_meet_id",
                "swimmer_rows",
                "matched_rows",
                "created_profiles",
                "excluded_rows",
                "results_written",
                "error_message",
                "created_at",
                "created_by",
                "completed_at",
                "review_json",
                "timings_json",
            )
        ),
    ),
    TableSpec(
        base_name="import_result_evidence",
        columns=("source_file", "result_key", "meet_id", "swimmer_id", "row_json"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            source_file TEXT NOT NULL, result_key TEXT NOT NULL,
            meet_id INTEGER NOT NULL, swimmer_id INTEGER NOT NULL, row_json TEXT NOT NULL,
            PRIMARY KEY (source_file, result_key)
        )""",
        pk_columns=("source_file", "result_key"),
    ),
    TableSpec(
        base_name="planned_meets",
        columns=(
            "planned_meet_id",
            "name",
            "start_date",
            "end_date",
            "venue",
            "course",
            "entry_deadline",
            "notes",
            "status",
            "season_id",
            "created_at",
            "created_by",
            "updated_at",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                planned_meet_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                venue TEXT,
                course TEXT,
                entry_deadline TEXT,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'draft',
                season_id INTEGER,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        ),
        pk_columns=("planned_meet_id",),
        insert_columns=tuple(
            column
            for column in (
                "name",
                "start_date",
                "end_date",
                "venue",
                "course",
                "entry_deadline",
                "notes",
                "status",
                "season_id",
                "created_at",
                "created_by",
                "updated_at",
            )
        ),
        insert_expressions=tuple(
            f'NEW."{column}"'
            for column in (
                "name",
                "start_date",
                "end_date",
                "venue",
                "course",
                "entry_deadline",
                "notes",
                "status",
                "season_id",
                "created_at",
                "created_by",
                "updated_at",
            )
        ),
    ),
    TableSpec(
        base_name="planned_meet_events",
        columns=(
            "planned_meet_id",
            "event_key",
            "event_distance",
            "event_stroke",
            "course",
            "is_relay",
            "sort_order",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                planned_meet_id INTEGER NOT NULL,
                event_key TEXT NOT NULL,
                event_distance INTEGER NOT NULL,
                event_stroke TEXT NOT NULL,
                course TEXT NOT NULL,
                is_relay INTEGER NOT NULL DEFAULT 0,
                sort_order INTEGER NOT NULL,
                PRIMARY KEY (planned_meet_id, event_key)
            )
            """
        ),
        pk_columns=("planned_meet_id", "event_key"),
    ),
    TableSpec(
        base_name="planned_meet_entries",
        columns=(
            "planned_meet_id",
            "swimmer_id",
            "event_key",
            "entry_status",
            "seed_time",
            "notes",
            "updated_at",
            "updated_by",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                planned_meet_id INTEGER NOT NULL,
                swimmer_id INTEGER NOT NULL,
                event_key TEXT NOT NULL,
                entry_status TEXT NOT NULL DEFAULT 'entered',
                seed_time TEXT,
                notes TEXT,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                PRIMARY KEY (planned_meet_id, swimmer_id, event_key)
            )
            """
        ),
        pk_columns=("planned_meet_id", "swimmer_id", "event_key"),
    ),
    TableSpec(
        base_name="planned_meet_result_links",
        columns=(
            "planned_meet_id",
            "imported_meet_id",
            "source_file",
            "linked_at",
            "linked_by",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                planned_meet_id INTEGER NOT NULL,
                imported_meet_id INTEGER NOT NULL,
                source_file TEXT NOT NULL,
                linked_at TEXT NOT NULL,
                linked_by TEXT NOT NULL,
                PRIMARY KEY (planned_meet_id, imported_meet_id, source_file)
            )
            """
        ),
        pk_columns=("planned_meet_id", "imported_meet_id", "source_file"),
    ),
    TableSpec(
        base_name="imported_meet_event_eligibility",
        columns=("source_file", "meet_id", "gender", "low_age", "high_age"),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                source_file TEXT NOT NULL,
                meet_id INTEGER NOT NULL,
                gender TEXT NOT NULL,
                low_age INTEGER NOT NULL,
                high_age INTEGER NOT NULL,
                PRIMARY KEY (source_file, meet_id, gender, low_age, high_age),
                CHECK (gender IN ('M', 'F')),
                CHECK (low_age BETWEEN 0 AND 109),
                CHECK (high_age BETWEEN low_age AND 109)
            )
            """
        ),
        pk_columns=("source_file", "meet_id", "gender", "low_age", "high_age"),
    ),
    TableSpec(
        base_name="share_links",
        columns=(
            "share_link_id",
            "token_hash",
            "token_plaintext",
            "label",
            "created_by",
            "created_at",
            "expires_at",
            "last_used_at",
            "share_scope",
            "allowed_season_id",
            "allowed_gender",
            "allowed_age_group",
            "revoked_at",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
                token_hash TEXT UNIQUE NOT NULL,
                token_plaintext TEXT,
                label TEXT NOT NULL,
                created_by TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                last_used_at TEXT,
                share_scope TEXT NOT NULL DEFAULT 'results_page',
                allowed_season_id INTEGER,
                allowed_gender TEXT,
                allowed_age_group TEXT,
                revoked_at TEXT
            )
            """
        ),
        pk_columns=("share_link_id",),
        insert_columns=(
            "token_hash",
            "token_plaintext",
            "label",
            "created_by",
            "created_at",
            "expires_at",
            "last_used_at",
            "share_scope",
            "allowed_season_id",
            "allowed_gender",
            "allowed_age_group",
            "revoked_at",
        ),
        insert_expressions=(
            'NEW."token_hash"',
            'NEW."token_plaintext"',
            'NEW."label"',
            'NEW."created_by"',
            'NEW."created_at"',
            'NEW."expires_at"',
            'NEW."last_used_at"',
            "COALESCE(NEW.\"share_scope\", 'results_page')",
            'NEW."allowed_season_id"',
            'NEW."allowed_gender"',
            'NEW."allowed_age_group"',
            'NEW."revoked_at"',
        ),
    ),
)

_ROSTER_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        base_name="team_rosters",
        columns=(
            "team_roster_id",
            "name",
            "roster_kind",
            "season_id",
            "course_type",
            "owner_only",
            "created_at",
            "created_by",
            "updated_at",
            "updated_by",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                team_roster_id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                roster_kind TEXT NOT NULL,
                season_id INTEGER,
                course_type TEXT,
                owner_only INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                created_by TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                CHECK (roster_kind IN ('seasonal', 'archive')),
                CHECK (course_type IS NULL OR course_type IN ('short', 'long'))
            )
            """
        ),
        pk_columns=("team_roster_id",),
    ),
    TableSpec(
        base_name="team_roster_members",
        columns=(
            "team_roster_id",
            "swimmer_id",
            "eligibility_age",
            "added_at",
            "added_by",
            "updated_at",
            "updated_by",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                team_roster_id INTEGER NOT NULL,
                swimmer_id INTEGER NOT NULL,
                eligibility_age INTEGER,
                added_at TEXT NOT NULL,
                added_by TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                updated_by TEXT NOT NULL,
                PRIMARY KEY (team_roster_id, swimmer_id)
            )
            """
        ),
        pk_columns=("team_roster_id", "swimmer_id"),
    ),
)

_HY3_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        base_name="hy3_imports",
        columns=("source_file", "imported_at", "row_count"),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
                source_file TEXT PRIMARY KEY,
                imported_at TEXT NOT NULL,
                row_count INTEGER NOT NULL
            )
            """
        ),
        pk_columns=("source_file",),
    ),
    TableSpec(
        base_name="hy3_members",
        columns=(
            "member_key",
            "usaswimming_id",
            "fmc_swimmer_id",
            "fmc_name",
            "gender",
            "last_name",
            "first_name",
            "preferred_name",
            "middle_initial",
            "dob",
            "latest_age",
            "latest_team_code",
            "last_imported_at",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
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
            )
            """
        ),
        pk_columns=("member_key",),
    ),
    TableSpec(
        base_name="hy3_swimmer_records",
        columns=(
            "source_file",
            "line_number",
            "member_key",
            "usaswimming_id",
            "fmc_swimmer_id",
            "hy3_member_number",
            "gender",
            "last_name",
            "first_name",
            "preferred_name",
            "middle_initial",
            "age",
            "dob",
            "team_code",
            "raw_record",
            "imported_at",
        ),
        create_sql=(
            """
            CREATE TABLE IF NOT EXISTS {table} (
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
            )
            """
        ),
        pk_columns=("source_file", "line_number"),
    ),
)


def _quote_identifier(value: str) -> str:
    return '"' + value.replace('"', '""') + '"'


def normalize_club_slug(club_slug: str) -> str:
    lowered = (club_slug or "").strip().lower().replace("-", "_")
    sanitized = _SLUG_RE.sub("_", lowered).strip("_")
    return sanitized or "default"


def _club_table_name(club_slug: str, base_name: str) -> str:
    return f"club_{club_slug}__{base_name}"


def _index_name(club_slug: str, suffix: str) -> str:
    return f"idx_{club_slug}_{suffix}"


def _drop_temp_alias(connection: sqlite3.Connection, base_name: str) -> None:
    connection.execute(f"DROP VIEW IF EXISTS temp.{_quote_identifier(base_name)}")
    connection.execute(
        f"DROP TRIGGER IF EXISTS temp.{_quote_identifier(base_name + '_club_insert')}"
    )
    connection.execute(
        f"DROP TRIGGER IF EXISTS temp.{_quote_identifier(base_name + '_club_update')}"
    )
    connection.execute(
        f"DROP TRIGGER IF EXISTS temp.{_quote_identifier(base_name + '_club_delete')}"
    )


def _pk_where(prefix: str, pk_columns: tuple[str, ...]) -> str:
    return " AND ".join(
        f"{_quote_identifier(column)} IS {prefix}.{_quote_identifier(column)}"
        for column in pk_columns
    )


def _create_temp_alias(
    connection: sqlite3.Connection, spec: TableSpec, club_table_name: str
) -> None:
    _drop_temp_alias(connection, spec.base_name)

    selected_columns = ", ".join(_quote_identifier(column) for column in spec.columns)
    connection.execute(
        (
            f"CREATE TEMP VIEW {_quote_identifier(spec.base_name)} AS "
            f"SELECT {selected_columns} FROM main.{_quote_identifier(club_table_name)}"
        )
    )

    insert_columns = spec.insert_columns or spec.columns
    insert_expressions = spec.insert_expressions or tuple(
        f"NEW.{_quote_identifier(column)}" for column in insert_columns
    )
    insert_col_sql = ", ".join(_quote_identifier(column) for column in insert_columns)
    insert_values_sql = ", ".join(
        f"COALESCE({expression}, '{{}}')"
        if column in {"review_json", "timings_json"}
        else expression
        for column, expression in zip(insert_columns, insert_expressions)
    )

    connection.execute(
        (
            f"CREATE TEMP TRIGGER {_quote_identifier(spec.base_name + '_club_insert')} "
            f"INSTEAD OF INSERT ON {_quote_identifier(spec.base_name)} "
            f"BEGIN "
            f"INSERT INTO {_quote_identifier(club_table_name)} ({insert_col_sql}) VALUES ({insert_values_sql}); "
            f"END"
        )
    )

    update_set_sql = ", ".join(
        f"{_quote_identifier(column)} = NEW.{_quote_identifier(column)}"
        for column in spec.columns
    )
    update_where_sql = _pk_where("OLD", spec.pk_columns)
    connection.execute(
        (
            f"CREATE TEMP TRIGGER {_quote_identifier(spec.base_name + '_club_update')} "
            f"INSTEAD OF UPDATE ON {_quote_identifier(spec.base_name)} "
            f"BEGIN "
            f"UPDATE {_quote_identifier(club_table_name)} SET {update_set_sql} WHERE {update_where_sql}; "
            f"END"
        )
    )

    delete_where_sql = _pk_where("OLD", spec.pk_columns)
    connection.execute(
        (
            f"CREATE TEMP TRIGGER {_quote_identifier(spec.base_name + '_club_delete')} "
            f"INSTEAD OF DELETE ON {_quote_identifier(spec.base_name)} "
            f"BEGIN "
            f"DELETE FROM {_quote_identifier(club_table_name)} WHERE {delete_where_sql}; "
            f"END"
        )
    )


def provision_club_namespace(
    connection: sqlite3.Connection,
    club_slug: str,
    *,
    include_results_tables: bool,
    include_hy3_tables: bool,
) -> str:
    normalized_slug = normalize_club_slug(club_slug)
    specs: list[TableSpec] = []
    if include_results_tables:
        specs.extend(_RESULTS_TABLES)
        specs.extend(_ROSTER_TABLES)
    if include_hy3_tables:
        specs.extend(_HY3_TABLES)

    if not specs:
        return normalized_slug

    with transaction(connection):
        for spec in specs:
            club_table_name = _club_table_name(normalized_slug, spec.base_name)
            connection.execute(
                spec.create_sql.format(table=_quote_identifier(club_table_name))
            )
            _create_temp_alias(connection, spec, club_table_name)

        if include_results_tables:
            swimmers_table = _quote_identifier(
                _club_table_name(normalized_slug, "swimmers")
            )
            results_table = _quote_identifier(
                _club_table_name(normalized_slug, "results")
            )
            share_table = _quote_identifier(
                _club_table_name(normalized_slug, "share_links")
            )
            entries_table = _quote_identifier(
                _club_table_name(normalized_slug, "planned_meet_entries")
            )
            planned_meets_table = _quote_identifier(
                _club_table_name(normalized_slug, "planned_meets")
            )
            rosters_table = _quote_identifier(
                _club_table_name(normalized_slug, "team_rosters")
            )
            roster_members_table = _quote_identifier(
                _club_table_name(normalized_slug, "team_roster_members")
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'planned_meet_entries_swimmer'))} "
                    f"ON {entries_table} (planned_meet_id, swimmer_id)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'planned_meets_season_course'))} "
                    f"ON {planned_meets_table} (season_id, course, status, start_date)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'swimmers_gender_age'))} "
                    f"ON {swimmers_table} (gender, swimmer_age, swimmer_id)"
                )
            )
            connection.execute(
                (
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'swimmers_usaswimming_id'))} "
                    f"ON {swimmers_table} (usaswimming_id) WHERE usaswimming_id IS NOT NULL"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'results_season_swimmer_course'))} "
                    f"ON {results_table} (season_id, swimmer_id, event_course)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'share_links_expires'))} "
                    f"ON {share_table} (expires_at)"
                )
            )
            connection.execute(
                (
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'team_rosters_season'))} "
                    f"ON {rosters_table} (season_id, course_type) WHERE roster_kind = 'seasonal'"
                )
            )
            connection.execute(
                (
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'team_rosters_archive'))} "
                    f"ON {rosters_table} (roster_kind) WHERE roster_kind = 'archive'"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'team_roster_members_swimmer'))} "
                    f"ON {roster_members_table} (swimmer_id, team_roster_id)"
                )
            )
            connection.execute(
                """
                INSERT INTO team_rosters (
                    name, roster_kind, season_id, course_type, owner_only,
                    created_at, created_by, updated_at, updated_by
                )
                SELECT 'Archive', 'archive', NULL, NULL, 1,
                       strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 'system',
                       strftime('%Y-%m-%dT%H:%M:%fZ', 'now'), 'system'
                WHERE NOT EXISTS (
                    SELECT 1 FROM team_rosters WHERE roster_kind = 'archive'
                )
                """
            )

        if include_hy3_tables:
            members_table = _quote_identifier(
                _club_table_name(normalized_slug, "hy3_members")
            )
            records_table = _quote_identifier(
                _club_table_name(normalized_slug, "hy3_swimmer_records")
            )
            connection.execute(
                (
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'hy3_members_usaswimming_id'))} "
                    f"ON {members_table} (usaswimming_id) WHERE usaswimming_id IS NOT NULL"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'hy3_members_name'))} "
                    f"ON {members_table} (last_name, first_name)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'hy3_swimmer_records_member_key'))} "
                    f"ON {records_table} (member_key)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'hy3_swimmer_records_usaswimming_id'))} "
                    f"ON {records_table} (usaswimming_id)"
                )
            )
            connection.execute(
                (
                    f"CREATE INDEX IF NOT EXISTS {_quote_identifier(_index_name(normalized_slug, 'hy3_swimmer_records_name'))} "
                    f"ON {records_table} (last_name, first_name)"
                )
            )

    return normalized_slug


def install_club_namespace(
    connection: sqlite3.Connection,
    club_slug: str,
    *,
    include_results_tables: bool,
    include_hy3_tables: bool,
) -> str:
    namespace = normalize_club_slug(club_slug)
    specs = [
        *(_RESULTS_TABLES + _ROSTER_TABLES if include_results_tables else ()),
        *(_HY3_TABLES if include_hy3_tables else ()),
    ]
    for spec in specs:
        table = _club_table_name(namespace, spec.base_name)
        columns = {
            row[1]
            for row in connection.execute(
                f"PRAGMA main.table_info({_quote_identifier(table)})"
            )
        }
        if not set(spec.columns).issubset(columns):
            raise RuntimeError(
                f"Club schema is incomplete; run swimresults-migrate before opening {namespace}."
            )
    for spec in specs:
        _create_temp_alias(
            connection, spec, _club_table_name(namespace, spec.base_name)
        )
    return namespace
