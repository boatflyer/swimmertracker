from __future__ import annotations
from swimresults.results.standards.cache import StandardsSnapshot, with_standards_connection
from swimresults.results.standards.history import add_historical_swim_contexts
from swimresults.shared.ages import assignment_metadata
from swimresults.shared.season_age_scope import assignment_allows
from swimresults.shared.championship_calendar import AgeContextResolver

import logging
import sqlite3
import time
from dataclasses import dataclass, field

from swimresults.shared.championship_calendar import AgeGroupContext, contexts_for_age_groups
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
from swimresults.shared.time_utils import age_group_for_age, illinois_age_label, standards_age_group_for_coach_band, standards_event_name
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


@dataclass(frozen=True)
class GroupTimesSelection:
    season_id: int | None
    roster_course_type: str
    course_code: str
    course_label: str
    course_aliases: tuple[str, ...]
    gender: str
    age_groups: tuple[str, ...]
    age_contexts: tuple[AgeGroupContext, ...]
    standards_age_groups: tuple[str, ...]
    columns: tuple[str, ...]
    swimmer_ids: tuple[int, ...]
    roster_rows: tuple[dict[str, object], ...]
    standards: StandardsSnapshot | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class GroupTimesData:
    selection: GroupTimesSelection
    rows: tuple[dict[str, object], ...] = ()
    previous_best_rows: tuple[dict[str, object], ...] = ()
    roster_rows: tuple[dict[str, object], ...] = ()
    planned_meets: tuple[dict[str, object], ...] = ()
    planned_entries: tuple[dict[str, object], ...] = ()
    age_resolver: AgeContextResolver = field(default_factory=AgeContextResolver, compare=False)


@with_standards_connection
def normalize_group_times_selection(connection, *, season_id="", gender="", age_group="", age_groups=(), course=SPREADSHEET_COURSE_CODE, roster_rows=None):
    from swimresults.shared.standard_applicability import standards_for_season

    try:
        selected_season = int(season_id) if season_id != "" else None
    except (TypeError, ValueError):
        selected_season = None
    with standards_for_season(selected_season):
        return _normalize_group_times_selection(connection, season_id=season_id, gender=gender, age_group=age_group,
            age_groups=age_groups, course=course, roster_rows=roster_rows)


def _normalize_group_times_selection(
    connection: sqlite3.Connection,
    *,
    season_id: str = "",
    gender: str = "",
    age_group: str = "",
    age_groups: tuple[str, ...] = (),
    course: str = SPREADSHEET_COURSE_CODE,
    roster_rows: tuple[dict[str, object], ...] | None = None,
) -> GroupTimesSelection:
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
    selected_roster = ()
    if season_id_value is not None and selected_age_groups and columns:
        if roster_rows is None:
            selected_roster = tuple(fetch_spreadsheet_roster_rows(
                connection, season_id=season_id_value, course_type=roster_course_type,
                gender=gender, age_groups=selected_age_groups, age_contexts=age_contexts,
            ))
        else:
            selected_roster = tuple(
                row for row in roster_rows
                if (not gender or row["gender"] == gender)
                and assignment_allows(row.get("_season_assignment"), selected_age_groups)
            )
    from swimresults.results.standards.cache import request_collection
    standards = request_collection() if columns else None
    return GroupTimesSelection(
        season_id=season_id_value, roster_course_type=roster_course_type,
        course_code=course_code, course_label=course_label, course_aliases=course_aliases,
        gender=gender, age_groups=selected_age_groups, age_contexts=age_contexts,
        standards_age_groups=standards_age_groups, columns=tuple(columns),
        swimmer_ids=tuple(int(row["swimmer_id"]) for row in selected_roster),
        roster_rows=selected_roster, standards=standards,
    )


