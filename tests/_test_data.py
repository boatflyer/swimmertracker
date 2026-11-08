from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Iterable

from swimresults.platform.club_namespace import provision_club_namespace
from swimresults.platform.database import configure_sqlite_runtime
from swimresults.platform.schema import migrate_database
from swimresults.shared.season import course_type, roster_season_label


@dataclass(frozen=True)
class Swimmer:
    swimmer_id: int
    name: str
    gender: str
    hometown: str | None
    roster_page: int
    roster_url: str
    swimmer_url: str


@dataclass(frozen=True)
class MeetReference:
    swimmer_id: int
    meet_id: int
    meet_name: str
    meet_date: str | None
    meet_url: str
    source_url: str


@dataclass(frozen=True)
class SwimResult:
    swimmer_id: int
    meet_id: int
    meet_name: str
    meet_date: str | None
    season_id: int | None
    swimmer_age: int | None
    event_age: str | None
    event_id: str
    event_name: str
    event_course: str | None
    event_distance: int | None
    event_stroke: str | None
    num_legs: int | None
    round_name: str | None
    time_text: str
    time_seconds: float | None
    place_text: str | None
    improvement_text: str | None
    flags: str | None
    result_url: str | None
    source_url: str


def init_db(connection: sqlite3.Connection, *, club_slug: str = "fmc") -> None:
    from swimresults.results.standards.loader import set_active_standards_db_path
    from pathlib import Path
    db_file = connection.execute('PRAGMA database_list').fetchone()[2]
    if db_file:
        set_active_standards_db_path(Path(db_file))
    configure_sqlite_runtime(connection)
    migrate_database(connection)
    connection.execute("""INSERT OR IGNORE INTO clubs(slug,namespace_slug,display_name,team_codes,coach_email_domains,created_at,updated_at,created_by)
        VALUES (?,?,?,?,?,'2026-01-01','2026-01-01','test')""", (club_slug,club_slug, 'FMC Swim' if club_slug=='fmc' else 'Rise Aquatic Club', 'FMC,ILFMC' if club_slug=='fmc' else club_slug.upper(), 'fmcaquatic.com' if club_slug=='fmc' else 'riseaquaticclub.org'))
    connection.commit()
    provision_club_namespace(
        connection,
        club_slug,
        include_results_tables=True,
        include_hy3_tables=True,
    )


def connect_test_db(path: str | bytes | sqlite3.Connection | object, *, club_slug: str = "fmc") -> sqlite3.Connection:
    connection = sqlite3.connect(path)  # type: ignore[arg-type]
    init_db(connection, club_slug=club_slug)
    return connection


def upsert_swimmers(connection: sqlite3.Connection, swimmers: Iterable[Swimmer], *, synced_at: str) -> None:
    for swimmer in swimmers:
        exists = connection.execute(
            "SELECT 1 FROM swimmers WHERE swimmer_id = ?",
            (swimmer.swimmer_id,),
        ).fetchone()
        if exists:
            connection.execute(
                """
                UPDATE swimmers
                SET name = ?, gender = ?, hometown = ?, roster_page = ?,
                    roster_url = ?, swimmer_url = ?, last_seen_at = ?
                WHERE swimmer_id = ?
                """,
                (
                    swimmer.name,
                    swimmer.gender,
                    swimmer.hometown,
                    swimmer.roster_page,
                    swimmer.roster_url,
                    swimmer.swimmer_url,
                    synced_at,
                    swimmer.swimmer_id,
                ),
            )
        else:
            connection.execute(
                """
                INSERT INTO swimmers (
                    swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                    roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, NULL, NULL)
                """,
                (
                    swimmer.swimmer_id,
                    swimmer.name,
                    swimmer.gender,
                    swimmer.hometown,
                    swimmer.roster_page,
                    swimmer.roster_url,
                    swimmer.swimmer_url,
                    synced_at,
                ),
            )
    connection.commit()


