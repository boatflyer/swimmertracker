from __future__ import annotations
from swimresults.shared.season_age_scope import assignment_sql, assignment_filter_sql

import sqlite3

from swimresults.shared.championship_calendar import AgeGroupContext, contexts_for_age_groups
from swimresults.shared.roster_scope import active_swimmer_filter_sql
from swimresults.shared.season import meet_course_type_for_date_sql
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import manual_result_sql, official_result_sql


def fetch_spreadsheet_season_courses(
    connection: sqlite3.Connection,
    *,
    allowed_season_id: int | None = None,
) -> list[dict[str, object]]:
    season_sql = " AND season_id = ?" if allowed_season_id is not None else ""
    season_params = (allowed_season_id,) if allowed_season_id is not None else ()
    planned_type = meet_course_type_for_date_sql("start_date", "course")
    pairs = {
        (int(row[0]), str(row[1]))
        for row in connection.execute(
            f"""SELECT season_id,
                CASE WHEN course IN ('M','S') THEN 'S' ELSE course END
            FROM planned_meets
            WHERE season_id IS NOT NULL AND course IN ('Y','M','S','L')
              AND status != 'cancelled'
              AND ({planned_type}) = CASE WHEN course='L' THEN 'long' ELSE 'short' END
              {season_sql}
            UNION
            SELECT season_id, CASE course_type WHEN 'short' THEN 'Y' ELSE 'L' END
            FROM team_rosters
            WHERE roster_kind='seasonal' AND season_id IS NOT NULL
              AND course_type IN ('short','long') {season_sql}""",
            (*season_params, *season_params),
        )
    }
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    swimmer_ids = tuple(int(row[0]) for row in connection.execute(
        f"SELECT s.swimmer_id FROM swimmers s WHERE s.last_error IS NULL AND {active_sql}",
        tuple(active_params),
    ))
    if swimmer_ids:
        placeholders = ",".join("?" for _ in swimmer_ids)
        known_pairs = tuple(sorted(pairs))
        known_sql = ""
        known_params = ()
        if known_pairs:
            pair_placeholders = ",".join("(?,?)" for _ in known_pairs)
            known_sql = f"""AND (r.season_id,
                CASE WHEN r.event_course IN ('M','S') THEN 'S' ELSE r.event_course END)
                NOT IN (VALUES {pair_placeholders})"""
            known_params = tuple(value for pair in known_pairs for value in pair)
        candidates = connection.execute(
            f"""SELECT DISTINCT r.season_id,
                CASE WHEN r.event_course IN ('M','S') THEN 'S' ELSE r.event_course END
            FROM results r
            WHERE r.swimmer_id IN ({placeholders}) AND r.season_id IS NOT NULL
              AND r.event_course IN ('Y','M','S','L')
              AND {official_result_sql('r.origin')} {season_sql} {known_sql}""",
            (*swimmer_ids, *season_params, *known_params),
        ).fetchall()
        for season_id, course in candidates:
            aliases = ("M", "S") if course == "S" else (course,)
            course_placeholders = ",".join("?" for _ in aliases)
            result_type = meet_course_type_for_date_sql("m.meet_date", "r.event_course")
            row = connection.execute(
                f"""SELECT 1 FROM results r
                WHERE r.swimmer_id IN ({placeholders}) AND r.season_id=?
                  AND r.event_course IN ({course_placeholders})
                  AND {eligible_result_sql('r.flags')}
                  AND {official_result_sql('r.origin')}
                  AND COALESCE((
                      SELECT MAX(({result_type}) = ?)
                      FROM swimmer_meets m
                      WHERE m.swimmer_id=r.swimmer_id AND m.meet_id=r.meet_id
                  ), 1) = 1
                LIMIT 1""",
                (*swimmer_ids, season_id, *aliases, "long" if course == "L" else "short"),
            ).fetchone()
            if row is not None:
                pairs.add((int(season_id), str(course)))
    return [
        {"season_id": season_id, "course_code": course}
        for season_id, course in sorted(pairs, key=lambda pair: (-pair[0], {"Y": 0, "S": 1, "L": 2}[pair[1]]))
    ]


def _resolve_display_titles(
    connection: sqlite3.Connection,
    rows: list[dict[str, object]],
    *,
    include_planned_id: bool = False,
) -> list[dict[str, object]]:
    keys = tuple(dict.fromkeys(
        (row["meet_id"], row["_display_source_url"])
        for row in rows if row.get("meet_id") is not None
    ))
    contexts = {}
    if keys:
        placeholders = ",".join("(?,?)" for _ in keys)
        contexts = {
            (row["meet_id"], row["source_url"]): dict(row)
            for row in connection.execute(
                f"""WITH wanted(meet_id,source_url) AS (VALUES {placeholders})
                SELECT mc.* FROM meet_display_contexts mc
                JOIN wanted w ON w.meet_id=mc.meet_id AND w.source_url=mc.source_url""",
                tuple(value for key in keys for value in key),
            )
        }
    for row in rows:
        context = contexts.get((row["meet_id"], row.pop("_display_source_url")), {})
        if context.get("meet_name") is not None:
            row["meet_name"] = context["meet_name"]
        if include_planned_id:
            row["planned_meet_id"] = context.get("planned_meet_id")
    return rows