def load_group_times_data(
    connection: sqlite3.Connection, selection: GroupTimesSelection,
) -> GroupTimesData:
    if not selection.swimmer_ids:
        return GroupTimesData(selection)
    rows = fetch_spreadsheet_rows(
        connection, season_id=selection.season_id, course_type=selection.roster_course_type,
        course_aliases=selection.course_aliases, swimmer_ids=selection.swimmer_ids,
    )
    previous_best_rows = fetch_previous_best_rows(
        connection, season_id=selection.season_id, course_aliases=selection.course_aliases,
        swimmer_ids=selection.swimmer_ids,
    )
    add_historical_swim_contexts(
        connection, (*rows, *previous_best_rows),
        {row["swimmer_id"]: row.get("_birth_date") for row in selection.roster_rows},
    )
    planned_meets = fetch_spreadsheet_planned_meets(
        connection, season_id=selection.season_id, course_type=selection.roster_course_type,
        course_aliases=selection.course_aliases,
    )
    planned_entries = fetch_spreadsheet_planned_entries(
        connection, planned_meet_ids=tuple(int(row["planned_meet_id"]) for row in planned_meets),
        swimmer_ids=selection.swimmer_ids,
    )
    return GroupTimesData(
        selection=selection,
        rows=tuple(rows),
        previous_best_rows=tuple(previous_best_rows),
        roster_rows=selection.roster_rows,
        planned_meets=tuple(planned_meets),
        planned_entries=tuple(planned_entries),
    )


def project_group_times_payload(data: GroupTimesData, selection: GroupTimesSelection) -> dict:
    from swimresults.shared.standard_applicability import standards_for_season

    from swimresults.results.standards.cache import standards_collection
    with standards_collection(selection.standards), standards_for_season(selection.season_id):
        return _project_group_times_payload(data, selection)


def _project_group_times_payload(data: GroupTimesData, selection: GroupTimesSelection) -> dict:
    if (selection.season_id, selection.course_code) != (
        data.selection.season_id, data.selection.course_code,
    ):
        raise ValueError("Choose the loaded course season.")
    if not set(selection.swimmer_ids).issubset(data.selection.swimmer_ids):
        raise ValueError("Choose swimmers within the loaded selection.")
    season_id_value = selection.season_id
    course_code, course_label = selection.course_code, selection.course_label
    gender = selection.gender
    selected_genders = (gender,) if gender else ("M", "F")
    selected_age_groups = selection.age_groups
    age_contexts = selection.age_contexts
    standards_age_groups = selection.standards_age_groups
    columns = list(selection.columns)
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

    selected_ids = set(selection.swimmer_ids)
    roster_lookup = {row["swimmer_id"]: row for row in data.roster_rows}
    rows = [
        {**roster_lookup[row["swimmer_id"]], "last_error": None, **row}
        for row in data.rows if row["swimmer_id"] in selected_ids
    ]
    previous_best_rows = [
        {**roster_lookup[row["swimmer_id"]], "last_error": None, **row}
        for row in data.previous_best_rows if row["swimmer_id"] in selected_ids
    ]
    roster_rows = [dict(row) for row in data.roster_rows if row["swimmer_id"] in selected_ids]
    planned_meets = data.planned_meets
    planned_entries = data.planned_entries
    age_projections = {}
    for row in roster_rows:
        resolved = data.age_resolver.resolve(row.get("_birth_date"), row.get("current_swimmer_age"), age_contexts)
        metadata = assignment_metadata(row.get("_season_assignment"), selection.age_groups)
        effective_age = resolved.standards_age
        if effective_age is not None:
            metadata = {**metadata, "competition_age": effective_age}
        age_projections[row["swimmer_id"]] = metadata
    for row in (*rows, *previous_best_rows, *roster_rows):
        row.update(age_projections[row["swimmer_id"]])
        row.pop("_birth_date", None)
        row.pop("_season_assignment", None)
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

    return payload


@with_standards_connection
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
    selection = normalize_group_times_selection(
        connection, season_id=season_id, gender=gender, age_group=age_group,
        age_groups=age_groups, course=course,
    )
    payload = project_group_times_payload(load_group_times_data(connection, selection), selection)
    logger.info(
        "built spreadsheet payload season_id=%s gender=%s age_groups=%s course=%s athletes=%s columns=%s elapsed_ms=%.2f",
        selection.season_id, selection.gender, selection.age_groups, selection.course_code,
        len(payload["athletes"]), len(payload["columns"]), (time.perf_counter() - started_at) * 1000,
    )
    return payload