def replace_swimmer_results(
    connection: sqlite3.Connection,
    *,
    swimmer_id: int,
    swimmer_age: int | None,
    meets: Iterable[MeetReference],
    results: Iterable[SwimResult],
    synced_at: str,
    error: str | None = None,
) -> None:
    meet_rows = list(meets)
    result_rows = list(results)
    connection.execute("DELETE FROM swimmer_meets WHERE swimmer_id = ?", (swimmer_id,))
    connection.execute("DELETE FROM results WHERE swimmer_id = ?", (swimmer_id,))
    connection.executemany(
        """
        INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (meet.swimmer_id, meet.meet_id, meet.meet_name, meet.meet_date, meet.meet_url, meet.source_url)
            for meet in meet_rows
        ],
    )
    connection.executemany(
        """
        INSERT INTO results (
            swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
            event_name, event_course, event_distance, event_stroke, num_legs,
            round_name, time_text, time_seconds, place_text, improvement_text,
            flags, result_url, source_url
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                result.swimmer_id,
                result.meet_id,
                result.season_id,
                result.swimmer_age,
                result.event_age,
                result.event_id,
                result.event_name,
                result.event_course,
                result.event_distance,
                result.event_stroke,
                result.num_legs,
                result.round_name,
                result.time_text,
                result.time_seconds,
                result.place_text,
                result.improvement_text,
                result.flags,
                result.result_url,
                result.source_url,
            )
            for result in result_rows
        ],
    )
    connection.execute(
        "UPDATE swimmers SET swimmer_age = COALESCE(?, swimmer_age), last_synced_at = ?, last_error = ? WHERE swimmer_id = ?",
        (swimmer_age, synced_at, error, swimmer_id),
    )
    roster_ages: dict[tuple[int, str], int | None] = {}
    for result in result_rows:
        selected_course_type = course_type(result.event_course)
        if result.season_id is None or selected_course_type is None:
            continue
        key = (int(result.season_id), selected_course_type)
        if key not in roster_ages or roster_ages[key] is None:
            roster_ages[key] = result.swimmer_age
    for (season_id, selected_course_type), eligibility_age in roster_ages.items():
        connection.execute(
            """
            INSERT OR IGNORE INTO team_rosters (
                name, roster_kind, season_id, course_type, owner_only,
                created_at, created_by, updated_at, updated_by
            ) VALUES (?, 'seasonal', ?, ?, 0, ?, 'test fixture', ?, 'test fixture')
            """,
            (
                roster_season_label(season_id, selected_course_type),
                season_id,
                selected_course_type,
                synced_at,
                synced_at,
            ),
        )
        roster_id = connection.execute(
            """
            SELECT team_roster_id
            FROM team_rosters
            WHERE roster_kind = 'seasonal' AND season_id = ? AND course_type = ?
            """,
            (season_id, selected_course_type),
        ).fetchone()[0]
        connection.execute(
            """
            INSERT OR IGNORE INTO team_roster_members (
                team_roster_id, swimmer_id, eligibility_age,
                added_at, added_by, updated_at, updated_by
            ) VALUES (?, ?, ?, ?, 'test fixture', ?, 'test fixture')
            """,
            (roster_id, swimmer_id, eligibility_age, synced_at, synced_at),
        )
    connection.commit()


def restore_pre_global_standard_seasons_schema(connection):
    connection.executescript("""
        DROP TRIGGER reference_standard_range_insert;
        DROP TRIGGER reference_standard_range_update;
        ALTER TABLE time_standards DROP COLUMN applies_from_season;
        ALTER TABLE time_standards DROP COLUMN applies_through_season;
        DELETE FROM schema_version WHERE version>=43;
    """)


def restore_pre_standard_versions_schema(connection):
    restore_pre_global_standard_seasons_schema(connection)
    from swimresults.platform.club_namespace import clear_club_namespace
    scoped = connection.execute("SELECT 1 FROM sqlite_temp_master WHERE name='current_club'").fetchone()
    club_id = connection.execute("SELECT club_id FROM current_club").fetchone()[0] if scoped else None
    clear_club_namespace(connection)
    if club_id is not None:
        connection.execute(f"CREATE TEMP VIEW current_club AS SELECT {int(club_id)} AS club_id")
    connection.executescript("""
        DROP TABLE club_standard_revisions;
        DROP TRIGGER standard_version_range_insert;
        DROP TRIGGER standard_version_range_update;
        DROP INDEX standard_version_ranges;
        ALTER TABLE club_standard_sets DROP COLUMN applies_from_season;
        ALTER TABLE club_standard_sets DROP COLUMN applies_through_season;
        DELETE FROM schema_version WHERE version>=42;
    """)


def restore_pre_standards_cache_schema(connection):
    restore_pre_standard_versions_schema(connection)
    from swimresults.platform.club_namespace import clear_club_namespace
    scoped = connection.execute("SELECT 1 FROM sqlite_temp_master WHERE name='current_club'").fetchone()
    club_id = connection.execute("SELECT club_id FROM current_club").fetchone()[0] if scoped else None
    clear_club_namespace(connection)
    if club_id is not None:
        connection.execute(f"CREATE TEMP VIEW current_club AS SELECT {int(club_id)} AS club_id")
    connection.executescript("""
        DROP TRIGGER save_season_age_assignment;
        DROP TRIGGER project_age_profile_insert;
        DROP TRIGGER project_age_profile_update;
        DROP TRIGGER project_age_swimmer_insert;
        DROP TRIGGER protect_current_age;
        DROP TRIGGER project_imported_age;
        DROP TABLE roster_age_assignments;
        DROP TABLE club_age_refresh_state;
        DROP INDEX club_athlete_age_due;
        ALTER TABLE club_athletes DROP COLUMN imported_age;
        ALTER TABLE club_athletes DROP COLUMN age_revision;
        ALTER TABLE club_athletes DROP COLUMN age_source;
        ALTER TABLE club_athletes DROP COLUMN age_calculated_on;
        ALTER TABLE club_athletes DROP COLUMN next_age_refresh_on;
    """)
    connection.execute("DROP INDEX source_swimmer_lookup")
    for table in ("time_standards", "club_standard_sets", "club_standard_tables"):
        for action in ("insert", "update", "delete"):
            connection.execute(f"DROP TRIGGER IF EXISTS standards_epoch_{table}_{action}")
    connection.execute("DROP TABLE standards_state")
    connection.execute("DELETE FROM schema_version WHERE version>=40")
    connection.commit()


def restore_pre_settings_schema(connection):
    restore_pre_standards_cache_schema(connection)
    connection.executescript("""
        DROP INDEX idx_meet_source_display;
        DROP TABLE account_email_changes;
        DROP INDEX coach_bootstrap_identity;
        ALTER TABLE coach_accounts DROP COLUMN bootstrap_email;
        ALTER TABLE coach_accounts DROP COLUMN auth_revision;
        ALTER TABLE coach_accounts DROP COLUMN display_name;
        ALTER TABLE club_branding RENAME COLUMN theme_key TO accent_color;
        DELETE FROM schema_version WHERE version >= 38;
    """)
