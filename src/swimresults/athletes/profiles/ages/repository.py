from __future__ import annotations

import json
import sqlite3
from datetime import date

from swimresults.shared.ages import CurrentAge, SeasonAgeAssignment
from swimresults.shared.season import CourseSeason


def save_imported_age(
    connection: sqlite3.Connection, swimmer_id: int, age: int | None
) -> None:
    if age is not None and age >= 0:
        connection.execute(
            "UPDATE swimmers SET imported_age=? WHERE swimmer_id=?", (age, swimmer_id)
        )


def active_clubs(connection: sqlite3.Connection) -> list[tuple[int, str]]:
    return [
        (row["club_id"], row["slug"])
        for row in connection.execute(
            "SELECT club_id,slug FROM clubs WHERE retired_at IS NULL ORDER BY club_id"
        )
    ]


def completed_age_day(connection: sqlite3.Connection, club_id: int) -> str | None:
    row = connection.execute(
        "SELECT completed_on FROM club_age_refresh_state WHERE club_id=? AND singleton=1",
        (club_id,),
    ).fetchone()
    return row[0] if row else None


def due_age_rows(
    connection: sqlite3.Connection, club_id: int, on_date: date
) -> list[sqlite3.Row]:
    return connection.execute(
        """SELECT s.swimmer_id, s.imported_age, p.birth_date
        FROM club_athletes s LEFT JOIN athlete_profiles p USING(club_id,swimmer_id)
        WHERE s.club_id=? AND s.next_age_refresh_on <= ? ORDER BY s.next_age_refresh_on,s.swimmer_id""",
        (club_id, on_date.isoformat()),
    ).fetchall()


def save_current_age(
    connection: sqlite3.Connection, club_id: int, swimmer_id: int, value: CurrentAge
) -> None:
    connection.execute(
        """UPDATE club_athletes SET age_revision=age_revision+1,swimmer_age=?,age_source=?,age_calculated_on=?,next_age_refresh_on=?
        WHERE club_id=? AND swimmer_id=?""",
        (
            value.age,
            value.source,
            value.calculated_on.isoformat() if value.calculated_on else None,
            value.next_refresh_on.isoformat() if value.next_refresh_on else None,
            club_id,
            swimmer_id,
        ),
    )


def complete_age_day(
    connection: sqlite3.Connection, club_id: int, on_date: date
) -> None:
    connection.execute(
        """INSERT INTO club_age_refresh_state(club_id,singleton,completed_on) VALUES (?,1,?)
        ON CONFLICT(club_id,singleton) DO UPDATE SET completed_on=excluded.completed_on""",
        (club_id, on_date.isoformat()),
    )


def season_assignment_evidence(
    connection: sqlite3.Connection, swimmer_id: int, *, roster_id: int | None = None,
) -> list[sqlite3.Row]:
    return connection.execute(
        """SELECT a.team_roster_id,r.season_id,r.course_type,p.birth_date,m.eligibility_age,a.assignment_json
        FROM season_age_assignments a JOIN team_rosters r USING(team_roster_id)
        LEFT JOIN team_roster_members m USING(team_roster_id,swimmer_id)
        LEFT JOIN swimmer_identity_profiles p USING(swimmer_id)
        WHERE a.swimmer_id=? AND (? IS NULL OR a.team_roster_id=?)
        ORDER BY r.season_id,r.course_type""",
        (swimmer_id, roster_id, roster_id),
    ).fetchall()


def fetch_season_age_assignments(
    connection: sqlite3.Connection, keys: set[tuple[int, CourseSeason]],
) -> dict[tuple[int, CourseSeason], SeasonAgeAssignment]:
    if not keys:
        return {}
    wanted = [(swimmer_id, season.season_id, season.course_type) for swimmer_id, season in keys]
    rows = connection.execute(
        """SELECT a.swimmer_id, r.season_id, r.course_type, a.assignment_json
        FROM json_each(?) AS wanted
        JOIN team_rosters r ON r.roster_kind='seasonal'
            AND r.season_id=json_extract(wanted.value, '$[1]')
            AND r.course_type=json_extract(wanted.value, '$[2]')
        JOIN season_age_assignments a ON a.team_roster_id=r.team_roster_id
            AND a.swimmer_id=json_extract(wanted.value, '$[0]')""",
        (json.dumps(wanted),),
    )
    assignments = {}
    for swimmer_id, season_id, course_type, value in rows:
        try:
            assignments[swimmer_id, CourseSeason(season_id, course_type)] = (
                SeasonAgeAssignment.from_json(value)
            )
        except (TypeError, KeyError, ValueError):
            continue
    return assignments


def replace_season_assignment(
    connection: sqlite3.Connection,
    roster_id: int,
    swimmer_id: int,
    value: str,
    *,
    actor: str,
    reason: str,
    timestamp: str,
) -> None:
    from swimresults.admin.audit.repository import insert_audit_log

    previous = connection.execute(
        "SELECT assignment_json FROM season_age_assignments WHERE team_roster_id=? AND swimmer_id=?",
        (roster_id, swimmer_id),
    ).fetchone()[0]
    club = connection.execute(
        "SELECT slug FROM main.clubs WHERE club_id=(SELECT club_id FROM current_club)"
    ).fetchone()[0]
    connection.execute(
        """UPDATE season_age_assignments SET assignment_json=?,assigned_at=?,assigned_by=?
        WHERE team_roster_id=? AND swimmer_id=?""",
        (value, timestamp, actor, roster_id, swimmer_id),
    )
    insert_audit_log(
        connection,
        {
            "occurred_at": timestamp,
            "level": "info",
            "category": "action",
            "action": "ages.assignment_recalculated",
            "description": reason,
            "club_slug": club,
            "actor_type": "system",
            "actor_id": actor,
            "metadata_json": json.dumps(
                {
                    "roster_id": roster_id,
                    "swimmer_id": swimmer_id,
                    "before": json.loads(previous),
                    "after": json.loads(value),
                }
            ),
        },
    )


def roster_current_ages(
    connection: sqlite3.Connection,
    season_id: int,
    course_type: str,
    *,
    gender: str = "",
    age_group: str = "",
) -> list[dict]:
    from swimresults.shared.season_age_scope import assignment_filter_sql
    from swimresults.shared.season import current_course_season

    current = current_course_season(date.today())
    archive_sql = (
        """NOT EXISTS(SELECT 1 FROM team_roster_members am JOIN team_rosters ar USING(team_roster_id)
        WHERE am.swimmer_id=s.swimmer_id AND ar.roster_kind='archive')"""
        if (season_id, course_type) == (current.season_id, current.course_type)
        else "1=1"
    )
    group_sql, group_params = (
        assignment_filter_sql("s.swimmer_id", season_id, course_type, (age_group,))
        if age_group
        else ("1=1", [])
    )
    return [
        dict(row)
        for row in connection.execute(
            f"""SELECT s.swimmer_id,s.swimmer_age,s.age_source,s.age_calculated_on,
        s.next_age_refresh_on FROM swimmers s
        JOIN team_roster_members m USING(swimmer_id) JOIN team_rosters r USING(team_roster_id)
        WHERE r.roster_kind='seasonal' AND r.season_id=? AND r.course_type=? AND s.last_error IS NULL
        AND (?='' OR s.gender=?) AND {group_sql} AND {archive_sql}""",
            (season_id, course_type, gender, gender, *group_params),
        )
    ]
