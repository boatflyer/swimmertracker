from __future__ import annotations

import sqlite3
from typing import Any

from shared.constants import FMC_TEAM_MEET_MIN_SWIMMERS, SPREADSHEET_COURSE, SPREADSHEET_COURSE_CODE
from shared.meet_filters import (
    include_manual_spreadsheet_meet,
    likely_fmc_team_meet,
    manual_spreadsheet_meet_filters,
)
from shared.time_utils import (
    age_group_for_age,
    compute_status,
    illinois_age_label,
    season_label,
    standards_event_name,
)
from spreadsheet.service import build_spreadsheet_payload as spreadsheet_build_spreadsheet_payload
from standards.service import (
    classify_illinois_qualifiers,
    classify_standard,
    spreadsheet_cell_payload,
    spreadsheet_columns,
    spreadsheet_cut_rows,
    spreadsheet_standard_rows,
)
from swimmers.service import (
    available_seasons as swimmers_available_seasons,
    fetch_swimmer_detail as swimmers_fetch_swimmer_detail,
    fetch_swimmer_summaries as swimmers_fetch_swimmer_summaries,
)


def available_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return swimmers_available_seasons(connection, season_label_fn=season_label)


def build_spreadsheet_payload(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
) -> dict[str, Any]:
    return spreadsheet_build_spreadsheet_payload(
        connection,
        season_id=season_id,
        gender=gender,
        age_group=age_group,
        spreadsheet_course=SPREADSHEET_COURSE,
        spreadsheet_course_code=SPREADSHEET_COURSE_CODE,
        fmc_team_meet_min_swimmers=FMC_TEAM_MEET_MIN_SWIMMERS,
        spreadsheet_columns_fn=spreadsheet_columns,
        spreadsheet_standard_rows_fn=spreadsheet_standard_rows,
        season_label_fn=season_label,
        manual_spreadsheet_meet_filters_fn=manual_spreadsheet_meet_filters,
        age_group_for_age_fn=age_group_for_age,
        include_manual_spreadsheet_meet_fn=include_manual_spreadsheet_meet,
        likely_fmc_team_meet_fn=likely_fmc_team_meet,
        standards_event_name_fn=standards_event_name,
        spreadsheet_cell_payload_fn=spreadsheet_cell_payload,
        illinois_age_label_fn=illinois_age_label,
        spreadsheet_cut_rows_fn=spreadsheet_cut_rows,
    )


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
) -> list[dict[str, Any]]:
    return swimmers_fetch_swimmer_summaries(
        connection,
        search=search,
        gender=gender,
        age_group=age_group,
        compute_status_fn=compute_status,
        age_group_for_age_fn=age_group_for_age,
    )


def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
) -> dict[str, Any] | None:
    return swimmers_fetch_swimmer_detail(
        connection,
        swimmer_id,
        event_search=event_search,
        course=course,
        season_id=season_id,
        pb_only=pb_only,
        compute_status_fn=compute_status,
        age_group_for_age_fn=age_group_for_age,
        classify_standard_fn=classify_standard,
        classify_illinois_qualifiers_fn=classify_illinois_qualifiers,
    )


__all__ = [
    "available_seasons",
    "build_spreadsheet_payload",
    "classify_illinois_qualifiers",
    "classify_standard",
    "fetch_swimmer_detail",
    "fetch_swimmer_summaries",
    "spreadsheet_cell_payload",
    "spreadsheet_cut_rows",
]
