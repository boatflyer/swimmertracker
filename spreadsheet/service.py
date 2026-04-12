from __future__ import annotations

import sqlite3
from typing import Any, Callable

from .builder import build_athletes_payload, build_top_cut_rows


def build_spreadsheet_payload(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
    spreadsheet_course: str,
    spreadsheet_course_code: str,
    fmc_team_meet_min_swimmers: int,
    spreadsheet_columns_fn: Callable[[str, str], list[str]],
    spreadsheet_standard_rows_fn: Callable[[str, str, list[str]], list[dict[str, Any]]],
    season_label_fn: Callable[[int | str | None], str],
    manual_spreadsheet_meet_filters_fn: Callable[..., tuple[dict[str, Any], ...]],
    age_group_for_age_fn: Callable[[int | None], str | None],
    include_manual_spreadsheet_meet_fn: Callable[..., bool],
    likely_fmc_team_meet_fn: Callable[[str | None], bool],
    standards_event_name_fn: Callable[[dict[str, Any]], str | None],
    spreadsheet_cell_payload_fn: Callable[[dict[str, Any], str], dict[str, Any]],
    illinois_age_label_fn: Callable[[int | None], str | None],
    spreadsheet_cut_rows_fn: Callable[[int | None, str, list[str]], list[dict[str, Any]]],
) -> dict[str, Any]:
    season_id_value = int(season_id) if season_id else None
    columns = spreadsheet_columns_fn(age_group, gender)
    payload: dict[str, Any] = {
        "filters": {
            "season_id": season_id_value,
            "season_label": season_label_fn(season_id_value),
            "gender": gender,
            "age_group": age_group,
            "course": spreadsheet_course,
        },
        "columns": columns,
        "standard_rows": spreadsheet_standard_rows_fn(age_group, gender, columns),
        "top_cut_rows": [],
        "athletes": [],
    }
    if season_id_value is None or not gender or not age_group or not columns:
        return payload

    rows = [
        dict(row)
        for row in connection.execute(
            """
            SELECT
                s.name,
                s.gender,
                s.swimmer_age AS current_swimmer_age,
                s.last_error,
                r.swimmer_id,
                r.season_id,
                r.swimmer_age,
                r.event_age,
                r.time_text,
                r.time_seconds,
                r.event_distance,
                r.event_stroke,
                r.event_course,
                r.event_name,
                r.meet_id,
                m.meet_name,
                m.meet_date
            FROM results r
            JOIN swimmers s ON s.swimmer_id = r.swimmer_id
            LEFT JOIN swimmer_meets m ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
            WHERE r.season_id = ?
              AND s.gender = ?
            ORDER BY
                r.swimmer_id ASC,
                m.meet_date ASC,
                m.meet_id ASC,
                r.time_seconds ASC
            """,
            (season_id_value, gender),
        ).fetchall()
    ]
    if not rows:
        return payload

    manual_filters = manual_spreadsheet_meet_filters_fn(season_id=season_id_value, age_group=age_group)
    filtered_rows: list[dict[str, Any]] = []
    meet_swimmer_ids: dict[int, set[int]] = {}
    meet_meta: dict[int, dict[str, Any]] = {}

    for row in rows:
        current_age_group = age_group_for_age_fn(row.get("current_swimmer_age"))
        if row.get("last_error") or current_age_group != age_group:
            continue
        if manual_filters and not include_manual_spreadsheet_meet_fn(
            filters=manual_filters,
            meet_name=row.get("meet_name"),
            meet_date=row.get("meet_date"),
        ):
            continue

        filtered_rows.append(row)
        meet_id = row["meet_id"]
        meet_swimmer_ids.setdefault(meet_id, set()).add(row["swimmer_id"])
        meet_meta.setdefault(
            meet_id,
            {
                "meet_name": row.get("meet_name"),
                "meet_date": row.get("meet_date"),
            },
        )

    if not filtered_rows:
        return payload

    if manual_filters:
        allowed_meet_ids = set(meet_swimmer_ids.keys())
    else:
        allowed_meet_ids = {
            meet_id
            for meet_id, swimmer_ids in meet_swimmer_ids.items()
            if len(swimmer_ids) >= fmc_team_meet_min_swimmers or likely_fmc_team_meet_fn(meet_meta[meet_id].get("meet_name"))
        }
        if not allowed_meet_ids:
            allowed_meet_ids = set(meet_swimmer_ids.keys())

    payload["athletes"] = build_athletes_payload(
        filtered_rows=filtered_rows,
        allowed_meet_ids=allowed_meet_ids,
        columns=columns,
        gender=gender,
        age_group_for_age_fn=age_group_for_age_fn,
        standards_event_name_fn=standards_event_name_fn,
        spreadsheet_cell_payload_fn=spreadsheet_cell_payload_fn,
        spreadsheet_course_code=spreadsheet_course_code,
    )

    payload["top_cut_rows"] = build_top_cut_rows(
        athletes=payload["athletes"],
        gender=gender,
        columns=columns,
        illinois_age_label_fn=illinois_age_label_fn,
        spreadsheet_cut_rows_fn=spreadsheet_cut_rows_fn,
    )
    return payload
