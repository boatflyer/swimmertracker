from __future__ import annotations

import re
from dataclasses import dataclass

_SLUG_RE = re.compile(r"[^a-z0-9_]+")


@dataclass(frozen=True)
class TableSpec:
    base_name: str
    columns: tuple[str, ...]
    create_sql: str
    pk_columns: tuple[str, ...]
    insert_columns: tuple[str, ...] | None = None
    insert_expressions: tuple[str, ...] | None = None


TIME_STANDARDS = TableSpec(
    base_name="time_standards",
    columns=("standard_id", "family", "source", "source_url", "source_season", "age_group", "gender", "event", "course",
             "standard", "meet_level", "section", "time", "seconds", "applies_from_season", "applies_through_season"),
    create_sql="""CREATE TABLE IF NOT EXISTS {table} (
        standard_id INTEGER PRIMARY KEY, family TEXT NOT NULL CHECK(family IN ('national','illinois')),
        source TEXT NOT NULL, source_url TEXT NOT NULL, source_season TEXT NOT NULL DEFAULT '',
        age_group TEXT NOT NULL, gender TEXT NOT NULL, event TEXT NOT NULL, course TEXT NOT NULL,
        standard TEXT, meet_level TEXT, section TEXT, time TEXT NOT NULL, seconds REAL NOT NULL CHECK(seconds>0),
        applies_from_season INTEGER CHECK(applies_from_season IS NULL OR (typeof(applies_from_season)='integer' AND applies_from_season BETWEEN -96 AND 203)),
        applies_through_season INTEGER CHECK(applies_through_season IS NULL OR (typeof(applies_through_season)='integer' AND applies_through_season BETWEEN -96 AND 203)),
        CHECK(applies_from_season IS NULL OR applies_through_season IS NULL OR applies_from_season<=applies_through_season))""",
    pk_columns=("standard_id",),
)


STANDARDS_STATE = TableSpec(
    base_name="standards_state",
    columns=("singleton", "database_uuid", "epoch"),
    create_sql="""CREATE TABLE {table} (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        database_uuid TEXT NOT NULL,
        epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0))""",
    pk_columns=("singleton",),
)