def fetch_spreadsheet_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    course_aliases: tuple[str, ...],
    swimmer_ids: tuple[int, ...],
) -> list[dict[str, object]]:
    if not swimmer_ids:
        return []
    ids = ",".join("?" for _ in swimmer_ids)
    courses = ",".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""WITH selected_results AS MATERIALIZED (
            SELECT r.swimmer_id, r.season_id, r.swimmer_age, r.event_age,
                r.time_text, r.time_seconds, r.event_distance, r.event_stroke,
                r.event_course, r.event_name, r.round_name, r.meet_id,
                r.source_url AS _display_source_url
            FROM results r
            WHERE r.swimmer_id IN ({ids}) AND r.season_id=?
              AND r.event_course IN ({courses})
              AND {eligible_result_sql('r.flags')}
              AND {official_result_sql('r.origin')}
        ), selected_meets AS MATERIALIZED (
            SELECT swimmer_id,meet_id,meet_name,meet_date FROM swimmer_meets
            WHERE swimmer_id IN ({ids}) AND meet_id IN (SELECT meet_id FROM selected_results)
        )
        SELECT r.*, m.meet_name, m.meet_name AS source_meet_name, m.meet_date
        FROM selected_results r
        LEFT JOIN selected_meets m ON m.swimmer_id=r.swimmer_id AND m.meet_id=r.meet_id
        WHERE ({meet_course_type_for_date_sql('m.meet_date', 'r.event_course')})=?
        ORDER BY r.swimmer_id, m.meet_date, m.meet_id, r.time_seconds""",
        (*swimmer_ids, season_id, *course_aliases, *swimmer_ids, course_type),
    ).fetchall()
    return _resolve_display_titles(connection, [dict(row) for row in rows], include_planned_id=True)


def fetch_previous_best_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_aliases: tuple[str, ...],
    swimmer_ids: tuple[int, ...],
) -> list[dict[str, object]]:
    if not swimmer_ids:
        return []
    ids = ",".join("?" for _ in swimmer_ids)
    courses = ",".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""WITH selected_results AS MATERIALIZED (
            SELECT r.swimmer_id, r.season_id, r.swimmer_age, r.event_age,
                r.time_text, r.time_seconds, r.event_distance, r.event_stroke,
                r.event_course, r.event_name, r.round_name, r.meet_id,
                r.source_url AS _display_source_url, r.origin, r.flags, r.updated_at
            FROM results r
            WHERE r.swimmer_id IN ({ids}) AND r.season_id < ?
              AND r.event_course IN ({courses})
        ), selected_meets AS MATERIALIZED (
            SELECT swimmer_id,meet_id,meet_name,meet_date FROM swimmer_meets
            WHERE swimmer_id IN ({ids}) AND meet_id IN (
                SELECT meet_id FROM selected_results WHERE season_id=? AND {official_result_sql('origin')}
            )
        ), official_candidates AS (
            SELECT r.swimmer_id, r.season_id, r.swimmer_age, r.event_age,
                r.time_text, r.time_seconds, r.event_distance, r.event_stroke,
                CASE WHEN r.event_course='M' THEN 'S' ELSE r.event_course END AS event_course,
                r.event_name, r.round_name, r.meet_id, r._display_source_url,
                m.meet_name, m.meet_name AS source_meet_name, m.meet_date, 0 AS is_manual_pb
            FROM selected_results r
            LEFT JOIN selected_meets m ON m.swimmer_id=r.swimmer_id AND m.meet_id=r.meet_id
            WHERE r.season_id=? AND r.time_seconds IS NOT NULL AND r.time_seconds > 0
              AND {eligible_result_sql('r.flags')} AND {official_result_sql('r.origin')}
        ), ranked_manual AS (
            SELECT manual.*, ROW_NUMBER() OVER (
                PARTITION BY manual.swimmer_id, manual.event_course, manual.event_distance, manual.event_stroke
                ORDER BY manual.season_id DESC, manual.updated_at DESC
            ) AS manual_rank
            FROM selected_results manual WHERE {manual_result_sql('manual.origin')}
        ), active_manual AS (
            SELECT manual.* FROM ranked_manual manual WHERE manual_rank=1
              AND NOT EXISTS (
                SELECT 1 FROM selected_results official
                WHERE official.swimmer_id=manual.swimmer_id
                  AND {official_result_sql('official.origin')}
                  AND official.season_id >= manual.season_id
                  AND CASE WHEN official.event_course='M' THEN 'S' ELSE official.event_course END=manual.event_course
                  AND official.event_distance=manual.event_distance AND official.event_stroke=manual.event_stroke
                  AND official.time_seconds > 0 AND official.time_seconds <= manual.time_seconds
                  AND {eligible_result_sql('official.flags')}
              )
        ), candidates AS (
            SELECT * FROM official_candidates
            UNION ALL
            SELECT swimmer_id, season_id, swimmer_age, event_age,
                time_text, time_seconds, event_distance, event_stroke,
                event_course, event_name, round_name, meet_id, _display_source_url,
                NULL, NULL, NULL, 1
            FROM active_manual
        ), ranked AS (
            SELECT candidates.*, ROW_NUMBER() OVER (
                PARTITION BY swimmer_id, event_course, event_distance, event_stroke
                ORDER BY time_seconds, is_manual_pb, season_id DESC, meet_id, round_name
            ) AS result_rank FROM candidates
        )
        SELECT * FROM ranked WHERE result_rank=1
        ORDER BY swimmer_id,event_distance,event_stroke""",
        (*swimmer_ids, season_id, *course_aliases, *swimmer_ids, season_id - 1, season_id - 1),
    ).fetchall()
    return _resolve_display_titles(connection, [dict(row) for row in rows])


