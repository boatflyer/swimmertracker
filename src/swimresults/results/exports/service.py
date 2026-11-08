from __future__ import annotations
from swimresults.results.standards.cache import with_standards_connection
from swimresults.shared.ages import SeasonAgeAssignment
from swimresults.shared.championship_calendar import AgeContextResolver
from swimresults.shared.season_age_scope import assignment_allows

import csv
from dataclasses import dataclass, replace, field
from collections.abc import Mapping

import re

import sqlite3

from io import BytesIO, StringIO

from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from openpyxl.utils import get_column_letter

from swimresults.shared.championship_calendar import contexts_for_age_groups

from swimresults.shared.constants import (
    AGE_GROUPS,
    NATIONAL_AGE_GROUPS,
)


from swimresults.shared.time_utils import (
    age_group_for_age,
    age_matches_group,
    coach_age_band_for_age,
    standards_age_group_for_coach_band,
    season_label,
)
from swimresults.shared.standard_tables import AchievementAppearance

from swimresults.results.groups.service import (
    GroupTimesSelection,
    normalize_group_times_selection,
    load_group_times_data,
    project_group_times_payload,
)

from swimresults.results.standards.service import (
    spreadsheet_columns,
    spreadsheet_cut_rows,
    custom_standard_rows,
)

from swimresults.results.exports.models import ExportAthlete, ExportSheet

from swimresults.results.exports.repository import fetch_export_tab_specs

_THIN_BORDER = Border(
    left=Side(style="thin", color="000000"),
    right=Side(style="thin", color="000000"),
    top=Side(style="thin", color="000000"),
    bottom=Side(style="thin", color="000000"),
)

_DOUBLE_SIDE = Side(style="double", color="000000")

_MEDIUM_SIDE = Side(style="medium", color="808080")

_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _sheet_title(gender: str, swimmer_age: int) -> str:
    return f"{'Boys' if gender == 'M' else 'Girls'} {swimmer_age}"


def _athlete_age(athlete: dict[str, object]) -> int | None:
    value = athlete.get("competition_age")
    if value is None:
        value = athlete.get("group_age")
    if value is None:
        value = athlete.get("current_swimmer_age")
    if value is None:
        value = athlete.get("swimmer_age")
    return int(value) if value is not None else None


def _export_cut_rows(
    swimmer_age: int,
    gender: str,
    columns: list[str],
    *,
    course: str,
) -> list[dict[str, object]]:
    if swimmer_age > 18:
        return []
    rows_by_label = {
        str(row.get("label") or ""): row
        for row in spreadsheet_cut_rows(swimmer_age, gender, columns, course=course)
    }
    return [
        dict(
            rows_by_label.get(label)
            or {
                "label": label,
                "style": style,
                "cells": {event: None for event in columns},
            }
        )
        for label, style in (
            ("Regionals", "cutoff-regional"),
            ("Age Groups", "cutoff-age-group"),
        )
    ]


@dataclass(frozen=True)
class ExportTab:
    gender: str
    swimmer_age: int
    age_groups: tuple[str, ...]
    standards_age_group: str
    selection_age_groups: tuple[str, ...]
    swimmer_ids: tuple[int, ...]


@dataclass(frozen=True)
class ExportSelection:
    group: GroupTimesSelection
    requested_groups: tuple[tuple[str, str], ...] | None
    allowed_gender: str
    allowed_age_group: str
    tabs: tuple[ExportTab, ...]
    projections: tuple[GroupTimesSelection, ...]
    age_resolver: AgeContextResolver = field(default_factory=AgeContextResolver, compare=False)


@with_standards_connection
def normalize_export_selection(connection, *, season_id, course, gender="", age_groups=(), requested_groups=None, coach_scope=None, format_name="xlsx"):
    from swimresults.shared.standard_applicability import standards_for_season

    try:
        selected_season = int(season_id)
    except (TypeError, ValueError):
        selected_season = None
    with standards_for_season(selected_season):
        return _normalize_export_selection(connection, season_id=season_id, course=course, gender=gender,
            age_groups=age_groups, requested_groups=requested_groups, coach_scope=coach_scope, format_name=format_name)