_RESULTS_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        base_name="branding_settings",
        columns=("settings_id", "short_name", "theme_key", "logo_data", "revision"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            settings_id TEXT PRIMARY KEY DEFAULT 'brand' CHECK(settings_id='brand'),
            short_name TEXT NOT NULL DEFAULT '', theme_key TEXT NOT NULL DEFAULT 'warm', logo_data BLOB,
            revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0))""",
        pk_columns=("settings_id",),
    ),
    TableSpec(
        base_name="coach_invitations",
        columns=("invitation_id", "email", "token_hash", "created_by", "created_at", "expires_at", "sent_at", "accepted_at", "cancelled_at", "delivery_failed_at"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            invitation_id TEXT PRIMARY KEY, email TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE, created_by TEXT NOT NULL,
            created_at TEXT NOT NULL, expires_at TEXT NOT NULL, sent_at TEXT,
            accepted_at TEXT, cancelled_at TEXT, delivery_failed_at TEXT,
            CHECK(accepted_at IS NULL OR cancelled_at IS NULL))""",
        pk_columns=("invitation_id",),
    ),
    TableSpec(
        base_name="standard_sets",
        columns=(
            "standard_set_id",
            "name",
            "reference_source",
            "replaces_standard_set_id",
            "applies_from_season",
            "applies_through_season",
            "enabled",
            "removed",
            "revision",
        ),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            standard_set_id TEXT PRIMARY KEY, name TEXT NOT NULL, reference_source TEXT,
            replaces_standard_set_id TEXT,
            applies_from_season INTEGER CHECK(applies_from_season IS NULL OR (typeof(applies_from_season)='integer' AND applies_from_season BETWEEN -96 AND 203)),
            applies_through_season INTEGER CHECK(applies_through_season IS NULL OR (typeof(applies_through_season)='integer' AND applies_through_season BETWEEN -96 AND 203)),
            enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
            removed INTEGER NOT NULL DEFAULT 0 CHECK(removed IN (0,1)),
            revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
            CHECK(applies_from_season IS NULL OR applies_through_season IS NULL OR applies_from_season<=applies_through_season),
            UNIQUE (reference_source),
            CHECK(removed=0 OR (reference_source IS NOT NULL AND enabled=0)))""",
        pk_columns=("standard_set_id",),
    ),
    TableSpec(
        base_name="standard_revisions",
        columns=("standard_set_id", "revision", "action", "actor", "created_at", "snapshot_json"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            standard_set_id TEXT NOT NULL, revision INTEGER NOT NULL CHECK(revision>0),
            action TEXT NOT NULL CHECK(action IN ('baseline','save','apply','delete','split')),
            actor TEXT NOT NULL, created_at TEXT NOT NULL,
            snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json) AND json_type(snapshot_json)='object'),
            PRIMARY KEY(standard_set_id,revision))""",
        pk_columns=("standard_set_id", "revision"),
    ),
    TableSpec(
        base_name="standard_tables",
        columns=("standard_set_id", "age_group", "gender", "course", "rows_json"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            standard_set_id TEXT NOT NULL, age_group TEXT NOT NULL,
            gender TEXT NOT NULL CHECK(gender IN ('M','F')),
            course TEXT NOT NULL CHECK(course IN ('SCY','SCM','LCM')),
            rows_json TEXT NOT NULL CHECK(json_valid(rows_json) AND json_type(rows_json)='array'),
            PRIMARY KEY(standard_set_id,age_group,gender,course))""",
        pk_columns=("standard_set_id", "age_group", "gender", "course"),
    ),
    TableSpec(
        base_name="swimmers",
        columns=(
            "swimmer_id",
            "name",
            "gender",
            "hometown",
            "swimmer_age",
            "age_source",
            "imported_age",
            "age_revision",
            "age_calculated_on",
            "next_age_refresh_on",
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
                imported_age INTEGER CHECK(imported_age IS NULL OR imported_age>=0),
                age_revision INTEGER NOT NULL DEFAULT 0 CHECK(age_revision>=0),
                age_source TEXT NOT NULL DEFAULT 'unknown' CHECK(age_source IN ('dob','imported_age','unknown')),
                age_calculated_on TEXT,
                next_age_refresh_on TEXT,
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
            "public_id",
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
                public_id TEXT NOT NULL DEFAULT '',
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
                expires_at TEXT,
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
        base_name="source_summaries",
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
        base_name="import_identities",
        columns=(
            "member_key",
            "usaswimming_id",
            "club_swimmer_id",
            "athlete_name",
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
                club_swimmer_id INTEGER,
                athlete_name TEXT,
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
        base_name="identity_evidence",
        columns=(
            "source_file",
            "line_number",
            "member_key",
            "usaswimming_id",
            "club_swimmer_id",
            "source_member_number",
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
                club_swimmer_id INTEGER,
                source_member_number TEXT NOT NULL,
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


_AGE_TABLES = (
    TableSpec(
        base_name="season_age_assignments",
        columns=("team_roster_id", "swimmer_id", "assignment_json", "assigned_at", "assigned_by"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            team_roster_id INTEGER NOT NULL, swimmer_id INTEGER NOT NULL,
            assignment_json TEXT NOT NULL CHECK(json_valid(assignment_json) AND json_type(assignment_json)='object'),
            assigned_at TEXT NOT NULL, assigned_by TEXT NOT NULL,
            PRIMARY KEY(team_roster_id,swimmer_id))""",
        pk_columns=("team_roster_id", "swimmer_id"),
    ),
    TableSpec(
        base_name="age_refresh_state",
        columns=("singleton", "completed_on"),
        create_sql="""CREATE TABLE IF NOT EXISTS {table} (
            singleton INTEGER NOT NULL CHECK(singleton=1), completed_on TEXT NOT NULL,
            PRIMARY KEY(singleton))""",
        pk_columns=("singleton",),
    ),
)
