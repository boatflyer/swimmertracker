from __future__ import annotations

import logging
import sqlite3
import time

from swimresults.shared.championship_calendar import (
    contexts_for_age_groups,
    group_metadata,
    standards_age_for_contexts,
)
from swimresults.shared.constants import (
    AGE_GROUPS,
    SPREADSHEET_COURSE,
    SPREADSHEET_COURSE_ALIASES,
    SPREADSHEET_COURSE_CODE,
    SPREADSHEET_COURSE_LABELS,
)
from swimresults.shared.season import (
    is_course_season_available,
    roster_season_label,
)
from swimresults.shared.time_utils import (
    age_group_for_age,
    illinois_age_label,
    standards_age_group_for_coach_band,
    standards_event_name,
)
from swimresults.results.standards.service import (
    spreadsheet_cell_payload,
    spreadsheet_columns,
    spreadsheet_cut_rows,
    spreadsheet_standard_rows,
    custom_standard_rows,
)

from swimresults.results.groups.builder import (
    build_athletes_payload,
    build_top_cut_rows,
    filter_meets_for_group_participation,
)
from swimresults.results.groups.repository import (
    fetch_spreadsheet_planned_entries,
    fetch_spreadsheet_planned_meets,
    fetch_previous_best_rows,
    fetch_spreadsheet_roster_rows,
    fetch_spreadsheet_rows,
)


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
    if gender not in {"", "M", "F"}:
        raise ValueError("Choose a valid gender.")
    selected_genders = (gender,) if gender else ("M", "F")
    season_id_value = int(season_id) if season_id else None
    requested_course = str(course or SPREADSHEET_COURSE_CODE).strip().upper()
    requested_course = {"M": "S"}.get(requested_course, requested_course)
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
    if season_id_value is not None and not is_course_season_available(
        season_id_value, course_code
    ):
        raise ValueError("That course season is not available yet.")
    course_label = SPREADSHEET_COURSE_LABELS.get(course_code, SPREADSHEET_COURSE)
    course_aliases = SPREADSHEET_COURSE_ALIASES.get(course_code, (course_code,))
    roster_course_type = "long" if course_code == "L" else "short"
    requested_age_groups = tuple(
        dict.fromkeys(age_groups or ((age_group,) if age_group else ()))
    )
    selected_age_groups = tuple(
        group for group in AGE_GROUPS if group in requested_age_groups
    ) + tuple(group for group in requested_age_groups if group not in AGE_GROUPS)
    cycle_year = 1996 + season_id_value + 1 if season_id_value is not None else None
    age_contexts = contexts_for_age_groups(
        selected_age_groups,
        course=course_code,
        cycle_year=cycle_year,
    )
    standards_age_groups = tuple(
        dict.fromkeys(
            group
            for age_band in selected_age_groups
            if (group := standards_age_group_for_coach_band(age_band))
        )
    )
    column_age_groups = standards_age_groups
    if ">18" in selected_age_groups and "17-18" not in column_age_groups:
        column_age_groups = (*column_age_groups, "17-18")
    columns = list(
        dict.fromkeys(
            event
            for standards_age_group in column_age_groups
            for row_gender in selected_genders
            for event in spreadsheet_columns(
                standards_age_group, row_gender, course=course_label
            )
        )
    )
    standard_rows: list[dict] = []
    for standards_age_group in standards_age_groups:
        for row_gender in selected_genders:
            rows = spreadsheet_standard_rows(
                standards_age_group, row_gender, columns, course=course_label
            )
            labels = []
            if not gender:
                labels.append("Male" if row_gender == "M" else "Female")
            if len(standards_age_groups) > 1:
                labels.append(standards_age_group)
            if labels:
                rows = [
                    {**row, "label": " · ".join([row["label"], *labels])}
                    for row in rows
                ]
            standard_rows.extend(rows)
    for row_gender in selected_genders:
        custom_rows = custom_standard_rows(selected_age_groups, row_gender, columns, course_label)
        if not gender:
            custom_rows = [{**row, "label": f"{row['label']} · {'Male' if row_gender == 'M' else 'Female'}"} for row in custom_rows]
        standard_rows.extend(custom_rows)
    payload: dict = {
        "filters": {
            "season_id": season_id_value,
            "season_label": roster_season_label(season_id_value, course_code),
            "previous_season_id": season_id_value - 1
            if season_id_value is not None
            else None,
            "previous_season_label": (
                roster_season_label(season_id_value - 1, course_code)
                if season_id_value is not None
                else ""
            ),
            "gender": gender,
            "age_group": selected_age_groups[0]
            if len(selected_age_groups) == 1
            else "",
            "age_groups": list(selected_age_groups),
            "course": course_label,
            "course_code": course_code,
        },
        "columns": columns,
        "standard_rows": standard_rows,
        "top_cut_rows": [],
        "athletes": [],
    }
    if season_id_value is None or not selected_age_groups or not columns:
        return payload

    rows = fetch_spreadsheet_rows(
        connection,
        season_id=season_id_value,
        course_type=roster_course_type,
        gender=gender,
        age_groups=selected_age_groups,
        course_aliases=course_aliases,
        age_contexts=age_contexts,
    )
    previous_best_rows = fetch_previous_best_rows(
        connection,
        season_id=season_id_value,
        course_type=roster_course_type,
        gender=gender,
        age_groups=selected_age_groups,
        course_aliases=course_aliases,
        age_contexts=age_contexts,
    )
    roster_rows = fetch_spreadsheet_roster_rows(
        connection,
        season_id=season_id_value,
        course_type=roster_course_type,
        gender=gender,
        age_groups=selected_age_groups,
        age_contexts=age_contexts,
    )
    for row in (*rows, *previous_best_rows, *roster_rows):
        metadata = group_metadata(
            row.get("_birth_date"), row.get("current_swimmer_age"), age_contexts
        )
        row.update(metadata)
        effective_age = standards_age_for_contexts(
            row.get("_birth_date"),
            row.get("current_swimmer_age"),
            age_contexts,
        )
        if effective_age is not None:
            row["current_swimmer_age"] = effective_age
        row.pop("_birth_date", None)
    planned_meets = fetch_spreadsheet_planned_meets(
        connection,
        season_id=season_id_value,
        course_type=roster_course_type,
        course_aliases=course_aliases,
    )
    planned_meet_ids = tuple(int(row["planned_meet_id"]) for row in planned_meets)
    planned_entries = fetch_spreadsheet_planned_entries(
        connection,
        planned_meet_ids=planned_meet_ids,
    )

    payload["athletes"] = filter_meets_for_group_participation(
        build_athletes_payload(
            result_rows=rows,
            previous_best_rows=previous_best_rows,
            roster_rows=roster_rows,
            planned_meets=planned_meets,
            planned_entries=planned_entries,
            columns=columns,
            gender=gender,
            age_group_for_age_fn=age_group_for_age,
            standards_event_name_fn=standards_event_name,
            spreadsheet_cell_payload_fn=spreadsheet_cell_payload,
        )
    )

    payload["top_cut_rows"] = build_top_cut_rows(
        athletes=payload["athletes"],
        gender=gender,
        columns=columns,
        illinois_age_label_fn=illinois_age_label,
        spreadsheet_cut_rows_fn=lambda age, row_gender, row_columns: (
            spreadsheet_cut_rows(
                age,
                row_gender,
                row_columns,
                course=course_label,
            )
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