def _normalize_export_selection(
    connection: sqlite3.Connection,
    *,
    season_id: str,
    course: str,
    gender: str = "",
    age_groups: tuple[str, ...] = (),
    requested_groups: tuple[str, ...] | None = None,
    coach_scope: Mapping[str, object] | None = None,
    format_name: str = "xlsx",
) -> ExportSelection:
    if format_name not in {"xlsx", "csv"}:
        raise ValueError("Unsupported export format.")
    scope = coach_scope or {}
    allowed_gender = str(scope.get("allowed_gender") or "")
    allowed_age_group = str(scope.get("allowed_age_group") or "")
    effective_gender = allowed_gender or gender
    effective_ages = (allowed_age_group,) if allowed_age_group else age_groups
    available_groups = {*AGE_GROUPS, *NATIONAL_AGE_GROUPS}
    if any(group not in available_groups for group in effective_ages):
        raise ValueError("Choose valid age groups.")
    base = normalize_group_times_selection(
        connection, season_id=season_id, gender=effective_gender, course=course,
    )
    if base.season_id is None:
        raise ValueError("Choose a valid season.")
    pairs = None
    if requested_groups is not None:
        pairs = tuple(dict.fromkeys(
            (row_gender, age_group)
            for raw in requested_groups
            for row_gender, separator, age_group in (raw.partition("|"),)
            if separator and row_gender in {"M", "F"} and age_group in available_groups
            and (not allowed_gender or row_gender == allowed_gender)
        ))
        if not pairs:
            raise ValueError("Choose valid authorized export groups.")
    roster = tuple(fetch_export_tab_specs(
        connection, season_id=base.season_id, course_type=base.roster_course_type,
    ))
    roster = tuple(row for row in roster
        if (not allowed_gender or row['gender'] == allowed_gender)
        and (not allowed_age_group or assignment_allows(row.get('_season_assignment'), (allowed_age_group,))))
    resolver = AgeContextResolver()
    contexts = contexts_for_age_groups(AGE_GROUPS, course=base.course_code, cycle_year=1996 + base.season_id + 1)
    tabs = {}
    for row in roster:
        if not row.get("_season_assignment"):
            continue
        assignment = SeasonAgeAssignment.from_json(row["_season_assignment"])
        if allowed_age_group and not assignment_allows(row["_season_assignment"], (allowed_age_group,)):
            continue
        resolved = resolver.resolve(row.get("_birth_date"), row.get("current_swimmer_age"), contexts)
        context_ages = {context.age_group: age for context, age, *_ in resolved.evaluations}
        for member in assignment.memberships:
            age_group, age = member.age_group, context_ages[member.age_group]
            row_gender = str(row["gender"])
            if age is None or age < 1:
                continue
            if allowed_gender and row_gender != allowed_gender:
                continue
            if pairs is not None and not any(
                row_gender == selected_gender and age_matches_group(member.age, selected_age)
                for selected_gender, selected_age in pairs
            ):
                continue
            standards_group = age_group_for_age(age)
            if standards_group is not None:
                key = (row_gender, age)
                previous = tabs.get(key)
                selection_group = standards_age_group_for_coach_band(age_group) or age_group
                tabs[key] = ExportTab(row_gender, age,
                    tuple(dict.fromkeys((*(previous.age_groups if previous else ()), age_group))),
                    standards_group,
                    tuple(dict.fromkeys((*(previous.selection_age_groups if previous else ()), selection_group))),
                    tuple(dict.fromkeys((*(previous.swimmer_ids if previous else ()), int(row['swimmer_id'])))))
    selected_tabs = tuple(sorted(tabs.values(), key=lambda tab: (tab.swimmer_age, 0 if tab.gender == "M" else 1)))
    if not selected_tabs:
        raise ValueError("No results are available for the selected groups in this season.")
    projection_keys = tuple(dict.fromkeys((tab.gender, group) for tab in selected_tabs for group in tab.selection_age_groups))
    projections = tuple(normalize_group_times_selection(
        connection, season_id=str(base.season_id), course=base.course_code,
        gender=row_gender, age_group=age_group, roster_rows=roster,
    ) for row_gender, age_group in projection_keys)
    projections = tuple(replace(projection,
        columns=tuple(dict.fromkeys(event for tab in selected_tabs
            if tab.gender == projection.gender and projection.age_groups[0] in tab.selection_age_groups
            for event in spreadsheet_columns(tab.standards_age_group, tab.gender, course=base.course_label))),
        standards_age_groups=tuple(dict.fromkeys(tab.standards_age_group for tab in selected_tabs
            if tab.gender == projection.gender and projection.age_groups[0] in tab.selection_age_groups)))
        for projection in projections)
    swimmer_ids = set(swimmer_id for selection in projections for swimmer_id in selection.swimmer_ids)
    union_roster = tuple(row for row in roster if row["swimmer_id"] in swimmer_ids)
    union = replace(
        base, swimmer_ids=tuple(int(row["swimmer_id"]) for row in union_roster),
        roster_rows=union_roster,
        gender=projection_keys[0][0] if len({key[0] for key in projection_keys}) == 1 else "",
        age_groups=tuple(dict.fromkeys(group for selection in projections for group in selection.age_groups)),
        age_contexts=tuple(dict.fromkeys(context for selection in projections for context in selection.age_contexts)),
        standards_age_groups=tuple(dict.fromkeys(group for selection in projections for group in selection.standards_age_groups)),
        columns=tuple(dict.fromkeys(column for selection in projections for column in selection.columns)),
    )
    return ExportSelection(union, pairs, allowed_gender, allowed_age_group, selected_tabs, projections, resolver)


