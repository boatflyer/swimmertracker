from __future__ import annotations

import sqlite3
from typing import Any

from shared.championship_calendar import AgeGroupContext
from shared.time_utils import (
    age_group_for_age,
    coach_age_band_for_age,
    compute_status,
    season_label,
)
from spreadsheet.service import build_spreadsheet_payload
from standards.service import (
    classify_illinois_qualifiers,
    classify_standard,
    spreadsheet_cell_payload,
    spreadsheet_cut_rows,
)
from swimmers.service import (
    available_seasons as swimmers_available_seasons,
    fetch_swimmer_detail as swimmers_fetch_swimmer_detail,
    fetch_swimmer_summaries as swimmers_fetch_swimmer_summaries,
)


def available_seasons(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    return swimmers_available_seasons(connection, season_label_fn=season_label)


def fetch_swimmer_summaries(
    connection: sqlite3.Connection,
    *,
    search: str = "",
    gender: str = "",
    age_group: str = "",
    age_groups: tuple[str, ...] = (),
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> list[dict[str, Any]]:
    return swimmers_fetch_swimmer_summaries(
        connection,
        search=search,
        gender=gender,
        age_group=age_group,
        age_groups=age_groups,
        age_contexts=age_contexts,
        compute_status_fn=compute_status,
        age_group_for_age_fn=coach_age_band_for_age,
    )


def fetch_swimmer_detail(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_search: str = "",
    course: str = "",
    season_id: str = "",
    pb_only: bool = False,
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> dict[str, Any] | None:
    return swimmers_fetch_swimmer_detail(
        connection,
        swimmer_id,
        event_search=event_search,
        course=course,
        season_id=season_id,
        pb_only=pb_only,
        age_contexts=age_contexts,
        compute_status_fn=compute_status,
        age_group_for_age_fn=coach_age_band_for_age,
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
