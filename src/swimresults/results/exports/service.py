from __future__ import annotations

import csv

import re

import sqlite3

from io import BytesIO, StringIO

from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from openpyxl.utils import get_column_letter

from swimresults.shared.championship_calendar import (
    age_for_context,
    contexts_for_age_groups,
    group_metadata,
)

from swimresults.shared.constants import (
    AGE_GROUPS,
    SPREADSHEET_COURSE_LABELS,
)


from swimresults.shared.time_utils import (
    age_group_for_age,
    coach_age_band_for_age,
    season_label,
)
from swimresults.shared.season import is_course_season_available
from swimresults.shared.standard_tables import AchievementAppearance

from swimresults.results.groups.service import build_spreadsheet_payload

from swimresults.results.standards.service import (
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


def build_export_sheets(
    connection: sqlite3.Connection,
    *,
    season_id: int,
    course_code: str,
) -> list[ExportSheet]:
    if course_code not in SPREADSHEET_COURSE_LABELS:
        raise ValueError("Unsupported course.")
    if not is_course_season_available(season_id, course_code):
        raise ValueError("That course season is not available yet.")
    course = SPREADSHEET_COURSE_LABELS[course_code]
    roster_course_type = "long" if course_code == "L" else "short"
    previous_season_id = season_id - 1
    payload_cache: dict[tuple[str, str], dict[str, object]] = {}
    sheets: list[ExportSheet] = []

    cycle_year = 1996 + int(season_id) + 1
    contexts = contexts_for_age_groups(
        AGE_GROUPS, course=course_code, cycle_year=cycle_year
    )
    tab_specs: dict[tuple[str, int], dict[str, object]] = {}
    for spec in fetch_export_tab_specs(
        connection,
        season_id=season_id,
        course_type=roster_course_type,
    ):
        metadata = group_metadata(
            spec.get("_birth_date"), spec.get("swimmer_age"), contexts
        )
        for group in metadata["current_groups"]:
            context = next((item for item in contexts if item.age_group == group), None)
            if context is None:
                continue
            swimmer_age = age_for_context(
                spec.get("_birth_date"), spec.get("swimmer_age"), context
            )[0]
            if swimmer_age is None or swimmer_age < 1:
                continue
            tab_specs.setdefault(
                (str(spec["gender"]), int(swimmer_age)),
                {
                    "gender": str(spec["gender"]),
                    "swimmer_age": int(swimmer_age),
                    "age_group": str(group),
                },
            )

    for spec in sorted(
        tab_specs.values(),
        key=lambda item: (int(item["swimmer_age"]), 0 if item["gender"] == "M" else 1),
    ):
        gender = str(spec["gender"])
        swimmer_age = int(spec["swimmer_age"])
        age_group = str(spec["age_group"])
        standards_age_group = age_group_for_age(swimmer_age)
        if standards_age_group is None:
            continue
        cache_key = (gender, standards_age_group)
        if cache_key not in payload_cache:
            payload_cache[cache_key] = build_spreadsheet_payload(
                connection,
                season_id=str(season_id),
                gender=gender,
                age_group=standards_age_group,
                course=course_code,
            )
        payload = payload_cache[cache_key]
        columns = list(payload.get("columns") or [])
        athletes = _people_by_last_name(
            [
                athlete
                for athlete in list(payload.get("athletes") or [])
                if _athlete_age(athlete) == swimmer_age
            ]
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
                "current_groups": [age_group],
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