def fetch_spreadsheet_roster_rows(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    gender: str,
    age_groups: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, object]]:
    params: list[object] = [gender, gender]
    active_sql, active_params = active_swimmer_filter_sql(
        connection,
        "swimmers.swimmer_id",
        season_id=season_id,
        course_type=course_type,
    )
    selected_contexts = age_contexts or (
        contexts_for_age_groups(age_groups) if age_groups else ()
    )
    query = f"""
        SELECT swimmers.swimmer_id, swimmers.name, swimmers.gender,
               swimmers.swimmer_age AS current_swimmer_age,
               p.birth_date AS _birth_date,
               {assignment_sql("swimmers.swimmer_id", season_id, course_type)} AS _season_assignment
        FROM swimmers
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = swimmers.swimmer_id
        WHERE (? = '' OR swimmers.gender = ?)
          AND swimmers.last_error IS NULL
          AND {active_sql}
    """
    params.extend(active_params)
    if selected_contexts:
        age_sql, age_params = assignment_filter_sql("swimmers.swimmer_id", season_id, course_type,
                                                   tuple(c.age_group for c in selected_contexts))
        query += f" AND {age_sql}"
        params.extend(age_params)
    query += " ORDER BY swimmers.name COLLATE NOCASE"
    return [dict(row) for row in connection.execute(query, tuple(params)).fetchall()]


def fetch_spreadsheet_planned_meets(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_type: str,
    course_aliases: tuple[str, ...],
) -> list[dict[str, object]]:
    placeholders = ", ".join("?" for _ in course_aliases)
    rows = connection.execute(
        f"""
        SELECT planned_meet_id, name AS meet_name, start_date AS meet_date, end_date, venue, course, status
        FROM planned_meets
        WHERE season_id = ?
          AND course IN ({placeholders})
          AND ({meet_course_type_for_date_sql("start_date", "course")}) = ?
          AND status != 'cancelled'
        ORDER BY start_date, name COLLATE NOCASE
        """,
        (season_id, *course_aliases, course_type),
    ).fetchall()
    return [dict(row) for row in rows]


def fetch_spreadsheet_planned_entries(
    connection: sqlite3.Connection,
    *,
    planned_meet_ids: tuple[int, ...],
    swimmer_ids: tuple[int, ...],
) -> list[dict[str, object]]:
    if not planned_meet_ids or not swimmer_ids:
        return []
    placeholders = ", ".join("?" for _ in planned_meet_ids)
    swimmer_placeholders = ",".join("?" for _ in swimmer_ids)
    rows = connection.execute(
        f"""
        SELECT planned_meet_id, swimmer_id, event_key, entry_status
        FROM planned_meet_entries
        WHERE planned_meet_id IN ({placeholders})
          AND swimmer_id IN ({swimmer_placeholders})
          AND entry_status = 'entered'
          AND NOT EXISTS (
              SELECT 1
              FROM team_roster_members archive_member
              JOIN team_rosters archive_roster
                ON archive_roster.team_roster_id = archive_member.team_roster_id
              WHERE archive_roster.roster_kind = 'archive'
                AND archive_member.swimmer_id = planned_meet_entries.swimmer_id
          )
        ORDER BY planned_meet_id, swimmer_id, event_key
        """,
        (*planned_meet_ids, *swimmer_ids),
    ).fetchall()
    return [dict(row) for row in rows]