@with_standards_connection
def build_export_sheets(connection, *, season_id=None, course_code="", selection=None):
    from swimresults.shared.standard_applicability import standards_for_season

    selected_season = selection.group.season_id if selection else season_id
    with standards_for_season(selected_season):
        return _build_export_sheets(connection, season_id=season_id, course_code=course_code, selection=selection)


def _build_export_sheets(
    connection: sqlite3.Connection,
    *,
    season_id: int | None = None,
    course_code: str = "",
    selection: ExportSelection | None = None,
) -> list[ExportSheet]:
    if selection is None:
        selection = normalize_export_selection(
            connection, season_id=str(season_id) if season_id is not None else "", course=course_code,
        )
    group = selection.group
    season_id = group.season_id
    course_code, course = group.course_code, group.course_label
    previous_season_id = season_id - 1
    data = replace(load_group_times_data(connection, group), age_resolver=selection.age_resolver)
    payloads = {
        (projection.gender, projection.age_groups[0]): project_group_times_payload(data, projection)
        for projection in selection.projections
    }
    sheets: list[ExportSheet] = []
    for tab in selection.tabs:
        gender, swimmer_age = tab.gender, tab.swimmer_age
        standards_age_group = tab.standards_age_group
        tab_payloads = [payloads[(gender, group)] for group in tab.selection_age_groups]
        payload = tab_payloads[0]
        columns = list(dict.fromkeys(column for source in tab_payloads for column in source.get("columns") or []))
        athletes = _people_by_last_name(
            list({
                athlete["swimmer_id"]: athlete
                for source in tab_payloads
                for athlete in source.get("athletes") or []
                if athlete['swimmer_id'] in tab.swimmer_ids and _athlete_age(athlete) == swimmer_age
            }.values())
        )
        if not columns or not athletes:
            continue

        export_athletes: list[ExportAthlete] = []
        for athlete in athletes:
            export_athletes.append(
                {
                    "name": str(athlete.get("name") or "Unknown athlete"),
                    "previous_best": dict(athlete.get("previous_best") or {}),
                    "meets": [dict(meet) for meet in list(athlete.get("meets") or [])],
                }
            )

        sheets.append(
            {
                "title": _sheet_title(gender, swimmer_age),
                "season_id": season_id,
                "season_label": season_label(season_id),
                "previous_season_id": previous_season_id,
                "previous_season_label": season_label(previous_season_id),
                "course": course,
                "course_code": course_code,
                "gender": gender,
                "swimmer_age": swimmer_age,
                "age_group": standards_age_group,
                "current_groups": list(tab.age_groups),
                "columns": columns,
                "standard_rows": [
                    row
                    for row in payload.get("standard_rows") or []
                    if not row.get("custom")
                ]
                + custom_standard_rows(
                    (coach_age_band_for_age(swimmer_age),), gender, columns, course
                ),
                "cut_rows": _export_cut_rows(
                    swimmer_age, gender, columns, course=course
                ),
                "athletes": export_athletes,
            }
        )
    if not sheets:
        raise ValueError("No results are available for the selected groups in this season.")
    return sheets


