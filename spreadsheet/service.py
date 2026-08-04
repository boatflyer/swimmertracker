from __future__ import annotations

import logging
import sqlite3
import time

from shared.constants import (
    FMC_TEAM_MEET_MIN_SWIMMERS,
    SPREADSHEET_COURSE,
    SPREADSHEET_COURSE_ALIASES,
    SPREADSHEET_COURSE_CODE,
    SPREADSHEET_COURSE_LABELS,
)
from shared.meet_filters import (
    include_manual_spreadsheet_meet,
    likely_fmc_team_meet,
    manual_spreadsheet_meet_filters,
)
from shared.time_utils import (
    age_group_for_age,
    illinois_age_label,
    season_label,
    standards_age_group_for_coach_band,
    standards_event_name,
)
from standards.service import (
    spreadsheet_cell_payload,
    spreadsheet_columns,
    spreadsheet_cut_rows,
    spreadsheet_standard_rows,
)

from .builder import build_athletes_payload, build_top_cut_rows
from .repository import fetch_spreadsheet_rows


logger = logging.getLogger(__name__)


def build_spreadsheet_payload(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
    age_groups: tuple[str, ...] = (),
    course: str = SPREADSHEET_COURSE_CODE,
) -> dict:
    started_at = time.perf_counter()
    season_id_value = int(season_id) if season_id else None
    requested_course = str(course or SPREADSHEET_COURSE_CODE).strip().upper()
    course_code = next(
        (
            code
            for code, label in SPREADSHEET_COURSE_LABELS.items()
            if requested_course in {code, label}
        ),
        None,
    )
    if course_code is None:
        raise ValueError("Choose a valid course.")
    course_label = SPREADSHEET_COURSE_LABELS.get(course_code, SPREADSHEET_COURSE)
    course_aliases = SPREADSHEET_COURSE_ALIASES.get(course_code, (course_code,))
    selected_age_groups = tuple(dict.fromkeys(age_groups or ((age_group,) if age_group else ())))
    standards_age_groups = tuple(
        dict.fromkeys(
            group
            for age_band in selected_age_groups
            if (group := standards_age_group_for_coach_band(age_band))
        )
    )
    columns = list(dict.fromkeys(
        event
        for standards_age_group in standards_age_groups
        for event in spreadsheet_columns(standards_age_group, gender, course=course_label)
    ))
    standard_rows: list[dict] = []
    for standards_age_group in standards_age_groups:
        rows = spreadsheet_standard_rows(standards_age_group, gender, columns, course=course_label)
        if len(standards_age_groups) > 1:
            rows = [{**row, "label": f"{row['label']} · {standards_age_group}"} for row in rows]
        standard_rows.extend(rows)
    payload: dict = {
        "filters": {
            "season_id": season_id_value,
            "season_label": season_label(season_id_value),
            "gender": gender,
            "age_group": selected_age_groups[0] if len(selected_age_groups) == 1 else "",
            "age_groups": list(selected_age_groups),
            "course": course_label,
            "course_code": course_code,
        },
        "columns": columns,
        "standard_rows": standard_rows,
        "top_cut_rows": [],
        "athletes": [],
    }
    if season_id_value is None or not gender or not selected_age_groups or not columns:
        return payload

    rows = fetch_spreadsheet_rows(
        connection,
        season_id=season_id_value,
        gender=gender,
        age_groups=selected_age_groups,
    )
    if not rows:
        return payload

    manual_filters = (
        manual_spreadsheet_meet_filters(season_id=season_id_value, age_group=selected_age_groups[0])
        if len(selected_age_groups) == 1 else ()
    )
    filtered_rows: list[dict] = []
    meet_swimmer_ids: dict[int, set[int]] = {}
    meet_meta: dict[int, dict] = {}

    for row in rows:
        if row.get("event_course") not in course_aliases:
            continue
        if manual_filters and not include_manual_spreadsheet_meet(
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
            if len(swimmer_ids) >= FMC_TEAM_MEET_MIN_SWIMMERS or likely_fmc_team_meet(meet_meta[meet_id].get("meet_name"))
        }
        if not allowed_meet_ids:
            allowed_meet_ids = set(meet_swimmer_ids.keys())

    payload["athletes"] = build_athletes_payload(
        filtered_rows=filtered_rows,
        allowed_meet_ids=allowed_meet_ids,
        columns=columns,
        gender=gender,
        age_group_for_age_fn=age_group_for_age,
        standards_event_name_fn=standards_event_name,
        spreadsheet_cell_payload_fn=spreadsheet_cell_payload,
        spreadsheet_course_codes=course_aliases,
    )

    payload["top_cut_rows"] = build_top_cut_rows(
        athletes=payload["athletes"],
        gender=gender,
        columns=columns,
        illinois_age_label_fn=illinois_age_label,
        spreadsheet_cut_rows_fn=lambda age, row_gender, row_columns: spreadsheet_cut_rows(
            age,
            row_gender,
            row_columns,
            course=course_label,
        ),
    )

    elapsed_ms = (time.perf_counter() - started_at) * 1000
    logger.info(
        "built spreadsheet payload season_id=%s gender=%s age_groups=%s course=%s athletes=%s columns=%s elapsed_ms=%.2f",
        season_id_value,
        gender,
        selected_age_groups,
        course_code,
        len(payload["athletes"]),
        len(columns),
        elapsed_ms,
    )
    return payload
