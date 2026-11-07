from __future__ import annotations
from swimresults.shared.season_age_scope import assignment_sql, assignment_filter_sql
import sqlite3
from typing import Any
from swimresults.shared.championship_calendar import AgeGroupContext
from swimresults.shared.roster_scope import selected_roster_filter_sql
from datetime import date
from swimresults.shared.season import current_course_season
from swimresults.shared.result_flags import eligible_result_sql
from swimresults.shared.result_origin import manual_result_sql, official_result_sql


def fetch_relay_rows(
    connection: sqlite3.Connection,
    *,
    gender: str,
    age_group: str,
    distance: int,
    course_aliases: tuple[str, ...],
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, Any]]:
    current = current_course_season(date.today())
    active_sql, active_params = selected_roster_filter_sql(
        connection, "s.swimmer_id", season_id=current.season_id,
        course_type=current.course_type,
    )
    has_profiles = (
        connection.execute(
            """
        SELECT 1 FROM sqlite_temp_master
        WHERE name = 'swimmer_identity_profiles' AND type IN ('table', 'view')
        UNION ALL
        SELECT 1 FROM sqlite_master
        WHERE name = 'swimmer_identity_profiles' AND type IN ('table', 'view')
        LIMIT 1
        """
        ).fetchone()
        is not None
    )
    identity_join = (
        "LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id"
        if has_profiles
        else ""
    )
    birth_column = "p.birth_date" if has_profiles else "NULL"
    params: list[Any] = [gender, *active_params]
    age_sql = "1 = 1"
    if age_contexts:
        age_sql, age_params = assignment_filter_sql("s.swimmer_id", current.season_id, current.course_type,
                                                   tuple(c.age_group for c in age_contexts))
        params.extend(age_params)
    eligible_swimmers = {
        int(row["swimmer_id"]): dict(row)
        for row in connection.execute(
            f"""SELECT s.swimmer_id, s.name, s.swimmer_age, {birth_column} AS _birth_date,
                {assignment_sql("s.swimmer_id", current.season_id, current.course_type)} AS _season_assignment
            FROM swimmers s {identity_join}
            WHERE s.gender = ? AND s.last_error IS NULL
              AND {active_sql} AND {age_sql}""", params,
        )
    }
    if not eligible_swimmers or not course_aliases:
        return []
    ids = ",".join("?" for _ in eligible_swimmers)
    courses = ",".join("?" for _ in course_aliases)
    rows = [dict(row) for row in connection.execute(
        f"""WITH selected_results AS MATERIALIZED (
            SELECT r.swimmer_id, r.season_id, r.event_stroke,
                CASE WHEN r.event_course = 'M' THEN 'S' ELSE r.event_course END AS event_course,
                r.event_distance, r.time_seconds, r.time_text, r.meet_id,
                r.source_url, r.origin, r.updated_at
            FROM results r
            WHERE r.swimmer_id IN ({ids}) AND r.event_course IN ({courses})
              AND CAST(r.event_distance AS INTEGER) = ?
              AND r.event_stroke IN ('1', '2', '3', '4')
              AND COALESCE(r.num_legs, 1) = 1 AND r.time_seconds > 0
              AND {eligible_result_sql('r.flags')}
              AND ({official_result_sql('r.origin')} OR
                   ({manual_result_sql('r.origin')} AND r.season_id <= ?))
        ), selected_meets AS MATERIALIZED (
            SELECT swimmer_id, meet_id, meet_name, meet_date FROM swimmer_meets
            WHERE swimmer_id IN ({ids}) AND meet_id IN (
                SELECT meet_id FROM selected_results WHERE {official_result_sql('origin')}
            )
        ), ranked_manual AS (
            SELECT r.*, ROW_NUMBER() OVER (
                PARTITION BY swimmer_id, event_course, event_distance, event_stroke
                ORDER BY season_id DESC, updated_at DESC
            ) AS manual_rank
            FROM selected_results r WHERE {manual_result_sql('r.origin')}
        ), active_manual AS (
            SELECT manual.* FROM ranked_manual manual
            WHERE manual_rank = 1 AND NOT EXISTS (
                SELECT 1 FROM selected_results official
                WHERE official.swimmer_id = manual.swimmer_id
                  AND {official_result_sql('official.origin')}
                  AND official.season_id >= manual.season_id
                  AND official.event_course = manual.event_course
                  AND official.event_distance = manual.event_distance
                  AND official.event_stroke = manual.event_stroke
                  AND official.time_seconds <= manual.time_seconds
            )
        ), performances AS (
            SELECT r.swimmer_id, r.event_stroke, r.time_seconds, r.time_text,
                r.meet_id, r.source_url, m.meet_name, m.meet_date, 0 AS is_manual_pb
            FROM selected_results r
            LEFT JOIN selected_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE {official_result_sql('r.origin')}
            UNION ALL
            SELECT swimmer_id, event_stroke, time_seconds, time_text,
                NULL, NULL, NULL, NULL, 1 FROM active_manual
        ), ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY swimmer_id, event_stroke
                ORDER BY time_seconds, is_manual_pb, meet_date DESC, meet_id,
                         time_text, source_url
            ) AS performance_rank FROM performances
        )
        SELECT * FROM ranked WHERE performance_rank = 1 ORDER BY swimmer_id, event_stroke""",
        (*eligible_swimmers, *course_aliases, distance, current.season_id, *eligible_swimmers),
    )]
    keys = tuple(dict.fromkeys(
        (row["meet_id"], row["source_url"]) for row in rows if row["meet_id"] is not None
    ))
    titles = {}
    if keys:
        placeholders = ",".join("(?,?)" for _ in keys)
        titles = {
            (row["meet_id"], row["source_url"]): row["meet_name"]
            for row in connection.execute(
                f"""WITH wanted(meet_id, source_url) AS (VALUES {placeholders})
                SELECT mc.meet_id, mc.source_url, mc.meet_name FROM meet_display_contexts mc
                JOIN wanted w ON w.meet_id = mc.meet_id AND w.source_url = mc.source_url""",
                tuple(value for key in keys for value in key),
            )
        }
    for row in rows:
        row["meet_name"] = titles.get((row.pop("meet_id"), row.pop("source_url")), row["meet_name"])
        row.update(eligible_swimmers[int(row["swimmer_id"])])
    return rows