def _sheet_rows(sheet: ExportSheet) -> list[list[str]]:
    columns = sheet["columns"]
    rows: list[list[str]] = [[sheet["title"], "Standards", *columns]]
    rows.extend(
        [
            "",
            str(row.get("label") or ""),
            *[str((row.get("cells") or {}).get(event) or "") for event in columns],
        ]
        for row in sheet["standard_rows"]
    )
    rows.extend(
        [
            "",
            str(row.get("label") or ""),
            *[str((row.get("cells") or {}).get(event) or "") for event in columns],
        ]
        for row in sheet["cut_rows"]
    )
    rows.append(["Athlete", "Meet", *columns])
    for athlete in _people_by_last_name(list(sheet["athletes"])):
        rows.append(
            [
                athlete["name"],
                "Previous Best",
                *[_cell_time(athlete["previous_best"].get(event)) for event in columns],
            ]
        )
        for meet in athlete["meets"]:
            meet_cells = dict(meet.get("cells") or {})
            rows.append(
                [
                    "",
                    str(meet.get("meet_name") or "Meet"),
                    *[_cell_time(meet_cells.get(event)) for event in columns],
                ]
            )
    return rows


def _cell_time(cell: dict[str, object] | None) -> str:
    if not cell:
        return ""
    raw = str(cell.get("time_text") or "").strip()
    if raw:
        return raw
    seconds = cell.get("time_seconds")
    if seconds in (None, ""):
        return ""
    numeric = float(seconds)
    minutes = int(numeric // 60)
    remaining = numeric - minutes * 60
    return f"{minutes}:{remaining:05.2f}" if minutes else f"{remaining:.2f}"


def render_current_view_csv(payload: dict[str, object]) -> bytes:
    stream = StringIO()
    writer = csv.writer(stream)
    filters = dict(payload.get("filters") or {})
    columns = list(payload.get("columns") or [])
    age_label = ", ".join(
        str(value) for value in list(filters.get("age_groups") or []) if value
    ) or filters.get("age_group")
    writer.writerow(
        [
            filters.get("season_label"),
            filters.get("gender"),
            age_label,
            filters.get("course"),
        ]
    )
    for row in list(payload.get("standard_rows") or []) + list(
        payload.get("top_cut_rows") or []
    ):
        writer.writerow(
            [
                "",
                _safe_text(row.get("label")),
                *[
                    _safe_text((row.get("cells") or {}).get(event) or "")
                    for event in columns
                ],
            ]
        )
    writer.writerow(["Swimmer", "Meet", *columns])
    for athlete in _people_by_last_name(list(payload.get("athletes") or [])):
        writer.writerow(
            [
                _safe_text(athlete.get("name")),
                "Previous Best",
                *[
                    _safe_text(
                        _cell_time((athlete.get("previous_best") or {}).get(event))
                    )
                    for event in columns
                ],
            ]
        )
        for meet in list(athlete.get("meets") or []):
            writer.writerow(
                [
                    "",
                    _safe_text(meet.get("meet_name") or "Meet"),
                    *[
                        "Not attending"
                        if meet.get("is_planned") and not meet.get("participated")
                        else _safe_text(
                            _cell_time((meet.get("cells") or {}).get(event))
                        )
                        for event in columns
                    ],
                ]
            )
    return stream.getvalue().encode("utf-8-sig")


def _apply_achievement_style(cell, appearance):
    if appearance.color:
        cell.fill = PatternFill("solid", fgColor=appearance.color[1:])
    cell.font = Font(
        bold=appearance.bold,
        italic=appearance.italic,
        underline="single" if appearance.underline else None,
        color=appearance.foreground,
    )


def _apply_data_cell_style(cell: object, payload: dict[str, object] | None) -> None:
    if payload:
        _apply_achievement_style(
            cell,
            AchievementAppearance.from_value(
                payload.get("standard_appearance"),
                str(payload.get("standard_label") or ""),
            ),
        )


def render_xlsx_export(sheets: list[ExportSheet]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for sheet in sheets:
        worksheet = workbook.create_sheet(title=sheet["title"][:31])
        columns = sheet["columns"]
        standard_block_end = 1 + len(sheet["standard_rows"]) + len(sheet["cut_rows"])
        worksheet.merge_cells(
            start_row=1, start_column=1, end_row=standard_block_end, end_column=1
        )
        title_cell = worksheet.cell(1, 1, _safe_text(sheet["title"]))
        title_cell.font = Font(bold=True, size=18)
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        worksheet.cell(1, 2, "Standards").font = Font(bold=True)
        for index, event in enumerate(columns, start=3):
            worksheet.cell(1, index, _safe_text(event)).font = Font(bold=True)

        row_index = 2
        for standard_row in sheet["standard_rows"]:
            label = str(standard_row.get("label") or "")
            worksheet.cell(row_index, 2, _safe_text(label))
            for index, event in enumerate(columns, start=3):
                worksheet.cell(
                    row_index,
                    index,
                    _safe_text((standard_row.get("cells") or {}).get(event) or ""),
                )
            appearance = AchievementAppearance.from_value(
                standard_row.get("appearance"), label.split(" · ", 1)[0]
            )
            for cell in worksheet[row_index][1:]:
                _apply_achievement_style(cell, appearance)
            row_index += 1

        for cut_row in sheet["cut_rows"]:
            label = str(cut_row.get("label") or "")
            worksheet.cell(row_index, 2, _safe_text(label))
            for index, event in enumerate(columns, start=3):
                value = (cut_row.get("cells") or {}).get(event) or ""
                worksheet.cell(row_index, index, _safe_text(value))
            appearance = AchievementAppearance.from_value(
                cut_row.get("appearance"), label
            )
            for cell in worksheet[row_index][1:]:
                _apply_achievement_style(cell, appearance)
            row_index += 1

        header_row = row_index
        headers = ["Athlete", "Meet", *columns]
        for index, value in enumerate(headers, start=1):
            cell = worksheet.cell(header_row, index, _safe_text(value))
            cell.fill = PatternFill("solid", fgColor="000000")
            cell.font = Font(color="FFFFFF", bold=True)
        row_index += 1

        athlete_start_rows: list[int] = []
        gray_fill = PatternFill("solid", fgColor="D9D9D9")
        for athlete in _people_by_last_name(list(sheet["athletes"])):
            athlete_start_rows.append(row_index)
            worksheet.cell(row_index, 1, _safe_text(athlete["name"])).font = Font(
                bold=True
            )
            worksheet.cell(row_index, 2, "Previous Best")
            for index, event in enumerate(columns, start=3):
                payload = athlete["previous_best"].get(event)
                cell = worksheet.cell(row_index, index, _safe_text(_cell_time(payload)))
                _apply_data_cell_style(cell, payload)
            row_index += 1

            for meet in athlete["meets"]:
                worksheet.cell(
                    row_index, 2, _safe_text(meet.get("meet_name") or "Meet")
                )
                meet_cells = dict(meet.get("cells") or {})
                for index, event in enumerate(columns, start=3):
                    payload = meet_cells.get(event)
                    cell = worksheet.cell(
                        row_index, index, _safe_text(_cell_time(payload))
                    )
                    _apply_data_cell_style(cell, payload)
                if not meet.get("participated"):
                    for cell in worksheet[row_index][1:]:
                        cell.fill = gray_fill
                row_index += 1

        for row in worksheet.iter_rows(
            min_row=1, max_row=worksheet.max_row, min_col=1, max_col=len(columns) + 2
        ):
            for cell in row:
                cell.border = _THIN_BORDER
                cell.alignment = Alignment(
                    horizontal="center", vertical="center", wrap_text=False
                )
                if cell.column == 2:
                    cell.border = Border(
                        left=cell.border.left,
                        right=_MEDIUM_SIDE,
                        top=cell.border.top,
                        bottom=cell.border.bottom,
                    )
        for athlete_row in athlete_start_rows:
            for cell in worksheet[athlete_row]:
                cell.border = Border(
                    left=cell.border.left,
                    right=_MEDIUM_SIDE if cell.column == 2 else cell.border.right,
                    top=_DOUBLE_SIDE,
                    bottom=_DOUBLE_SIDE,
                )
            worksheet.row_dimensions[athlete_row].height = 22
        worksheet.column_dimensions["A"].width = 24
        worksheet.column_dimensions["B"].width = 32
        for index in range(3, len(columns) + 3):
            worksheet.column_dimensions[get_column_letter(index)].width = 12
        worksheet.freeze_panes = f"C{header_row + 1}"
        worksheet.sheet_view.showGridLines = False
        worksheet.page_setup.orientation = "landscape"
        worksheet.page_setup.fitToWidth = 1
        worksheet.sheet_properties.pageSetUpPr.fitToPage = True

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _safe_filename(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", value).strip(" .")
    return cleaned or "sheet"


def render_csv_zip_export(sheets: list[ExportSheet]) -> bytes:
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for sheet in sheets:
            text = StringIO(newline="")
            writer = csv.writer(text)
            for row in _sheet_rows(sheet):
                writer.writerow([_safe_text(value) for value in row])
            archive.writestr(
                f"{_safe_filename(sheet['title'])}.csv", "\ufeff" + text.getvalue()
            )
    return buffer.getvalue()


from swimresults.shared.export_format import _people_by_last_name
from swimresults.shared.export_format import _safe_text
